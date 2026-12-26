#include "phone_volume.h"
#include "esp_bt.h"
#include "esp_bt_main.h"
#include "esp_gap_ble_api.h"
#include "esp_gatts_api.h"
#include "esp_hidd.h"
#include "esp_hidd_gatts.h"
extern "C" {
#include "esp_hid_gap.h"
}
#include "esp_log.h"
#include <atomic>

namespace {
constexpr char name[] = "Sticky Music";
constexpr char tag[] = "phone_volume";
const uint8_t report[] = {
    0x05,0x0c, 0x09,0x01, 0xa1,0x01, 0x85,0x01,
    0x09,0xe9, 0x09,0xea, 0x15,0x00, 0x25,0x01,
    0x75,0x01, 0x95,0x02, 0x81,0x02,
    0x75,0x06, 0x95,0x01, 0x81,0x03, 0xc0
};
esp_hid_raw_report_map_t map[] = {{report, sizeof(report)}};
esp_hidd_dev_t *device = nullptr;
std::atomic<bool> connected{false};

void event(void *, esp_event_base_t, int32_t id, void *data) {
    auto *event = static_cast<esp_hidd_event_data_t *>(data);
    switch (id) {
    case ESP_HIDD_START_EVENT:
        ESP_ERROR_CHECK_WITHOUT_ABORT(esp_hid_ble_gap_adv_start());
        break;
    case ESP_HIDD_CONNECT_EVENT:
        connected = event->connect.status == ESP_OK;
        ESP_LOGI(tag,"Bluetooth host connected=%d",int(connected.load()));
        break;
    case ESP_HIDD_DISCONNECT_EVENT:
        connected = false;
        esp_hid_ble_gap_adv_start();
        break;
    }
}
}

esp_err_t phone_volume_init() {
    esp_err_t err = esp_hid_gap_init(HIDD_BLE_MODE);
    if (err != ESP_OK) return err;
    err = esp_hid_ble_gap_adv_init(ESP_HID_APPEARANCE_GENERIC, name);
    if (err != ESP_OK) return err;
    err = esp_ble_gatts_register_callback(esp_hidd_gatts_event_handler);
    if (err != ESP_OK) return err;
    esp_hid_device_config_t config = {};
    config.vendor_id = 0x16c0;
    config.product_id = 0x05df;
    config.version = 0x0100;
    config.device_name = name;
    config.manufacturer_name = "Sticky Music";
    config.serial_number = "StickyMusic";
    config.report_maps = map;
    config.report_maps_len = 1;
    return esp_hidd_dev_init(&config, ESP_HID_TRANSPORT_BLE, event, &device);
}

void phone_volume(bool up) {
    if (!connected || device == nullptr) {
        ESP_LOGW(tag,"Pair Sticky Music in iPhone Bluetooth settings");
        return;
    }
    uint8_t value = up ? 1 : 2;
    auto press = esp_hidd_dev_input_set(device,0,1,&value,1);
    value = 0;
    auto release = esp_hidd_dev_input_set(device,0,1,&value,1);
    ESP_LOGI(tag,"Volume %s press=%s release=%s",up?"up":"down",
             esp_err_to_name(press),esp_err_to_name(release));
}
