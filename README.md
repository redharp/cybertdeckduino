# UNO Q Local Qwen Terminal on GIGA Display

This project runs a tiny Qwen model locally on the Linux side of an Arduino UNO Q and renders its shell-style output line by line on an Arduino GIGA R1 WiFi with the GIGA Display Shield.

## Design

- The UNO Q hosts a private Wi-Fi hotspot named `UnoQ-Stream`.
- Official `llama.cpp` ARM64 `llama-server` runs the official `Qwen2.5-0.5B-Instruct-GGUF` `Q4_K_M` model fully on the UNO Q.
- `uno_q/terminal_server.py` uses the installed Python `Rich` library to compose the ASCII console panel and exposes output as numbered character events at `http://10.42.0.1:8080/events`.
- `giga_receiver/giga_receiver.ino` draws only newly arrived glyph cells on the GIGA Display Shield, avoiding full-screen flashing during generation.
- Bluetooth keyboard input is paired to the UNO Q Linux host; the Python service reads its HID events, echoes each typed character, and submits the prompt on Enter.
- The Waveshare 1.51-inch transparent SSD1309 OLED is driven by the GIGA over SPI and shows the active local model identity.

The previous RGB565 test pattern server is retained in `uno_q/frame_server.py` as a display/network diagnostic fallback.

## Installed Local Models

- Default model: `Qwen/Qwen2.5-0.5B-Instruct-GGUF`
- Default quantization: `qwen2.5-0.5b-instruct-q4_k_m.gguf`
- UNO Q model path: `/home/arduino/unoq_shell/models`
- Runtime: official ARM64 `llama.cpp` release in `/home/arduino/unoq_shell/runtime`
- Tested local generation rate: approximately `10 tokens/sec`

Additional configured model slots live in `uno_q/model_catalog.tsv`:

| ID | Model | Notes |
| --- | --- | --- |
| `qwen-1.5b-q4` | `Qwen2.5-1.5B Instruct Q4_K_M` | Best first upgrade; official Qwen GGUF. |
| `qwen-1.5b-q5` | `Qwen2.5-1.5B Instruct Q5_K_M` | Higher quality, larger and slower. |
| `llama-1b-q4` | `Llama-3.2-1B Instruct Q4_K_M` | Fast 1B option; community GGUF quant. |
| `gemma-2b-q4` | `Gemma-2-2B IT Q4_K_M` | Heaviest option here; keep context short. |

## UNO Q Commands

Deploy the terminal scripts:

```powershell
$adb = "$env:LOCALAPPDATA\Arduino15\packages\arduino\tools\adb\32.0.0\adb.exe"
& $adb shell "mkdir -p /home/arduino/unoq_stream"
& $adb push .\uno_q\terminal_server.py /home/arduino/unoq_stream/terminal_server.py
& $adb push .\uno_q\start_local_terminal.sh /home/arduino/unoq_stream/start_local_terminal.sh
& $adb push .\uno_q\cyberdeck_autostart.sh /home/arduino/unoq_stream/cyberdeck_autostart.sh
& $adb push .\uno_q\model_catalog.tsv /home/arduino/unoq_stream/model_catalog.tsv
& $adb push .\uno_q\download_models.sh /home/arduino/unoq_stream/download_models.sh
& $adb push .\uno_q\select_model.sh /home/arduino/unoq_stream/select_model.sh
& $adb shell "chmod +x /home/arduino/unoq_stream/*.sh"
```

Create a private runtime config on the UNO Q. Do not commit the real file:

```powershell
& $adb push .\uno_q\cyberdeck.env.example /home/arduino/unoq_stream/cyberdeck.env
& $adb shell "nano /home/arduino/unoq_stream/cyberdeck.env"
```

Optional internet mode: set `CYBERDECK_INTERNET_WIFI_SSID` and
`CYBERDECK_INTERNET_WIFI_PASSWORD` in `cyberdeck.env`. If the upstream network
is hidden, also set `CYBERDECK_INTERNET_WIFI_HIDDEN=true`. On boot the UNO Q
will try that Wi-Fi first. If it cannot connect, it falls back to the private
`UnoQ-Stream` hotspot for the GIGA display link.

When the UNO Q joins an upstream Wi-Fi network instead of hosting
`UnoQ-Stream`, the GIGA firmware also needs to join that same network or know
the UNO Q's LAN IP. The hotspot fallback still keeps the current display link
working when the hidden network is absent.

## Model Download And Selection

After the UNO Q has internet access:

```powershell
& $adb shell "/home/arduino/unoq_stream/download_models.sh list"
& $adb shell "/home/arduino/unoq_stream/download_models.sh download qwen-1.5b-q4"
& $adb shell "/home/arduino/unoq_stream/select_model.sh set qwen-1.5b-q4"
& $adb shell "sudo systemctl restart unoq-cyberdeck"
```

Use `download qwen-1.5b-q5`, `download llama-1b-q4`, or `download gemma-2b-q4`
for the other configured slots. If Hugging Face requires accepted license terms,
set `HF_TOKEN` only on the UNO Q shell or in a private, uncommitted local env.

Start local Qwen and the GIGA terminal server, then enable the private display link:

```powershell
& $adb shell "/home/arduino/unoq_stream/start_local_terminal.sh"
& $adb shell "nmcli device wifi hotspot ifname wlan0 con-name UnoQ-Stream ssid UnoQ-Stream password '<your-hotspot-password>'"
```

Submit a prompt over the USB/ADB control connection:

```powershell
& $adb shell "curl -s -X POST --data 'Give me a one-line system status.' http://127.0.0.1:8080/prompt"
```

Status and raw terminal events can be checked while USB remains connected:

```powershell
& $adb shell "curl -s http://127.0.0.1:8080/status; curl -s 'http://127.0.0.1:8080/events?after=0' | head"
```

## Bluetooth Keyboard

The UNO Q owns keyboard input because its Linux Bluetooth/HID stack is better suited to pairing than decoding a HID keyboard in the GIGA display firmware.

With the keyboard in Bluetooth pairing mode:

```powershell
& $adb shell "bluetoothctl --timeout 15 scan on"
& $adb shell "bluetoothctl pair <keyboard-mac>; bluetoothctl trust <keyboard-mac>; bluetoothctl connect <keyboard-mac>"
```

Once paired, set `CYBERDECK_KEYBOARD_MAC` in `/home/arduino/unoq_stream/cyberdeck.env`. Typing should echo directly on the GIGA terminal and pressing Enter should invoke local Qwen.

## GIGA Build

The receiver requires the Arduino Mbed OS GIGA Boards core and `ArduinoGraphics`; `Arduino_H7_Video` is included with the GIGA core.

```powershell
$cli = "$env:LOCALAPPDATA\Programs\Arduino IDE\resources\app\lib\backend\resources\arduino-cli.exe"
& $cli compile --fqbn arduino:mbed_giga:giga .\giga_receiver
& $cli upload --fqbn arduino:mbed_giga:giga -p COM10 .\giga_receiver
```

After upload or reset, allow up to about 30 seconds for the GIGA to join the UNO Q hotspot and populate its terminal.

## Transparent OLED

The status display is a Waveshare 1.51-inch Transparent OLED (`SSD1309`, `128x64`) driven using `U8g2` in 4-wire software-SPI mode:

| OLED | GIGA |
| --- | --- |
| VCC | `3V3` |
| GND | `GND` |
| DIN | `D11` |
| CLK | `D13` |
| CS | `D4` |
| DC | `D5` |
| RST | `D6` |

The OLED displays `Qwen2.5-0.5B Instruct Q4_K_M` as the model running locally on the UNO Q.
