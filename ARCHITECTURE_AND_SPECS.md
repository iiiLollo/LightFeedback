# LightFeedback v2.0 — Architecture & Technical Specifications

## 1. System Overview

**LightFeedback** is a decoupled, event-driven Windows system-tray daemon written in Python 3.12. It separates **core orchestration** (`controller_sc_led.py`), **hardware transport** (`drivers/virpil.py`), **game telemetry decoding** (`drivers/sc_4x.py`), **schema mapping** (`profiles/sc_4x.json`), and **user lighting rules** (`config/leds.json`) so any layer can be updated or hot-reloaded at runtime without recompiling `LightFeedback.exe`.

```text
┌────────────────────────┐     gRPC (localhost:2942)     ┌─────────────────────────┐
│   Star Citizen 4.x     │ ────────────────────────────► │   drivers/sc_4x.py      │
│ GameTelemetryService   │   Raw Protobuf Frames         │ (StarCitizen4xDriver)   │
└────────────────────────┘                               └───────────┬─────────────┘
                                                                     │ Normalizes via
                                                                     │ profiles/sc_4x.json
                                                                     ▼
┌────────────────────────┐     WM_DEVICECHANGE           ┌─────────────────────────┐
│  Windows OS USB Stack  │ ────────────────────────────► │  controller_sc_led.py   │
│ (Hotplug Notifications)│   Debounced (0.75s)           │ (LightFeedbackController)│
└────────────────────────┘                               └───────────┬─────────────┘
                                                                     │ Evaluates rules in
                                                                     │ config/leds.json
                                                                     ▼
┌────────────────────────┐     USB HID Feature Report    ┌─────────────────────────┐
│ Virpil Alpha Grip(s)   │ ◄──────────────────────────── │   drivers/virpil.py     │
│ (VID 0x3344 / 0xff00)  │   38-byte Packet (Cmd 0x65)   │   (VirpilDriver)        │
└────────────────────────┘                               └─────────────────────────┘
```

---

## 2. Directory & Module Responsibilities

| Path | Role | Key Responsibilities |
| :--- | :--- | :--- |
| `controller_sc_led.py` | Core Orchestrator & Tray UI | Loads configs/profiles, dynamically imports `drivers/*.py`, manages `pystray` icon/menu, attaches `WindowsUsbWatcher`, runs interruptible LED render loop, and evaluates `config/leds.json` rules. Zero hardware or game-specific field knowledge. |
| `drivers/base.py` | Abstract Driver Contracts | Defines `JoystickDriver` (`supported_vids`, `refresh_devices`, `scan_and_apply`, `shutdown`) and `GameDriver` (`stream`). |
| `drivers/virpil.py` | Virpil USB HID Driver | Encapsulates VID `0x3344`, usage page `0xff00` filtering, cached device path enumeration, and 38-byte HID feature report construction (`Report ID 0x02`, `Command 0x65`). |
| `drivers/sc_4x.py` | Star Citizen 4.x gRPC Driver | Probing `grpc.channel_ready_future` for immediate game-launch detection, wire-level protobuf varint/length-delimited decoding (no `.proto` dependency), and path-based normalization. |
| `profiles/sc_4x.json` | Telemetry Schema Mapping | Maps raw protobuf field paths (`f3.f2.f7.*`, `f3.f2.f8.*`) to semantic keys (`in_vehicle`, `gear_state`, `master_mode`, `shields_state`, `weapons_state`, `quantum_spool`). |
| `config/leds.json` | User LED Rules & States | Defines `not_connected`, `connected_idle`, `connected_default`, and priority-sorted `rules` with optional `"ignore": true` flags. |
| `config/config.json` | Runtime Settings | Auto-created on first run (`active_game`, `active_profile`, `grpc_target`, `debug`, `timings`). Excluded from release zips. |

---

## 3. Connection & Telemetry Lifecycle (3-Tier Connection Model)

`StarCitizen4xDriver.stream()` and `LightFeedbackController` distinguish between three baseline connection phases before vehicle rules apply:

1. **Game Closed (`not_connected`)**:
   * `grpc.channel_ready_future(channel).result(timeout=2.0)` times out (`grpc.FutureTimeoutError`).
   * Controller activates `not_connected` (**Steady Dim White** `[1, 1, 1]`).
2. **Game Open / Main Menu (`connected_idle`)**:
   * Star Citizen's gRPC server opens `localhost:2942`, so `channel_ready_future` succeeds immediately before any shard telemetry frame is emitted.
   * `on_connected` fires with `has_received_frame = False`, activating `connected_idle` (**Steady Dim Green** `[0, 1, 0]`).
3. **Spawned in Shard (`connected_default` / Active Vehicle Rules)**:
   * On the first `TelemetryStream` frame, `has_received_frame` flips to `True`.
   * If `in_vehicle` is `false` (On Foot or returned to Main Menu while `f6` snapshot persists), `connected_default` (**Steady Bright Green** `[0, 3, 0]`) is applied.
   * If `in_vehicle` is `true`, priority-sorted rules in `config/leds.json` are evaluated.
4. **Game Exit**:
   * When the gRPC stream terminates or raises `StatusCode.UNAVAILABLE`, `on_waiting("DISCONNECTED")` resets `has_received_frame = False` and immediately reverts the grips to `not_connected` (**Steady Dim White** `[1, 1, 1]`).

---

## 4. Verified Star Citizen 4.x Protobuf Field Map (`profiles/sc_4x.json`)

Decoded via wire-level parser (`_decode_proto_fields` in `drivers/sc_4x.py`):

| Semantic Key | Protobuf Path | Raw Values | Normalized Output | Notes |
| :--- | :--- | :--- | :--- | :--- |
| `in_vehicle` | `f3` | Object present / missing | `true` / `false` | `f3` is emitted only while seated in a vehicle/ship. |
| `gear_state` | `f3.f2.f8.f1.f2` | `"2"`, `"3"`, other | `"moving"`, `"down"`, `"up"` | Landing gear animation and lock state. |
| `master_mode` | `f3.f2.f7.f6` | `"2"`, `"1"` | `"SCM"`, `"NAV"` | Standard Combat Mode vs. Navigation Mode. |
| `shields_state` | `f3.f2.f7.f4` | `"1"`, `"2"` | `"active"`, `"offline"` | Ship shield generator power/online state. |
| `weapons_state` | `f3.f2.f7.f2` | `"4"`, `"2"` | `"active"`, `"offline"` | Ship weapons power/online state. |
| `quantum_spool` | `f3.f2.f7.f7` | `"4"`, `"1"` | `"spooled"`, `"idle"` | `4` when Quantum Drive is spooled and ready to jump in NAV. |

---

## 5. Rule Evaluation & `"ignore"` Flag (`config/leds.json`)

`evaluate_normalized_state(state, leds_cfg)` in `controller_sc_led.py`:
1. Sorts `leds_cfg["rules"]` in descending order by `priority` (integer).
2. Skips any rule where `bool(rule.get("ignore", False))` is `True`.
3. Checks whether all key-value pairs in `rule["when"]` match the normalized telemetry dictionary.
4. Returns the first matching rule, or falls back to `connected_default`.
5. `run_led_test_worker()` also filters out `"ignore": true` rules so **Test LEDs** previews only active configurations.

---

## 6. Virpil USB HID Protocol & Hotplug Architecture

### Packet Structure (`drivers/virpil.py`)
* **Target Interface:** Vendor ID `0x3344`, preferring vendor-defined HID usage page `0xff00` (deduplicated per `(product_id, serial_number)` so dual Constellation Alpha grips are both addressed once).
* **Report Format (38 bytes):**
  * Byte `0`: `0x02` (`report_id`)
  * Byte `1`: `0x65` (`command_id = 101`)
  * Byte `2`: `0x00` (`sub_command`)
  * Bytes `2..36`: Color byte `0x80 | ((b & 0x03) << 4) | ((g & 0x03) << 2) | (r & 0x03)`
  * Byte `37`: `0xF0` (`terminator = 240`)

### Cached Enumeration & Windows USB Watcher
* `VirpilDriver.refresh_devices()` enumerates HID interfaces once at startup and caches valid device paths in memory, eliminating per-tick `hid.enumerate()` bus polling.
* `WindowsUsbWatcher` subclasses the hidden `pystray` Win32 window (`GWLP_WNDPROC`) to listen for `WM_DEVICECHANGE` (`0x0219`) / `DBT_DEVNODES_CHANGED` (`0x0007`), triggering a debounced (`0.75s`) `refresh_joysticks()` scan whenever USB devices are plugged or unplugged.
* If a cached HID handle raises `OSError` on write, `VirpilDriver` automatically drops that stale path and updates the tray stick counter.
