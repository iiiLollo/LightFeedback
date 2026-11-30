# LightFeedback — Architecture & Technical Specifications (v2.0)

## 1. System Overview

**LightFeedback** bridges live Star Citizen protobuf telemetry over gRPC to Virpil USB HID Feature Reports via a multi-threaded Windows system-tray application (`controller_sc_led.py`).

    Star Citizen / gRPC Server (localhost:2942)
                        | Raw Protobuf Stream
                        v
    GameDriver (drivers/sc_4x.py + profiles/sc_4x.json)
      - Zero-.proto wire-format varint/embedded-message decoder
      - Maps protobuf paths via profiles/sc_4x.json -> normalized dict
                        | Normalized Telemetry Dict
                        v
    LightFeedbackController (controller_sc_led.py)
      - Priority rule evaluator (skips rules with "ignore": true)
      - 3-tier connection state machine (not_connected / idle / live)
      - Interruptible LED render thread (Fixed / Slow / Med / Fast / Off)
      - Tkinter 64-swatch ColorEditorWindow + WindowsUsbWatcher
                        | RGB (0..3)
                        v
    JoystickDriver (drivers/virpil.py)
      - Cached HID device handles + Windows WM_DEVICECHANGE hotplug
      - 38-byte Virpil HID Feature Report (Report ID 0x02, Command 0x65)

## 2. Directory & Plugin Layout

* **`controller_sc_led.py`**: Entry point, tray icon lifecycle (`pystray`), `ColorEditorWindow` (`tkinter`), rule evaluator, render loop, and `WindowsUsbWatcher`.
* **`drivers/base.py`**: Abstract base classes `JoystickDriver` (`refresh_devices`, `scan_and_apply`, `shutdown`) and `GameDriver` (`stream`).
* **`drivers/virpil.py`**: Virpil USB HID implementation (`VID 0x3344` / `0x03EB`) with device handle caching and non-blocking `scan_and_apply(r, g, b) -> int`.
* **`drivers/sc_4x.py`**: Star Citizen 4.x gRPC streaming client and recursive protobuf wire decoder.
* **`profiles/sc_4x.json`**: Declarative field-path mapping from decoded protobuf fields to normalized telemetry keys.
* **`config/config.json`**: Runtime settings (`active_game`, `active_profile`, `grpc_target`, `debug`, `timings`).
* **`config/leds.json`**: User-editable LED states and priority rules managed by `ColorEditorWindow`.

## 3. Verified Star Citizen 4.x Telemetry Schema (`profiles/sc_4x.json`)

The wire decoder parses incoming protobuf payloads into nested dictionaries (`f1`, `f2`, ...) and normalizes them using `profiles/sc_4x.json`:

| Normalized Key | Protobuf Field Path | Raw Value Mapping | Description |
| :--- | :--- | :--- | :--- |
| `in_vehicle` | `f6.f2.f1` | `"3"` -> `true` (else `false`) | Player seated in a ship/vehicle seat |
| `gear_state` | `f3.f2.f8.f1.f2` | `"1"` -> `"up"`, `"2"` -> `"moving"`, `"3"` -> `"down"` | Landing gear deployment state |
| `master_mode` | `f3.f2.f7.f6` | `"2"` -> `"SCM"`, `"1"` -> `"NAV"` | Active flight Master Mode |
| `quantum_spool` | `f3.f2.f7.f7` | `"4"` -> `"spooled"`, `"1"` -> `"idle"` | Quantum Drive spool/ready status |
| `shields_state` | `f3.f2.f7.f4` | `"1"` -> `"active"`, `"2"` -> `"offline"` | Ship shield generator power state |
| `weapons_state` | `f3.f2.f7.f2` | `"4"` -> `"active"`, `"2"` -> `"offline"` | Ship weapon power state |

## 4. State Evaluation & LED Rendering Pipeline

1. **Connection Lifecycle**:
   * **`not_connected`**: Active whenever the gRPC server is unreachable or drops (`on_game_waiting`).
   * **`connected_idle`**: Active once gRPC connects (`on_game_connected`) before the first telemetry packet arrives (e.g., main menu / loading screen).
   * **Live Telemetry (`on_telemetry_frame`)**: Evaluates `leds.json["rules"]` sorted by descending `priority`. Any rule with `"ignore": true` is skipped. If no rule matches, `connected_default` is selected.
2. **Effect Modes (`led_render_loop`)**:
   * **`Fixed`** (`"mode": "fixed"`): Applies `color` once and sleeps interruptibly via `rule_changed_event.wait(0.25)`.
   * **`Slow` / `Med` / `Fast`** (`"mode": "blink"`): Alternates `color` and `off_color` using `1.5s`, `0.6s`, or `0.3s` intervals (`on_sec` / `off_sec`), waking immediately on any state or config change.
   * **`Off`** (`"mode": "off"`): Sends `(0, 0, 0)` to all connected sticks to turn off LEDs completely.
3. **Immediate Re-evaluation on Save**:
   * `LightFeedbackController` caches `is_connected`, `has_received_frame`, and `last_normalized_state`. Saving inside `ColorEditorWindow` invokes `_reevaluate_current_state()`, updating stick LEDs immediately without waiting for a new gRPC frame.

## 5. Virpil HID Protocol & Hotplug Detection

* **USB Identifiers**: Vendor IDs `0x3344` (Virpil) and `0x03EB` (legacy Atmel/Virpil).
* **Feature Report Format (38 bytes)**:
  * Byte `0`: `0x02` (Report ID)
  * Byte `1`: `0x65` (LED command)
  * Byte `2`: `0x00` (All onboard grip LEDs)
  * Bytes `4..35`: 16 LED slots x 2 bytes (`0x80 | (b << 4) | (g << 2) | r`), where each color channel `r, g, b` is `0`–`3`.
* **Hotplug & Visual Warning Indicator**:
  * `WindowsUsbWatcher` hooks `WM_DEVICECHANGE` (`DBT_DEVNODES_CHANGED = 0x0007`) on `pystray`'s hidden Win32 window (`_hwnd`) with a `0.75s` debounce timer to call `reload_joysticks()`.
  * Whenever `connected_joystick_count == 0`, `create_tray_image(has_joysticks=False)` renders a high-contrast yellow warning triangle in the system tray and updates the tooltip to `Joysticks: 0 Connected`.
