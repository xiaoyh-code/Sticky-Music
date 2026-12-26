# Sticky Music

[English](README.md) · [實機測速](DISPLAY_PERFORMANCE.md) · [來源及授權](NOTICE.md)

將 [Seeed Studio reTerminal Sticky](https://github.com/Seeed-Projects/OSHW-reTerminal-Sticky) 變成 Spotify 墨水屏遙控器。封面用四階灰階顯示，螢幕會跟住機身方向旋轉。你可以用 Sticky 控制 Mac 或 iPhone 播歌，亦可以直接切換播放裝置。

<p align="center">
  <img src="docs/portrait.png" width="26%" alt="直向顯示封面、歌名、裝置及按鈕">
  &nbsp;
  <img src="docs/landscape.png" width="67%" alt="橫向顯示，左邊係封面，右邊係播放控制">
</p>

*示意圖由實際顯示程式配合[自製封面及虛構歌曲資料](docs/render_demo.py)產生。*

**就算用 iPhone 播歌，Mac 都要保持開機、唔好進入睡眠，並繼續執行橋接程式。** Mac 負責讀取 Spotify 資料、處理封面同轉發指令。音樂由所選裝置播放。藍牙只用嚟控制 iPhone 音量。

## 操作

| 操作 | 功能 |
| --- | --- |
| 輕觸封面或中間播放掣 | 播放／暫停 |
| 向左／向右掃，或撳左右箭嘴 | 下一首／上一首 |
| 單撳頂部裝置名 | 喺指定 Mac 同 iPhone 之間切換 |
| 長按裝置名至少 0.65 秒再放手 | 開啟 Spotify Connect 清單。撳一行選擇裝置，再撳頂部可收起 |
| 最上面實體掣 | 鎖定／解鎖觸控 |
| 中間／最下面實體掣 | 加大／減細音量 |
| 旋轉機身 | 自動切換橫直畫面，平放時保留上次方向 |

**已知限制**　目前版本切換播放裝置後可能會暫停，撳一下封面即可繼續。實機測試兩個方向合共六次切換都成功，由觸控到畫面完成平均 3.31 秒。

## 需要準備

- reTerminal Sticky、可傳資料嘅 USB 線、2.4 GHz Wi-Fi。
- macOS 13 或以上、Git、Python 3.12、Spotify 桌面版。
- [ESP-IDF v5.4 安裝指南](https://docs.espressif.com/projects/esp-idf/en/v5.4/esp32s3/get-started/)。
- 跨裝置控制需要 [Spotify Premium](https://developer.spotify.com/documentation/web-api/reference/transfer-a-users-playback) 同自己建立嘅 Spotify Web API 應用程式。

## 1. 下載同燒錄

**燒錄會覆蓋現有韌體。** 請先備份需要嘅資料。要還原原廠系統，可參考 [Seeed 官方韌體指南](https://github.com/Seeed-Projects/OSHW-reTerminal-Sticky/tree/main/firmware)。燒錄前退出橋接程式同其他使用序列埠嘅工具。

```bash
git clone https://github.com/xiaoyh-code/Sticky-Music.git
cd Sticky-Music
ls /dev/cu.*
```

比較插線前後嘅清單，將下方範例埠改成你部 Sticky 嘅實際路徑。ESP-IDF 如果裝喺其他位置，亦要改第一個路徑。

```bash
(
  set -e
  . "$HOME/esp/esp-idf/export.sh"
  cd firmware
  idf.py build
  idf.py -p /dev/cu.usbmodemEXAMPLE flash
)
```

專案已設定 ESP32-S3、32 MB Flash、Octal PSRAM 同自訂分區。第一次燒錄請用完整嘅 `flash`。重新啟動後應顯示 **Waiting for Mac**。

## 2. 設定 Mac

喺專案根目錄執行以下指令。

```bash
python3.12 -m venv .venv
.venv/bin/python -m pip install -r mac/requirements.txt
mkdir -p -m 700 private
cp -n settings.example.json private/settings.json
open -e private/settings.json
```

將設定檔儲存為純文字 JSON。每次修改後重新啟動橋接程式。

| 欄位 | 填寫方法 |
| --- | --- |
| `port` | 燒錄時用嘅 USB 路徑。亦可以用環境變數 `STICKY_PORT` 覆蓋 |
| `mac` | Spotify Connect 清單入面 Mac 桌面版嘅完整裝置名，唔好揀 Web Player |
| `iphone` | 只有一部名稱含 iPhone 嘅手機可以留空。自訂名稱或多部手機請填完整裝置名 |
| `interface` | 一般係 `en0`，可用 `networksetup -listallhardwareports` 查 Wi-Fi 對應裝置 |

```bash
.venv/bin/python -u mac/bridge.py
```

開啟 [Mac 本機控制頁](http://127.0.0.1:47361)，按 macOS 提示允許自動化同本機網絡權限。喺 Spotify 桌面版播歌，確認預覽見到封面同「USB 已連接」。未授權 Spotify Connect 前，程式可透過 AppleScript 控制本機桌面版。

## 3. 配對 Wi-Fi、Spotify 同 iPhone

1. 保持 USB 接駁，展開「Wi-Fi 配對」，輸入同 Mac 互通嘅 2.4 GHz 網絡資料，撳「經 USB 配對」。等 Sticky 重啟並顯示「Wi-Fi 已連接」先拔線。
2. 喺 [Spotify Developer Dashboard](https://developer.spotify.com/dashboard) 建立 Web API App。Redirect URI 要完全相同，填入 `http://127.0.0.1:47361/callback`。
3. 展開「Spotify Connect 裝置」，填入 Client ID，撳「登入 Spotify」。程式使用 OAuth PKCE，唔需要 Client Secret。權限包括 `user-read-playback-state` 同 `user-modify-playback-state`。
4. iPhone 同 Mac 登入同一 Spotify 帳戶。喺 Spotify 揀「此 iPhone」播放，再去 iPhone「設定 → 藍牙」配對 **Sticky Music**，由低音量開始試兩粒實體掣。
5. 單撳 Sticky 頂部裝置名，喺 Spotify 確認播放裝置有冇轉換。切換後如暫停，撳封面繼續。

## 4. 選用 Mac 選單列 App

先用 Ctrl+C 停止前台橋接程式。安裝 Apple Command Line Tools 後執行以下指令。

```bash
touch private/bridge.log
./mac/build-menu.sh
open "Sticky Music.app"
```

請將 App 留喺專案根目錄，與 `mac/`、`.venv/`、`private/` 放埋一齊。撳選單列圖示中嘅「預覽與 Wi-Fi 配對」即可重開控制頁。

## 畫面更新同效能

Mac 預先處理最多兩首歌嘅封面，Sticky 用 PSRAM 快取四張封面。橫直版共用同一張圖，進度條由 ESP32 自行計時。換封面或轉方向會完整刷新灰階畫面。同一封面嘅控制狀態改變用黑白差分刷新，累積 12 次後下一次用灰階清屏。

實測 SSD1677 局部刷新平均 0.77 秒，完整灰階約 1.49 秒，未計 Spotify 回應。詳見[測試紀錄](DISPLAY_PERFORMANCE.md)。韌體支援自動識別 SSD2677，但本專案未用該款面板實測。

## 常見問題

| 現象 | 檢查方法 |
| --- | --- |
| 只見 Mac 預覽 | 檢查 USB 線、`port` 同其他佔用序列埠嘅程式 |
| USB 正常但 Wi-Fi 連唔到 | 確認網絡介面、路由器無隔離用戶端、本機網絡允許 TCP／UDP 47362。換過配對金鑰要重新用 USB 配對 |
| 搵唔到 iPhone | 兩邊都開 Spotify，允許 iPhone 本機網絡權限，揀一部裝置開始播放，核對設定檔名稱 |
| 手機音量冇反應 | 檢查 BLE 配對、播放裝置同 Mac 橋接程式是否在線 |
| 冇預載 | Spotify 可能回傳空佇列，切歌時會按需要載入封面 |

只應喺可信任嘅區域網絡使用。預覽頁只綁定本機 47361。Wi-Fi 訊息有身分驗證，但畫面資料未加密。請勿向互聯網開放連接埠。設定、OAuth 憑證、配對金鑰同 Log 都喺 `private/`，唔好上傳。Wi-Fi 資料經 USB 寫入裝置，轉讓前請清除裝置儲存資料。

## 專案結構

- [firmware/main](firmware/main/) 包含觸控、旋轉、顯示、Wi-Fi 同 BLE HID。
- [firmware/components](firmware/components/) 包含 Seeed 同第三方驅動。
- [mac](mac/) 包含 Python 橋接程式、畫面產生器、網頁及 Swift 選單列 App。
- [settings.example.json](settings.example.json) 係可複製嘅設定範本。

喺 macOS 執行 `.venv/bin/python -m unittest discover -s mac` 可測試模擬裝置切換、資料傳輸同畫面。實機顯示測試要先停橋接程式，保持 USB 同 Wi-Fi 接駁，執行 `.venv/bin/python mac/bench_display.py`，完成後重新啟動橋接程式。

本專案由社群獨立開發。複製或修改時請保留 [MIT 授權](LICENSE) 同[第三方聲明](NOTICE.md)。
