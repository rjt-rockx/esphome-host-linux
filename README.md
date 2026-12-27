# esphome-host-linux

ESPHome components for Linux single-board computers. Connect sensors and actuators to a Raspberry Pi with GPIO, SPI, I2C, SocketCAN and Bluetooth.

## How it works

The components use the Linux kernel interfaces and BlueZ to run ESPHome devices on the `host` platform. They also support the ESPHome web server and MQTT. The build adapts generated sources in the device build directory and leaves the installed ESPHome package unchanged.

## What works

- **`linux_gpio`** -- GPIO via the kernel character-device v2 ABI (`<linux/gpio.h>`, **no external library**). Input, output, internal pulls, and edge interrupts. Per-pin `chip:` selects the gpiochip (defaults to `/dev/gpiochip0`); optional `debounce_us:` enables kernel-side debounce.
- **`linux_i2c`** -- *(deprecated)* I2C via `/dev/i2c-N` ioctls. ESPHome **2026.6.0** added native host I2C upstream ([#14489](https://github.com/esphome/esphome/pull/14489)) -- prefer `i2c: { device: /dev/i2c-N }`. `linux_i2c` still works and emits a deprecation warning at build time; stock `i2c:`-based sensors (BME280, etc.) work either way.
- **`linux_spi`** -- SPI via `/dev/spidev*` ioctls. Stock `spi:`-based sensors work (MAX31865, etc.). Upstream `spi:` has no host support, so this component is the only path.
- **`socketcan`** -- CAN bus via the kernel SocketCAN API (`<linux/can.h>`, no external library). A `canbus:` platform. Bring the interface up first with `ip link set canX up type can bitrate N` (the bitrate isn't settable from userspace); the compiled binary needs `cap_net_raw`.
- **`linux_sysfs_sensor`** -- publish any numeric sysfs attribute (SoC temperature, hwmon volts, IIO ADC) as a `sensor:` with an explicit `path:` + `scale:`. No auto-discovery -- `hwmonN`/`iio:deviceN` indices aren't stable across boots, so pin the exact path (check `cat /sys/class/hwmon/hwmon*/name` first).
- **`linux_w1`** -- 1-Wire via kernel `/sys/bus/w1/`. DS18B20 and friends.
- **`linux_time`** -- expose the kernel wall clock as a `time:` platform.
- **UART** -- ESPHome's upstream `uart:` already handles `port: /dev/ttyXXX` on host.
- **`web_server`** -- serves the ESPHome UI, REST endpoints and event stream over POSIX sockets. For authentication use `auth.type: basic`. Digest authentication is unsupported on host.
- **`mqtt`** -- uses libmosquitto for the host transport.
- **`esp32_ble_tracker`** -- scans via BlueZ D-Bus or raw HCI and forwards advertisements to BLE sensors, GATT clients and Bluetooth proxy.

Tested on Pi 5 (Debian 13 trixie, kernel 6.12). CI also compiles every example on plain ubuntu-latest.

## Requirements

Use Python 3.12 or newer and a C++20 compiler, for example on Raspberry Pi OS Trixie or Debian 13. ESPHome 2026.12.2 builds host binaries with Ninja. Install the following dependencies or use `make bootstrap` on a Pi.

- `libmosquitto-dev`, `libsystemd-dev`, `libmbedtls-dev`, `ninja-build`, `bluez`, `libcap2-bin`, `build-essential` (no lgpio needed -- `linux_gpio` talks to the kernel GPIO chardev directly)
- User in the `gpio`, `i2c`, `spi`, `dialout` groups
- ESPHome installed in a venv with `pip install -r requirements.txt`

For BLE, the compiled binary needs `cap_net_admin,cap_net_raw`. After every `esphome compile`:

```bash
scripts/pi-bless-binary.sh .esphome/build/<name>/.pioenvs/<name>/program
```

Pi 5 note: the GPIO header is on `/dev/gpiochip0` via the `pinctrl-rp1` driver (not `gpiochip4`, which some older guides cite).

## Usage

```yaml
external_components:
  - source:
      type: local
      path: components
    # or:
    # source: github://rjt-rockx/esphome-host-linux

esphome:
  name: pi-test

host:
linux_gpio:

api:
logger:

binary_sensor:
  - platform: gpio
    name: "Button"
    pin:
      number: 17
      chip: /dev/gpiochip0
      mode:
        input: true
        pullup: true
      inverted: true

switch:
  - platform: gpio
    name: "LED"
    pin: 27
```

See `examples/` for one runnable file per component.

## Pin numbering

BCM GPIO numbers (the same scheme `gpiozero` and `pinout.xyz` use), not physical header positions. GPIO17 is BCM 17, header pin 11.

## Development

The `Makefile` wraps the inner loop. Set `PI=user@host` once per shell.

```bash
export PI=pi@raspberrypi.local

make bootstrap                                  # apt deps + esphome venv + groups
make validate EXAMPLE=examples/01-gpio-button-led.yaml
make compile  EXAMPLE=examples/01-gpio-button-led.yaml
make run      EXAMPLE=examples/01-gpio-button-led.yaml
make logs
make info
make clean
make help
```

`make validate` runs locally on macOS (no Pi needed) and is the fastest feedback loop.

The repo and scripts are still named `pi-*` because the inner-loop tooling targets Pi conventions (`pi-bootstrap.sh`, `pi-info.sh`, `PI=user@host`). The components themselves are named `linux_*` because the implementations are Linux-generic.

## AI assistance

Substantial parts of this codebase were drafted with AI assistance (Claude Code). The author reviews, tests, and integrates every change on real Raspberry Pi hardware before it lands on `main`, but treat the resulting code with the usual scepticism you'd apply to any third-party component: read it before you ship it.

## License

MIT. See [`LICENSE`](LICENSE).
