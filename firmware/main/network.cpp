#include "phone_volume.h"
#include "remote.h"
#include "esp_timer.h"
#include "miniz.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "esp_crc.h"
#include "esp_random.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "lwip/sockets.h"
#include "mbedtls/md.h"
#include "nvs_flash.h"
#include <atomic>
#include <cstring>

namespace {
constexpr uint16_t port = 47362;
std::atomic<bool> has_ip{false}, online{false};
QueueHandle_t actions;
Credentials config;
bool storage_ready = false;

void on_event(void *, esp_event_base_t base, int32_t id, void *) {
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) has_ip = true;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        has_ip = false;
        online = false;
    }
}

bool receive(int socket, uint8_t *out, size_t size) {
    while (size) {
        int n = recv(socket, out, size, 0);
        if (n <= 0) return false;
        out += n;
        size -= n;
    }
    return true;
}

bool sign(const uint8_t *data, size_t size, uint8_t *signature) {
    return mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256),
                           config.key, sizeof(config.key), data, size, signature) == 0;
}

void timeout(int sock) {
    timeval limit = {4, 0};
    setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof(limit));
    setsockopt(sock, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof(limit));
}

// Match the bridge cache's four insertion-order slots, reset per TCP connection.
constexpr size_t art_bytes = 108*432;
struct Decode {
    uint8_t art[4][art_bytes], base[kPair], pair[kPair];
    uint32_t ids[4], cursor, crc;
    void reset() { memset(ids,0,sizeof ids); cursor = crc = 0; }
    bool apply(uint8_t kind, const uint8_t *data, size_t length) {
        if (length < 4) return false;
        uint32_t id;
        memcpy(&id,data,4);
        if (kind == 'A') {
            if (length != art_bytes+4 || esp_crc32_le(0,data+4,art_bytes) != id) return false;
            ids[cursor]=id;
            memcpy(art[cursor],data+4,art_bytes);
            cursor=(cursor+1)%4;
            return true;
        }
        if (length <= 17) return false;
        uint32_t target, pos, duration;
        memcpy(&target,data+4,4);
        memcpy(&pos,data+8,4);
        memcpy(&duration,data+12,4);
        const uint8_t *cover = nullptr;
        for (int i=0;i<4;i++) if (ids[i]==id) cover=art[i];
        if (!cover || !id || !target) return false;
        if (tinfl_decompress_mem_to_mem(pair,kPair,data+17,length-17,TINFL_FLAG_PARSE_ZLIB_HEADER)!=kPair)
            return false;
        if (kind=='X') {
            if (!crc || crc!=frame_crc()) return false;
            for (size_t i=0;i<kPair;i++) pair[i]^=base[i];
        }
        memcpy(base,pair,kPair);
        for (int row=0;row<432;row++) {
            memcpy(pair+(68+row)*120+6,cover+row*108,108);
            memcpy(pair+kPage+(24+row)*200+6,cover+row*108,108);
        }
        if (esp_crc32_le(0,pair,kPair)!=target) return false;
        crc=target;
        accept_timed_frame(pair,target,pos,duration,data[16]!=0);
        return true;
    }
};

// The Mac announces itself on the local subnet. Authenticate every poll
// with a fresh server nonce and bind each response to a fresh device nonce.
void session(int sock, uint8_t *buffer) {
    static Decode *decoder = static_cast<Decode *>(heap_caps_malloc(sizeof(Decode),MALLOC_CAP_SPIRAM));
    if (decoder) decoder->reset();
    xQueueReset(actions);
    bool follow_up = false;
    while (has_ip) {
        uint8_t packet[70] = {};
        if (!receive(sock, packet, 16)) break;
        esp_fill_random(packet + 16, 16);
        // When idle, report the gauge in the high-bit range (0xff unavailable).
        packet[32] = battery_percent() | 0x80;
        if (online) xQueueReceive(actions, packet + 32, pdMS_TO_TICKS(follow_up ? 0 : 180));
        uint32_t crc = frame_crc();
        memcpy(packet + 33, &crc, 4);
        packet[37] = rotation() | (decoder ? 0xc0 : 0x80);
        if (!sign(packet, 38, packet+38) || send(sock, packet+16, 54, 0) != 54) break;
        memcpy(buffer, packet + 16, 16);
        if (!receive(sock, buffer+16, 1)) break;
        uint8_t kind = buffer[16];
        auto start = esp_timer_get_time();
        follow_up = kind == 'A';
        bool packed = decoder && (kind=='A' || kind=='Z' || kind=='X');
        if (!packed && kind != '-'  && kind != 'G' && kind != 'U' && kind != 'L') break;
        size_t length = kind == 'G' ? kPair : 0;
        if (packed) {
            uint32_t bytes;
            if (!receive(sock,reinterpret_cast<uint8_t *>(&bytes),4) || !bytes || bytes>kPair) break;
            length=bytes;
        }
        uint8_t expected[32], actual[32];
        if (!receive(sock, buffer+17, length) || !receive(sock, actual, 32) ||
            !sign(buffer, 17+length, expected) || memcmp(expected, actual, 32)) break;
        if (!online.exchange(true)) ESP_LOGI("music", "Wi-Fi paired");
        if (kind == 'U' || kind == 'L') phone_volume(kind == 'U');
        if (packed && !decoder->apply(kind,buffer+17,length)) {
            ESP_LOGW("music","Rejected delta, reconnecting");
            break;
        }
        if (length) ESP_LOGI("music","RX %c %u bytes %lld ms",kind,(unsigned)length,(esp_timer_get_time()-start)/1000);
        if (!packed && length) accept_frame(buffer+17, esp_crc32_le(0, buffer+17, length));
    }
    online = false;
}

void wireless(void *) {
    uint8_t *buffer = static_cast<uint8_t *>(heap_caps_malloc(kPair+17, MALLOC_CAP_SPIRAM));
    assert(buffer);
    wifi_config_t sta = {};
    memcpy(sta.sta.ssid, config.ssid, sizeof(config.ssid));
    memcpy(sta.sta.password, config.password, sizeof(config.password));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &sta));
    ESP_ERROR_CHECK(esp_wifi_start());
    int listener = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (listener < 0) { vTaskDelete(nullptr); return; }
    timeout(listener);
    sockaddr_in addr = {};
    addr.sin_family = AF_INET;
    addr.sin_port = htons(port);
    if (bind(listener, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) != 0) {
        close(listener);
        vTaskDelete(nullptr);
        return;
    }
    while (true) {
        if (!has_ip) {
            esp_wifi_connect();
            for (int i = 0; i < 40 && !has_ip; i++) vTaskDelay(pdMS_TO_TICKS(250));
            continue;
        }
        char beacon[16];
        sockaddr_in peer = {};
        socklen_t size = sizeof(peer);
        int n = recvfrom(listener, beacon, sizeof(beacon), 0, reinterpret_cast<sockaddr *>(&peer), &size);
        if (n != 12 || memcmp(beacon, "StickyMusic1", 12)) continue;
        peer.sin_port = htons(port);
        int sock = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
        if (sock < 0) continue;
        timeout(sock);
        if (connect(sock, reinterpret_cast<sockaddr *>(&peer), sizeof(peer)) == 0)
            session(sock, buffer);
        close(sock);
    }
}
}

bool wifi_online() { return online.load(); }
bool wifi_control(char command) {
    if (!online) return false;
    xQueueSend(actions, &command, 0);
    return true;
}

void provision(const Credentials &credentials) {
    nvs_handle_t store;
    if (!storage_ready || !credentials.ssid[0] || nvs_open("sticky_music", NVS_READWRITE, &store) != ESP_OK) {
        printf("SM CONFIG ERROR\n");
        return;
    }
    esp_err_t result = nvs_set_blob(store, "pair", &credentials, sizeof(credentials));
    if (result == ESP_OK) result = nvs_commit(store);
    nvs_close(store);
    if (result != ESP_OK) {
        printf("SM CONFIG ERROR\n");
        return;
    }
    printf("SM CONFIG OK\n");
    vTaskDelay(pdMS_TO_TICKS(300));
    esp_restart();
}

void start_network() {
    esp_err_t err = nvs_flash_init();
    if (err != ESP_OK) {
        ESP_LOGE("music", "NVS unavailable %s", esp_err_to_name(err));
        return;
    }
    storage_ready = true;
    nvs_handle_t store;
    if (nvs_open("sticky_music", NVS_READONLY, &store) != ESP_OK) return;
    size_t len = sizeof(config);
    err = nvs_get_blob(store, "pair", &config, &len);
    nvs_close(store);
    if (err != ESP_OK || len != sizeof(config)) return;
    actions = xQueueCreate(8, 1);
    assert(actions);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&init));
    ESP_ERROR_CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, WIFI_EVENT_STA_DISCONNECTED, on_event, nullptr));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_event, nullptr));
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    xTaskCreate(wireless, "wifi_remote", 16384, nullptr, 5, nullptr);
}
