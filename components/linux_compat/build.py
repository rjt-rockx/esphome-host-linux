"""Adapt generated sources after ESPHome copies them and before Ninja builds."""

from pathlib import Path

import esphome
from esphome.components import host
from esphome.core import CORE
from esphome.helpers import write_file_if_changed


def _patch_sources():
    root = CORE.relative_build_path("src", "esphome", "components")
    if "linux_gpio" in CORE.loaded_integrations:
        # InternalGPIOPin is a concrete alias now. Supply the real implementation
        # of host::HostGPIOPin instead of inheriting from the final stub.
        write_file_if_changed(
            root / "host/gpio.h", '#include "esphome/components/linux_gpio/gpio.h"\n'
        )
        write_file_if_changed(
            root / "host/gpio.cpp", "// Implemented in linux_gpio/gpio.cpp\n"
        )
    if "linux_spi" in CORE.loaded_integrations:
        _patch(
            root / "spi/spi.cpp",
            "// Linux spidev",
            [
                (
                    "#if !defined(USE_ESP32) && !defined(USE_ARDUINO) && !defined(USE_ZEPHYR)",
                    "#if !defined(USE_HOST) && !defined(USE_ESP32) && !defined(USE_ARDUINO) && !defined(USE_ZEPHYR)",
                ),
            ],
        )
    if "linux_i2c" in CORE.loaded_integrations:
        _patch_seesaw_readbuf(root / "seesaw/seesaw.cpp")
        _patch_seesaw_dump_summary(root / "seesaw")
    if "web_server" in CORE.loaded_integrations:
        upstream = Path(esphome.__file__).parent / "components"
        # The native host normally omits the server implementation. Supply
        # upstream's event encoder and response helpers with our socket layer.
        for name in ("chunk.h", "stream_head.h", "captive_dns.h", "origin.h"):
            src = upstream / "web_server_base" / name
            write_file_if_changed(root / "web_server_base" / name, src.read_text())
        names = [
            "event_source.cpp",
            "list_entities.cpp",
            "web_server.cpp",
            "event_source.h",
            "list_entities.h",
            "web_server.h",
        ]
        if CORE.config["web_server"]["version"] == 1:
            names.append("web_server_v1.cpp")
        for name in names:
            text = (upstream / "web_server" / name).read_text()
            text = text.replace(
                "(defined(USE_ESP32) || defined(USE_ARDUINO))",
                "(defined(USE_ESP32) || defined(USE_ARDUINO) || defined(USE_HOST))",
            )
            write_file_if_changed(root / "web_server" / name, text)
    if "mqtt" in CORE.loaded_integrations:
        _patch_mqtt(root)


def _patch(path: Path, marker: str, replacements: list[tuple[str, str]]) -> None:
    if not path.exists():
        return
    src = path.read_text()
    if marker in src:
        return  # already patched
    new = src
    for old, repl in replacements:
        if old not in new:
            raise RuntimeError(
                f"Linux host build: expected fragment not found in {path}:\n{old}"
            )
        new = new.replace(old, repl)
    new = new + "\n" + marker + "\n"
    path.write_text(new)


LWIP_DNS_H = """\
#pragma once
// Host stub for lwip/dns.h. The MQTT component compiles a DNS resolution path
// that calls into lwip; on host we defer DNS to libmosquitto so this stub
// pretends every lookup succeeds immediately. mqtt_client.cpp then bypasses
// its asynchronous resolution state and calls start_connect_() with the
// hostname string verbatim.

#include <cstdint>
#include "lwip/err.h"
#include "esphome/components/network/ip_address.h"  // brings ip_addr_t = in_addr

namespace esphome::network {
struct IPAddress;
}

using dns_found_callback = void (*)(const char *name, const ip_addr_t *ipaddr, void *callback_arg);

inline err_t dns_gethostbyname_addrtype(const char *name, ip_addr_t *addr, dns_found_callback /*cb*/, void * /*arg*/,
                                        int /*addrtype*/) {
  if (addr != nullptr)
    *addr = {};
  return 0;  // ERR_OK — caller proceeds straight to start_connect_().
}

#define LWIP_DNS_ADDRTYPE_IPV4 0
#define LWIP_DNS_ADDRTYPE_IPV6_IPV4 1
"""

LWIP_ERR_H = """\
#pragma once
// Host stub for lwip/err.h.

#include <cstdint>

using err_t = int8_t;
#define ERR_OK 0
#define ERR_INPROGRESS -5
#define ERR_ARG -16
"""


def _ensure_lwip_stubs(project_dir: Path) -> None:
    lwip_dir = project_dir / "src" / "lwip"
    lwip_dir.mkdir(parents=True, exist_ok=True)
    for name, content in (("dns.h", LWIP_DNS_H), ("err.h", LWIP_ERR_H)):
        p = lwip_dir / name
        if not p.exists() or p.read_text() != content:
            p.write_text(content)


def _patch_seesaw_readbuf(path: Path) -> None:
    """Adafruit Seesaw firmware requires >=250us between the register-address
    write and the subsequent read on the same transaction. On Arduino the Wire
    library's latency masks this, but on Linux user-space I2C the two ioctls
    are too fast and reads come back garbage/zero (encoder position stays at
    0 or flickers). Inject a delayMicroseconds(250) between the write and the
    read in ssieb/esphome_components/seesaw's readbuf()."""
    if not path.exists():
        return
    src = path.read_text()
    marker = "// PI_HOST_PATCHED_SEESAW"
    if marker in src:
        return
    needle = (
        "  i2c::ErrorCode err = this->write(sendbuf, 2);\n"
        "  if (err != i2c::ERROR_OK)\n"
        "    return err;\n"
        "  return this->read(buf, len);"
    )
    if needle not in src:
        return
    repl = (
        "  i2c::ErrorCode err = this->write(sendbuf, 2);\n"
        "  if (err != i2c::ERROR_OK)\n"
        "    return err;\n"
        "  delayMicroseconds(250);  " + marker + "\n"
        "  return this->read(buf, len);"
    )
    path.write_text(src.replace(needle, repl, 1))


def _patch_mqtt(root):
    _ensure_lwip_stubs(CORE.relative_build_path())
    # The IPv4-only host branch lacks the is_set() used by MQTT discovery.
    ipv4 = "  IPAddress(const ip_addr_t *other_ip) { ip_addr_ = *other_ip; }"
    _patch(
        root / "network/ip_address.h",
        "// Linux MQTT IPv4 discovery",
        [(ipv4, ipv4 + "\n  bool is_set() const { return this->ip_addr_.s_addr != 0; }")],
    )
    mqtt_root = root / "mqtt"
    _patch(
        mqtt_root / "mqtt_client.h",
        marker="// PI_HOST_PATCHED_MQTT",
        replacements=[
            (
                '#if defined(USE_ESP32)\n#include "mqtt_backend_esp32.h"',
                '#if defined(USE_HOST)\n#include "mqtt_backend_host.h"\n'
                '#elif defined(USE_ESP32)\n#include "mqtt_backend_esp32.h"',
            ),
            (
                "#if defined(USE_ESP32)\n  MQTTBackendESP32 mqtt_backend_;",
                "#if defined(USE_HOST)\n  MQTTBackendHost mqtt_backend_;\n"
                "#elif defined(USE_ESP32)\n  MQTTBackendESP32 mqtt_backend_;",
            ),
            (
                '#include "lwip/ip_addr.h"',
                '#if !defined(USE_HOST)\n#include "lwip/ip_addr.h"\n#endif',
            ),
        ],
    )


def _patch_seesaw_dump_summary(seesaw_dir: Path) -> None:
    """ESPHome 2026.9 changed GPIOPin::dump_summary() to write into a caller
    buffer; ssieb's seesaw still overrides the old std::string form, which no
    longer compiles on any platform. Port SeesawGPIOPin to the new signature."""
    header = seesaw_dir / "seesaw.h"
    if (
        not header.exists()
        or "std::string dump_summary() const override;" not in header.read_text()
    ):
        return  # not used, or already on the new API upstream
    _patch(
        seesaw_dir / "seesaw.h",
        marker="// PI_HOST_PATCHED_SEESAW_SUMMARY",
        replacements=[
            (
                "  std::string dump_summary() const override;",
                "  size_t dump_summary(char *buffer, size_t len) const override;",
            ),
        ],
    )
    _patch(
        seesaw_dir / "seesaw.cpp",
        marker="// PI_HOST_PATCHED_SEESAW_SUMMARY",
        replacements=[
            (
                "std::string SeesawGPIOPin::dump_summary() const {\n"
                '  return str_sprintf("%u via SeeSaw", this->pin_);\n'
                "}",
                "size_t SeesawGPIOPin::dump_summary(char *buffer, size_t len) const {\n"
                '  return buf_append_printf(buffer, len, 0, "%u via SeeSaw", this->pin_);\n'
                "}",
            ),
        ],
    )


# Components load this file directly so external_components allowlists still
# work without selecting linux_compat. Native builds ignore PlatformIO scripts.
host.copy_files = _patch_sources
