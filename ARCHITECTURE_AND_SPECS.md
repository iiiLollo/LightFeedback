# LightFeedback v2.0 — Architecture, Hardware Protocol & Telemetry Specs

**Repository:** `https://github.com/iiiLollo/LightFeedback`  
**Branches:** `main` (`v1.0.2` stable monolith) | `2.0` (modular plugin architecture)

---

## 1. Four-Layer Modular Plugin Architecture (v2.0)

`LightFeedback v2.0` decouples hardware drivers, game telemetry parsers, and visual LED rules so Star Citizen patches (`4.x` -> `5.x`) or new joystick drivers never force an `.exe` rebuild:

```text
LightFeedback/
├── LightFeedback.exe          # Core controller, system tray UI, USB watcher & plugin loader
├── ARCHITECTURE_AND_SPECS.md  # Technical architecture & protocol reference
├── config/
│   ├── config.json            # Runtime settings (active_game, active_profile, debug)
│   └── leds.json              # Game- & version-agnostic LED rules, colors, & priorities
├── drivers/
│   ├── __init__.py
│   ├── base.py                # Abstract JoystickDriver & GameDriver interfaces
│   ├── virpil.py              # Self-contained Virpil HID proxy (cached paths & 38-byte packets)
│   └── sc_4x.py               # SC 4.x gRPC + protobuf decoder -> normalized semantic state
└── profiles/
    └── sc_4x.json             # Pure SC 4.x protobuf field-to-state map (no RGB colors)
```

### Layer Contracts
1. **Core Controller (`controller_sc_led.py`):**
   * Completely hardware- and game-agnostic: loads `config/config.json`, `config/leds.json`, `profiles/<active_profile>.json`, and dynamically imports external `.py` drivers from `drivers/` via `importlib`.
   * Evaluates `config/leds.json` rules by `priority` (highest first) against normalized state dictionaries, with 3 fallback tiers: `not_connected` -> `rules` -> `connected_default`.
   * **Interruptible Render Loop:** Uses `rule_changed_event` to immediately wake the LED render thread on state transitions instead of waiting out long blink cycles.
   * **USB Hotplug Watcher (`WindowsUsbWatcher`):** Subclasses `pystray`'s Win32 window procedure (`WM_DEVICECHANGE` / `DBT_DEVNODES_CHANGED`) via `ctypes` (zero external dependencies) with a `0.75s` debounce to automatically rescan joysticks when USB devices are plugged or unplugged.
   * Keeps `lightfeedback.log` and `telemetry_dump.jsonl` completely silent unless `"debug": true` in `config/config.json` (errors always log).
2. **Hardware Proxy (`drivers/virpil.py`):**
   * Implements `JoystickDriver` (`supported_vids = [0x3344]`, `refresh_devices()`, `scan_and_apply(r, g, b)`, and `shutdown()`).
   * Owns Virpil VID (`0x3344`) and `0x65` HID protocol defaults internally, while supporting optional overrides under `config["drivers"]["virpil"]` (or legacy top-level keys) in `config/config.json`.
   * **Cached HID Enumeration:** Scans USB VID/PID interfaces (`usage_page 0xFF00`) only at startup, on USB hotplug events, or when triggered from the system tray menu (**Reload Joysticks** / **Reload Config, LEDs & Drivers**). Subsequent color updates and blink cycles write directly to cached HID paths with zero bus-enumeration overhead.
3. **Game Telemetry Driver (`drivers/sc_4x.py`):**
   * Implements `GameDriver.stream(...)` and houses the built-in `FALLBACK_PROFILE` for Star Citizen `4.x`.
   * Connects to `localhost:2942`, streams raw protobuf wire bytes from `/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream`, decodes field tags (`f1`, `f2`, `f3`...), and applies `profiles/sc_4x.json` to emit normalized semantic keys (`in_vehicle`, `gear_state`, `master_mode`, `weapons_shields`, `quantum_spool`).
4. **Agnostic Visual Config (`config/leds.json`) & Wire Map (`profiles/sc_4x.json`):**
   * `profiles/sc_4x.json` maps raw protobuf paths to normalized states (`"up"`, `"moving"`, `"down"`, `"SCM"`, `"NAV"`, `"active"`, `"offline"`, `"spooled"`).
   * `config/leds.json` maps normalized states to LED `mode` (`"fixed"` or `"blink"`), RGB values (`0..3`), blink timings, and rule `priority`.

---

## 2. Verified Virpil USB HID Protocol (`VPC-JOY-20261027`)

* **Vendor ID (VID):** `0x3344`
* **Verified Devices:**
  * `R-VPC Stick WarBRD` — **PID:** `0x40CC`
  * `VPC Stick MT-50CM2` — **PID:** `0x012F`
* **Target HID Interface:** Vendor interface **`usage_page = 0xFF00`** (`interface_number = 1`). Never write LED reports to `usage_page = 0x01`.
* **38-Byte Feature Report (`Command 101` / `0x65`):**
  * Byte `0`: `0x02` (Report ID)
  * Byte `1`: `0x65` (`101` = All RGB LEDs)
  * Bytes `2..36`: `0x80 | ((b & 0x03) << 4) | ((g & 0x03) << 2) | (r & 0x03)`
  * Byte `37`: `0xF0` (`240` terminator)

---

## 3. Star Citizen 4.x Telemetry Map (`profiles/sc_4x.json`)

* **Endpoint:** `localhost:2942` (`GRPC_CLIENT_SERVER_ENABLED=true`)
* **RPC Path:** `/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream` (server reflection is `UNIMPLEMENTED`; stream raw wire bytes directly).
* **Verified Protobuf Paths:**
  * `f3` (exists) -> `in_vehicle: true` (`f3` absent -> `in_vehicle: false` / On Foot)
  * `f3.f2.f8.f1.f2` -> `gear_state`: `1` = `"up"`, `2` = `"moving"`, `3` = `"down"`
  * `f3.f2.f7.f4` -> `master_mode`: `1` = `"SCM"`, `2` = `"NAV"`
  * `f3.f2.f7.f6` -> `weapons_shields`: `1` = `"offline"`, `2` = `"active"`
  * `f3.f2.f7.f7` -> `quantum_spool`: `4` = `"spooled"`

---

## 4. Playbook: Adding Star Citizen `5.x` Support (Zero `.exe` Rebuild)

1. Set `"debug": true` in `config/config.json` and click **Reload Config, LEDs & Drivers**.
2. Record 30 seconds in `telemetry_dump.jsonl` (On Foot -> SCM -> NAV -> Gear Moving -> Gear Down), then set `"debug": false`.
3. Create `profiles/sc_5x.json` (and `drivers/sc_5x.py` if CIG changes the transport/RPC) mapping the new `f`-paths to the exact same normalized keys (`in_vehicle`, `gear_state`, `master_mode`, `weapons_shields`, `quantum_spool`).
4. Set `"active_game": "sc_5x"` and `"active_profile": "sc_5x"` in `config/config.json`—`config/leds.json` works unchanged.
