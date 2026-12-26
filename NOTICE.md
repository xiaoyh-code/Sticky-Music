# Source and licenses

Sticky Music is an independent community project. The MIT terms in [LICENSE](LICENSE) apply to the project except where individual files carry different terms. Retain copyright and license notices when redistributing.

- Board support, display, sensor, touch, fonts and component sources are derived from [Seeed Studio's OSHW-reTerminal-Sticky ESP-IDF examples](https://github.com/Seeed-Projects/OSHW-reTerminal-Sticky/tree/7b47ebec7148d90cd5e2374e9a30e41ecc1e879d/examples/esp-idf). See the [original MIT notice](firmware/LICENSE). Local adaptations include the music UI, touch gestures, display shadow initialization and SSD1677 standby handling.
- The bundled [Espressif button component](firmware/components/button/) retains its [Apache 2.0 license](firmware/components/button/license.txt) and [upstream patch notes](firmware/components/button/LOCAL_PATCHES.md).
- The Bluetooth GAP helpers in `firmware/main/esp_hid_gap.c` and `.h` derive from [ESP-IDF v5.4 HID examples](https://github.com/espressif/esp-idf/tree/v5.4/examples/bluetooth). Their SPDX notices specify Unlicense OR CC0-1.0. The project configures BLE bonding and consumer volume keys.
- Spotify and Seeed Studio names identify compatible products. This repository grants no rights to Spotify content, branding or third-party recordings. Supply your own developer application and comply with [Spotify's developer terms](https://developer.spotify.com/terms).
