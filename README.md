# Sticky Music

[繁體中文](README-ZH.md) · [Setup](#quick-start) · [Display measurements](DISPLAY_PERFORMANCE.md) · [Source and licenses](NOTICE.md)

Turn a [Seeed Studio reTerminal Sticky](https://github.com/Seeed-Projects/OSHW-reTerminal-Sticky) into a touch remote and four-shade e-paper now-playing display for Spotify on Mac and iPhone.

<p align="center">
  <img src="docs/portrait.png" width="26%" alt="Portrait layout with album cover, device, battery and playback controls">
  &nbsp;
  <img src="docs/landscape.png" width="67%" alt="Landscape layout with artwork on the left and controls on the right">
</p>

*Rendered by the app with [original example artwork and fictional track details](docs/render_demo.py). The control page and menu bar app use Traditional Chinese.*

**Keep the Mac awake and the bridge running**, even when listening on iPhone. Spotify plays audio on the selected device. Sticky displays the artwork and sends controls. Bluetooth handles iPhone volume keys only.

## Controls

| On Sticky | Action |
| --- | --- |
| Tap the cover or centre button | Play / pause |
| Swipe left / right or tap the arrows | Next / previous track |
| Tap the device name | Switch between your configured Mac and iPhone |
| Hold the name for at least 0.65 seconds, then release | Open the Spotify Connect device list. Tap a row to select or tap the header to dismiss |
| Top physical button | Lock / unlock touch |
| Middle / bottom buttons | Volume up / down |
| Rotate the display | Switch portrait and landscape automatically. Flat keeps the last orientation |

**Known behaviour in this version:** switching devices can pause playback. Tap the cover to resume. Both directions were verified in six hardware transfers, averaging 3.31 seconds from touch to completed display update. This version preserves that behaviour.

## Quick start

You need a reTerminal Sticky, USB data cable, macOS 13 or later, Python 3.12, Git and [ESP-IDF v5.4 for ESP32-S3](https://docs.espressif.com/projects/esp-idf/en/v5.4/esp32s3/get-started/). Use the Spotify desktop app for local control. For cross-device control, use [Spotify Premium](https://developer.spotify.com/documentation/web-api/reference/transfer-a-users-playback) and your own Spotify developer app.

### 1. Clone and build

**Flashing replaces the installed firmware.** Back up anything you need first. See Seeed's [factory firmware guide](https://github.com/Seeed-Projects/OSHW-reTerminal-Sticky/tree/main/firmware) for recovery. Quit any running bridge or serial monitor before flashing.

```bash
git clone https://github.com/xiaoyh-code/Sticky-Music.git
cd Sticky-Music
ls /dev/cu.*
```

Compare the list with the board unplugged and plugged in. Use the actual USB port below. Adjust the ESP-IDF path for your installation. The subshell keeps ESP-IDF's Python separate from the Mac bridge.

```bash
(
  set -e
  . "$HOME/esp/esp-idf/export.sh"
  cd firmware
  idf.py build
  idf.py -p /dev/cu.usbmodemEXAMPLE flash
)
```

The included defaults select ESP32-S3, 32 MB flash, octal PSRAM and the custom partition table. On a new board, use the full flash command above. Wait for **Waiting for Mac**.

### 2. Set up the Mac bridge

From the project root, run these commands once.

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r mac/requirements.txt
mkdir -p -m 700 private
cp -n settings.example.json private/settings.json
open -e private/settings.json
```

Save the file as plain JSON. Restart the bridge after changing it.

| Setting | What to enter |
| --- | --- |
| `port` | The same USB port used to flash. `STICKY_PORT` overrides it |
| `mac` | Exact Mac **device name displayed in Spotify Connect**, not the browser player |
| `iphone` | Leave empty for a single smartphone named with “iPhone”, or enter its exact Spotify name |
| `interface` | Usually `en0`. Check the Wi-Fi device with `networksetup -listallhardwareports` |

```bash
.venv/bin/python -u mac/bridge.py
```

Open [the local control page](http://127.0.0.1:47361) on the Mac. Allow macOS automation and local network access if prompted. Play a track in Spotify. The page should show the cover and **USB 已連接**. With no Spotify login, the bridge can read and control the local desktop app via AppleScript.

### 3. Pair Wi-Fi and Spotify

1. With USB connected, open **Wi-Fi 配對**. Enter a 2.4 GHz network reachable from the Mac and select **經 USB 配對**. Wait for the reboot and **Wi-Fi 已連接** before unplugging. The Mac can use a different band on the same LAN.
2. In the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard), create a Web API app and register exactly `http://127.0.0.1:47361/callback`. Under **Spotify Connect 裝置**, enter the **Client ID** and select **登入 Spotify**. No client secret is needed. OAuth uses PKCE with `user-read-playback-state` and `user-modify-playback-state`.
3. Sign into the same account on both devices. Select **This iPhone** in Spotify to make the phone available. On iPhone, open Settings → Bluetooth and pair **Sticky Music** for volume control. Start at low volume.
4. Tap the device name, then check the active device in Spotify. If playback pauses, tap the cover. Hold the name to see available devices if quick switching cannot find a unique match.

### Optional menu bar app

Stop the foreground bridge with Ctrl+C first. With Apple's command line tools installed, run the following from the project root.

```bash
touch private/bridge.log
./mac/build-menu.sh
open "Sticky Music.app"
```

Keep the app in the project folder beside `mac/`, `.venv/` and `private/`. Use **預覽與 Wi-Fi 配對** to reopen the page.

## How it works

```text
Spotify desktop / Spotify Connect
              ↕ AppleScript or Web API
        Mac bridge + renderer  ← localhost preview
              ↕ USB or local Wi-Fi
        Sticky ESP32-S3        → Bluetooth HID → iPhone volume
              ↓
        800 × 480 e-paper
```

The bridge prepares both orientations, preloads up to two queue covers and sends compressed changes. Sticky caches four covers in PSRAM and advances progress locally. New artwork and rotations use full Gray4 refresh. Same-cover controls use differential monochrome updates, with a Gray4 cleanup after 12 partial updates. The [SSD1677 measurements](DISPLAY_PERFORMANCE.md) distinguish panel timing from Spotify response time. SSD2677 is auto-detected but unverified in this project.

## Troubleshooting and privacy

| Symptom | Check |
| --- | --- |
| Only the Mac preview works | Check `port`, cable and other apps holding the serial port. Restart after editing settings |
| USB works but Wi-Fi does not | Confirm the interface, allow TCP and UDP 47362 on the LAN, and disable client isolation. Re-pair over USB if the pairing key changed |
| No iPhone or no quick switch | Open Spotify on both devices, allow Local Network on iPhone, check names and select an active player. Browser players are excluded from quick switch |
| No Bluetooth volume | Confirm pairing and that Spotify reports the phone as active. The Wi-Fi bridge must still be reachable |
| No upcoming artwork | Spotify may return an empty queue. Artwork transfers on demand |

Use a trusted LAN. The preview binds to loopback on port 47361. Wi-Fi messages are authenticated but display data is not encrypted. Never expose the bridge to the Internet. Keep `private/` local. It holds settings, the pairing key, OAuth tokens and potentially sensitive logs. Wi-Fi credentials are sent over USB and stored on the board. Clear board storage before giving it away.

## Project layout and testing

| Path | Contents |
| --- | --- |
| [firmware/main](firmware/main/) | Touch, orientation, e-paper, power, Wi-Fi and BLE HID |
| [firmware/components](firmware/components/) | Seeed and third-party drivers |
| [mac](mac/) | Python bridge, renderer, local web UI and Swift menu bar app |
| [settings.example.json](settings.example.json) | Non-secret device configuration template |
| [DISPLAY_PERFORMANCE.md](DISPLAY_PERFORMANCE.md) | Hardware timings and repeatable test procedure |

Run `.venv/bin/python -m unittest discover -s mac` on macOS. The tests use simulated device responses. For a display-only hardware run, stop the bridge and run `.venv/bin/python mac/bench_display.py` with USB and Wi-Fi paired. Restart the bridge afterwards.

Independent community project. See [MIT license](LICENSE) and [third-party notices](NOTICE.md). No Spotify audio, credentials or commercial album artwork are included.
