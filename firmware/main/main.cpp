#include "phone_volume.h"
#include "board.h"
#include "pin_config.h"
#include "driver/gpio.h"
#include "canvas.h"
#include "driver/uart.h"
#include "esp_crc.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_timer.h"
#include "miniz.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "remote.h"
#include "sticky_charger.h"
#include "sticky_battery.h"
#include "sticky_display.h"
#include "sticky_sht40.h"
#include "sticky_touch.h"
#include <atomic>
#include <initializer_list>
#include <cstring>
#include <cstdlib>

namespace {
constexpr char tag[] = "music";
constexpr auto port = UART_NUM_0;
std::atomic<int> desired{1}, shown{1};
std::atomic<uint32_t> received{0};
std::atomic<bool> ready{false};
uint8_t *pages;
struct Playback {
    uint32_t pos, duration;
    int64_t synced;
    bool playing;
    uint32_t seconds() const {
        uint32_t t = pos + (playing ? (esp_timer_get_time()-synced)/1000000 : 0);
        return t > duration ? duration : t;
    }
} playback{};

void progress(Canvas &page, bool portrait, uint32_t pos, uint32_t duration) {
    if (!duration) return;
    int left = portrait ? 26 : 480, right = portrait ? 454 : 766, y = portrait ? 636 : 288;
    int head = left + (uint64_t)pos*(right-left)/duration;
    page.fill_rect(left-8,y-8,right-left+17,17,GrayLevel::White);
    page.fill_rect(left,y,right-left+1,2,GrayLevel::Black);
    page.fill_rect(left,y-3,head-left+1,7,GrayLevel::Black);
    for (int i=-7;i<=7;i++) {
        int w=7;
        while (w*w+i*i>54) --w;
        page.fill_rect(head-w,y+i,2*w+1,1,GrayLevel::Black);
    }
    char minutes[16], seconds[8];
    snprintf(minutes,sizeof minutes,"%lu",(unsigned long)(pos/60));
    snprintf(seconds,sizeof seconds,"%02u",unsigned(pos%60));
    page.fill_rect(left,y+13,158,26,GrayLevel::White);
    page.draw_text(left,y+15,minutes,3);
    int x=left+18*strlen(minutes);
    for (int d : {20,29}) page.fill_rect(x+2,y+d,3,3,GrayLevel::Black);
    page.draw_text(x+10,y+15,seconds,3);
}

std::atomic<int> battery{-1};
SemaphoreHandle_t pages_lock;
TaskHandle_t paint_task;

// Inverse mapping for both the GT911 and the panel pixel lookup.
void to_page(int angle, int &x, int &y) {
    const int old_x = x;
    switch (angle) {
        case 1: x = 479 - y; y = old_x; break;
        case 2: x = 799 - x; y = 479 - y; break;
        case 3: x = y; y = 799 - old_x; break;
    }
}

void draw_page(Canvas &canvas, int angle, const uint8_t *pair) {
    const uint8_t *src = pair + ((angle & 1) ? 0 : kPage);
    auto *out = canvas.data();
    if (angle == 0) {
        memcpy(out, src, kPage);
    } else if (angle == 2) {
        for (size_t i=0;i<kPage;i++) {
            unsigned v=src[kPage-1-i];
            out[i]=((v&3)<<6)|((v&12)<<2)|((v&48)>>2)|(v>>6);
        }
    } else {
        // Four adjacent portrait columns share each source byte. Transpose
        // a 4x4 tile once instead of performing a rotation per pixel.
        for (int y=0;y<480;y+=4) {
            int col = angle==1 ? 119-y/4 : y/4;
            int step = angle==1 ? 120 : -120;
            for (int x=0;x<800;x+=4) {
                const uint8_t *row = src + col + (angle==1 ? x : 799-x)*120;
                unsigned a=row[0], b=row[step], c=row[2*step], d=row[3*step];
                for (int r=0;r<4;r++) {
                    int shift = angle==1 ? 2*r : 6-2*r;
                    out[(y+r)*200+x/4] = (((a>>shift)&3)<<6)|(((b>>shift)&3)<<4)|
                                            (((c>>shift)&3)<<2)|((d>>shift)&3);
                }
            }
        }
    }
}

bool read_usb(void *buffer, size_t length) {
    auto *p = static_cast<uint8_t *>(buffer);
    while (length) {
        int n = uart_read_bytes(port, p, length > 2048 ? 2048 : length, pdMS_TO_TICKS(1000));
        if (n <= 0) return false;
        p += n;
        length -= n;
    }
    return true;
}

void usb_task(void *) {
    auto *data = static_cast<uint8_t *>(heap_caps_malloc(kPair, MALLOC_CAP_SPIRAM));
    auto *compressed = static_cast<uint8_t *>(heap_caps_malloc(kPair, MALLOC_CAP_SPIRAM));
    assert(data && compressed);
    uint32_t marker = 0;
    for (;;) {
        uint8_t byte;
        if (!read_usb(&byte, 1)) continue;
        marker = (marker << 8) | byte;
        if (marker != 0x534d5531) continue; // SMU1
        marker = 0;
        uint8_t kind;
        uint32_t checksum;
        if (!read_usb(&kind, 1) || !read_usb(&checksum, 4)) continue;
        if (kind != 'C' && kind != 'G' && kind != 'g') continue;
        size_t bytes = kind == 'C' ? sizeof(Credentials) : kPair;
        if (kind == 'g') {
            uint32_t size;
            if (!read_usb(&size, 4) || size > kPair || !read_usb(compressed, size)) continue;
            if (tinfl_decompress_mem_to_mem(data, kPair, compressed, size, TINFL_FLAG_PARSE_ZLIB_HEADER) != kPair) {
                ESP_LOGW(tag, "USB decompression failed");
                continue;
            }
        } else if (!read_usb(data, bytes)) {
            continue;
        }
        if (esp_crc32_le(0, data, bytes) != checksum) {
            ESP_LOGW(tag, "USB frame rejected");
            continue;
        }
        if (kind == 'C') {
            provision(*reinterpret_cast<Credentials *>(data));
            memset(data, 0, bytes);
        } else if (!wifi_online()) {
            accept_frame(data, checksum);
        }
    }
}

void battery_icon(Canvas &page, int percent, bool portrait) {
    const int right = portrait ? 456 : 768;
    const int y = portrait ? 35 : 52;
    char text[8] = "--%";
    if (percent >= 0 && percent <= 100) snprintf(text, sizeof(text), "%d%%", percent);
    page.fill_rect(right-116, y-17, 118, 34, GrayLevel::White);
    page.draw_text(right-41-18*strlen(text), y-10, text, 3);
    page.draw_rect(right-34, y-10, 31, 21);
    page.draw_rect(right-33, y-9, 29, 19);
    page.fill_rect(right-3, y-4, 3, 9, GrayLevel::Black);
    if (percent > 0) page.fill_rect(right-30, y-6, (23*percent+99)/100, 13, GrayLevel::Black);
}

std::atomic<bool> locked{false};

void dispatch(char action) {
    if (action && !wifi_control(action)) printf("SM CMD %c\n", action);
}

void buttons(void *) {
    constexpr int pins[] = {PIN_BTN_OK, PIN_BTN_UP, PIN_BTN_DOWN};
    int counts[3] = {};
    bool armed[3] = {};
    for (int pin : pins) {
        gpio_set_direction(gpio_num_t(pin), GPIO_MODE_INPUT);
        gpio_set_pull_mode(gpio_num_t(pin), GPIO_PULLUP_ONLY);
    }
    for (;;) {
        for (int i = 0; i < 3; ++i) {
            bool down = gpio_get_level(gpio_num_t(pins[i])) == 0;
            int &count = counts[i];
            if (down && count < 4) ++count;
            if (!down && count > 0) --count;
            if (!down && count == 0) armed[i] = true;
            if (count != 4 || !armed[i]) continue;
            armed[i] = false;
            ESP_LOGI(tag, "Button GPIO%d", pins[i]);
            if (i == 0) {
                locked = !locked.load();
                ESP_LOGI(tag, "Touch lock %d", int(locked.load()));
                xTaskNotifyGive(paint_task);
            } else {
                dispatch(i == 1 ? '+' : '-');
            }
        }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}

void heartbeat(void *) {
    int next_read = 0;
    bool external = false;
    for (;;) {
        bool plugged = false;
        sticky_charger_read(plugged);
        if (--next_read <= 0 || external != plugged) {
            external = plugged;
            BatteryReading reading;
            if (sticky_battery_init(board_sensor_i2c_bus()) == ESP_OK)
                sticky_battery_read(reading);
            if (battery.exchange(reading.percent) != reading.percent) xTaskNotifyGive(paint_task);
            next_read = reading.percent < 0 ? 10 : 60;
        }
        printf("SM BAT %d\n", battery_percent());
        printf("SM READY %08lx %d %d\n", (unsigned long)frame_crc(), rotation(), wifi_online());
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
}
}

int rotation() { return desired.load(); }
int battery_percent() { return battery.load(); }
uint32_t frame_crc() { return received.load(); }

void orient(StickyImuOrientation orientation) {
    using Dir = StickyImuOrientation;
    int angle;
    switch (orientation) {
        case Dir::ArrowDown: angle = 0; break;
        case Dir::ArrowRight: angle = 1; break;
        case Dir::ArrowUp: angle = 2; break;
        case Dir::ArrowLeft: angle = 3; break;
        default: return; // Flat or moving: keep the last stable orientation.
    }
    ESP_LOGI(tag, "Orientation %d", angle);
    if (desired.exchange(angle) != angle) xTaskNotifyGive(paint_task);
}

void gesture(int x, int y, int end_x, int end_y, uint32_t held_ms) {
    if (locked || !ready || shown != desired) return;
    const int angle = shown;
    to_page(angle, x, y);
    to_page(angle, end_x, end_y);
    const int dx = end_x-x, dy = end_y-y;
    const bool portrait = angle & 1;
    const int cover_top = portrait ? 68 : 24;
    char action = 0;
    if (abs(dx) >= 120 && abs(dx) > 2*abs(dy)) {
        action = dx < 0 ? 'N' : 'P';
    } else if (abs(dx) < 38 && abs(dy) < 38) {
        if (portrait ? (y < 65 && x >= 62 && x < 340)
                     : (y >= 15 && y < 84 && x >= 516 && x < 652)) {
            // Dispatch once on release. A long press must never transfer first.
            action = held_ms >= 650 ? 'D' : 'Q';
            ESP_LOGI(tag, "Device gesture %c held=%lu ms",action,(unsigned long)held_ms);
        } else if (x >= 24 && x < 456 && y >= cover_top && y < cover_top+432) {
            // Five rows in the artwork area double as device choices.
            action = '0' + (y - cover_top) * 5 / 432;
        } else if (portrait && y >= 675 && y < 798 && x >= 28 && x <= 452) {
            action = x < 169 ? 'P' : x < 311 ? 'T' : 'N';
        } else if (!portrait && y >= 340 && y <= 460 && x >= 466) {
            action = x < 570 ? 'P' : x < 680 ? 'T' : 'N';
        }
    }
    ESP_LOGI(tag, "Tap %d,%d angle=%d", x, y, angle);
    dispatch(action);
}

void accept_frame(const uint8_t *pair, uint32_t crc) {
    accept_timed_frame(pair,crc,0,0,false);
}

void accept_timed_frame(const uint8_t *pair, uint32_t crc, uint32_t pos, uint32_t duration, bool playing) {
    xSemaphoreTake(pages_lock, portMAX_DELAY);
    playback = {pos,duration,esp_timer_get_time(),playing};
    memcpy(pages, pair, kPair);
    received = crc;
    xSemaphoreGive(pages_lock);
    xTaskNotifyGive(paint_task);
}

extern "C" void app_main() {
    esp_log_level_set("gpio", ESP_LOG_WARN);
    ESP_ERROR_CHECK(board_init());
    ESP_ERROR_CHECK(sticky_charger_init());
    ESP_ERROR_CHECK_WITHOUT_ABORT(sticky_sht40_init(board_sensor_i2c_bus()));
    ESP_ERROR_CHECK(sticky_display_init());
    paint_task = xTaskGetCurrentTaskHandle();
    pages_lock = xSemaphoreCreateMutex();
    pages = static_cast<uint8_t *>(heap_caps_malloc(kPair, MALLOC_CAP_SPIRAM));
    assert(pages && pages_lock);
    ESP_ERROR_CHECK_WITHOUT_ABORT(sticky_touch_init());
    if (sticky_imu_init(board_sensor_i2c_bus()) == ESP_OK)
        ESP_ERROR_CHECK_WITHOUT_ABORT(sticky_imu_start_monitoring());
    ESP_ERROR_CHECK(uart_driver_install(port, 32768, 0, 0, nullptr, 0));
    ESP_ERROR_CHECK(uart_set_baudrate(port, 921600));
    start_network();
    ESP_ERROR_CHECK_WITHOUT_ABORT(phone_volume_init());
    ESP_ERROR_CHECK(xTaskCreate(usb_task, "usb", 16384, nullptr, 8, nullptr) == pdPASS ? ESP_OK : ESP_FAIL);
    xTaskCreate(buttons, "buttons", 3584, nullptr, 4, nullptr);
    xTaskCreate(heartbeat, "status", 5120, nullptr, 3, nullptr);

    auto &canvas = *sticky_display_canvas();
    bool splash = false;
    bool last_lock = false;
    int last_battery = -2;
    uint32_t drawn = 0, last_cover = 0, last_tick = 0;
    for (;;) {
        if (!ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(1000))) {
            ESP_ERROR_CHECK_WITHOUT_ABORT(sticky_display_standby());
        }
        const int angle = desired;
        const uint32_t crc = received;
        if (!crc) {
            if (!splash) {
                auto *temp = static_cast<uint8_t *>(heap_caps_malloc(kPair, MALLOC_CAP_SPIRAM));
                assert(temp);
                Canvas welcome(480,800,temp,kPage);
                welcome.clear();
                welcome.draw_text(60,340,"Sticky Music",5);
                welcome.draw_text(60,415,"Waiting for Mac",3);
                battery_icon(welcome, battery_percent(), true);
                draw_page(canvas, 1, temp);
                free(temp);
                splash = sticky_display_refresh_monochrome() == ESP_OK;
            }
            continue;
        }
        const int level = battery_percent();
        const bool lock_state = locked;

        xSemaphoreTake(pages_lock, portMAX_DELAY);
        const uint32_t selected = received;
        uint32_t pos = playback.seconds();
        if (selected == drawn && angle == shown && level == last_battery && lock_state == last_lock &&
            pos/30 == last_tick) {
            xSemaphoreGive(pages_lock);
            continue;
        }
        const bool portrait = angle & 1;
        Canvas page(portrait ? 480 : 800, portrait ? 800 : 480,
                    pages + (portrait ? 0 : kPage), kPage);
        uint32_t cover = 0;
        for (int row=0; row<432; ++row)
            cover = esp_crc32_le(cover,page.data()+((portrait?68:24)+row)*page.stride()+6,108);
        bool partial = drawn && angle == shown && cover == last_cover;
        progress(page,portrait,pos,playback.duration);
        battery_icon(page, level, portrait);
        uint8_t saved[37][9];
        int origin = portrait ? 17*120+6 : 34*200+120;
        if (lock_state) {
            for (int row = 0; row < 37; ++row)
                memcpy(saved[row], page.data()+origin+row*page.stride(), 9);
            int x = portrait ? 24 : 480, y = portrait ? 35 : 52;
            page.fill_rect(x, y-18, 36, 37, GrayLevel::White);
            page.draw_rect(x+8, y-15, 17, 19);
            page.draw_rect(x+9, y-14, 15, 17);
            page.fill_rect(x+3, y-4, 27, 19, GrayLevel::Black);
            page.fill_rect(x+14, y+1, 5, 9, GrayLevel::White);
        }
        draw_page(canvas, angle, pages);
        if (lock_state) {
            for (int row = 0; row < 37; ++row)
                memcpy(page.data()+origin+row*page.stride(), saved[row], 9);
        }
        xSemaphoreGive(pages_lock);
        const auto start = esp_timer_get_time();
        esp_err_t result = sticky_music_refresh(partial);
        if (result == ESP_OK) {
            shown = angle;
            ready = true;
            last_battery = level;
            last_lock = lock_state;
            drawn = selected;
            last_cover = cover;
            last_tick = pos/30;
            ESP_LOGI(tag, "Painted %08lx rotation=%d battery=%d%% %s %lld ms", (unsigned long)drawn,
                     angle, level, sticky_display_last_refresh_mode(), (esp_timer_get_time()-start)/1000);
        } else {
            vTaskDelay(pdMS_TO_TICKS(1500));
        }
    }
}
