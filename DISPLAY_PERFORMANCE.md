# Sticky Music display measurements

Tested on an SSD1677 Sticky in portrait orientation over Wi-Fi. The host ran
`mac/bench_display.py` with the normal bridge stopped. The script changes display
frames only. It does not send playback commands. Run the bridge again afterwards.

| Display event | Payload bytes | RX through completed paint | Panel refresh call |
|---|---:|---:|---:|
| Original two-page format, placeholder | 192000 | 2421 ms | 1492 ms |
| Preloaded real Gray4 cover | 5448 | 1595 ms | 1484 ms |
| UI delta, 13 partial updates, average | 2455 | 908 ms | 767 ms |
| UI delta, periodic Gray4 clean | 2455 | 1625 ms | 1485 ms |

Times start immediately after the ESP32 receives the response type byte.
They exclude Spotify, image downloads, polling and prefetch. The art upload
took 220 ms in this run. Results depend on network and panel temperature.
The original-format sample used the new firmware, so it measures the wire
format and display path, not a complete before/after playback benchmark.
Raw measurements are in the local ignored file `private/bench-speed.log`.

The board keeps four 432×432 packed images in PSRAM, validates both reconstructed
pages and compares the displayed artwork region before selecting a waveform.
A different cover, rotation, failed update or 12 prior partial updates requires
Gray4. The SSD1677 compares full-size mono planes, so an unchanged cover has
identical previous and current bits. Partial does not mean a small SPI window.
Visual ghosting requires inspection of the physical panel.

The bridge requests up to two queue covers. An empty queue simply uses on-demand
transfer. Run `.venv/bin/python -m unittest discover -s mac` for protocol tests.
