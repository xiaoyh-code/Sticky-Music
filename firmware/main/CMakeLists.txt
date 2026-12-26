idf_component_register(
    SRCS "main.cpp" "network.cpp" "phone_volume.cpp" "esp_hid_gap.c" "devices/sticky_imu.cpp" "board/board.cpp" "devices/sticky_touch.cpp"
         "devices/sticky_display.cpp" "devices/sticky_charger.cpp"
         "devices/sticky_battery.cpp" "devices/sticky_sht40.cpp" "ui/canvas.cpp" "ui/font.cpp"
    INCLUDE_DIRS "." "board" "devices" "ui"
    REQUIRES esp_psram esp_driver_gpio esp_driver_i2c esp_driver_spi esp_driver_uart
             esp_hw_support esp_timer gt911 seeed_epaper nvs_flash esp_wifi
             esp_event esp_netif lwip mbedtls bq27220 esp_hid bt
)
