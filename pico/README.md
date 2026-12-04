# Pico hands and HDMI eyes

These parts let the Raspberry Pi 5 see another computer's screen and use its keyboard and mouse, the way a
"plug-in AI box" does. They cost about US$20 in total and you only buy them once.

- **Eyes:** an HDMI-to-USB capture stick plugged into the Pi. The other computer's HDMI cable goes into the stick.
- **Hands:** a Raspberry Pi Pico plugged into the other computer's USB port. That computer sees it as a normal
  keyboard and mouse. The Pi sends it orders over three wires.

The Pi side is `pi/hdmihands.py`. The Pico side is the two files in this folder.

## Parts

| Part | Rough price | Notes |
|---|---|---|
| HDMI-to-USB capture stick (UVC, for example the MS2109 type) | US$12-15 | Any stick that says "UVC" or "no driver needed" should work |
| Raspberry Pi Pico (RP2040) | US$4 | Get the version with header pins already soldered on, or solder them yourself |
| 3 female-to-female jumper wires | under US$1 | |
| USB cable for the Pico (micro-USB) | you probably have one | This goes from the Pico to the other computer |
| Push button (optional) | under US$1 | The stop button |

## Wiring: 3 wires

The Pi and the Pico both use 3.3 V signals, so they connect directly. No resistors are needed.

| Pico pin | | Pi pin |
|---|---|---|
| GP0 (TX), physical pin 1 | goes to | GPIO15 (RXD), physical pin 10 |
| GP1 (RX), physical pin 2 | goes to | GPIO14 (TXD), physical pin 8 |
| GND, physical pin 3 | goes to | GND, physical pin 6 |

TX ("talk") on one board always goes to RX ("listen") on the other.

Do **not** connect the Pico's power pins (VBUS, VSYS, 3V3) to the Pi. The Pico gets its power from the other
computer's USB port.

### Optional stop button

Wire a push button from **GP15 (physical pin 20)** to **GND (physical pin 18)**. While you hold it down, the Pico
lets go of every key and mouse button and refuses every order. When you let go, it works again. If you don't wire a
button, nothing changes: the pin is pulled up inside the chip and reads "not pressed".

## Put CircuitPython on the Pico

1. Hold the white BOOTSEL button on the Pico and plug it into your PC. A drive called `RPI-RP2` appears.
2. Download CircuitPython 9 for the "Raspberry Pi Pico" from circuitpython.org and drag the `.uf2` file onto
   `RPI-RP2`. The Pico restarts and shows up as a drive called `CIRCUITPY`.
3. Download the CircuitPython 9.x library bundle from circuitpython.org/libraries. From its `lib` folder, copy the
   whole `adafruit_hid` folder into `CIRCUITPY/lib/`.
4. Copy `boot.py` and `code.py` from this folder onto `CIRCUITPY` (replace the `code.py` that is already there).
5. Unplug the Pico and plug it back in. `boot.py` only takes effect on a fresh start.
6. Plug the Pico into the **other** computer (the one you want the Pi to control). It shows up there as a keyboard
   and a mouse. Then connect the 3 wires to the Pi.

## Set up the Pi

1. Turn on the Pi's UART (the serial port on GPIO14/15) and turn off the serial login console that would otherwise
   use it:

   ```
   sudo raspi-config nonint do_serial_hw 0
   sudo raspi-config nonint do_serial_cons 1
   sudo reboot
   ```

   After the reboot, `/dev/serial0` should exist.
2. Install pyserial in the hub's Python. `install.sh` and `update.sh` already try this, so it is only needed if they
   printed a warning:

   ```
   cd ~/pi-hub/pi
   .venv/bin/pip install pyserial
   ```

   OpenCV (used for the capture stick) usually comes along with indra-ocr, the photo word reader. If indra-ocr did not
   install, add it yourself: `.venv/bin/pip install opencv-python-headless`.
3. Plug the capture stick into one of the Pi's USB ports and the other computer's HDMI cable into the stick.
4. Restart the hub. On the Pi's screen, open `http://localhost:8800/api/hdmi/status`. It says whether it found the
   eyes and the hands, and gives a plain reason when it didn't. `http://localhost:8800/api/hdmi/frame.jpg` shows the
   other computer's screen.

Settings in `pi/config.json` (both optional):

- `"hdmi_device": 0` or `"/dev/video0"` picks the capture stick by hand. Normally it is found by its name.
- `"pico_port": "/dev/serial0"` is the serial port the Pico is wired to. That is the default.

## How the Pi talks to the Pico

One line of JSON per order, at 115200 baud. The Pico answers each order with one line: `{"id":1,"ok":true}`, or
`{"id":1,"ok":false,"error":"..."}`.

| Order | Example |
|---|---|
| move (absolute, 0..32767 each way) | `{"id":1,"do":"move","x":16384,"y":16384}` |
| click (left/right/middle, 1 or 2 presses) | `{"id":2,"do":"click","button":"left","count":2}` |
| scroll (-10..10, positive scrolls down) | `{"id":3,"do":"scroll","lines":3}` |
| type (up to 500 characters, plain ASCII and new lines) | `{"id":4,"do":"type","text":"hello\n"}` |
| keys (up to 4 held together, adafruit_hid Keycode names) | `{"id":5,"do":"keys","keys":["CONTROL","C"]}` |
| ping | `{"id":6,"do":"ping"}` |

Safety rules inside the Pico: at most 40 orders a second, unknown orders are refused, `type` over 500 characters is
refused, a click or scroll before the first move is refused (so the pointer never jumps to a corner by accident), and
the stop button halts everything while held. The Pi checks the same limits before it sends anything.

There are no web routes that act on the other computer. The routes only show status and the screen. Actions are Python
functions in `pi/hdmihands.py` that another module calls after asking you for approval.

## Not tried yet

All of this was written and tested on a Windows PC, without any of the hardware. What was really tested there:
the Pico's order checking (`code.py` loaded in ordinary Python), the bytes of the mouse report, and the Pi side
against a pretend serial port and a pretend capture stick (`tests/test_hdmihands.py`). Not tried yet:

- `boot.py` on a real Pico: whether the absolute mouse descriptor is accepted and moves the pointer correctly on
  Windows, macOS and Linux.
- `code.py` on a real Pico: the UART, the stop button, typing speed, and whether Windows' lock screen accepts the
  typed PIN.
- A real capture stick on the Pi 5: whether it is found by name, whether it gives 1920x1080 MJPG, and how stale the
  first picture is.
- The Pi's UART (`/dev/serial0`) on a Pi 5 with the commands above.
- How long typing 500 characters takes. The Pi waits 2 seconds plus 0.03 seconds per character for the answer; if the
  Pico types slower than that, the Pi will report a timeout even though the typing finishes.
