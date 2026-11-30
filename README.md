# LightFeedback (Star Citizen -> Virpil LED Controller)

**LightFeedback** is a lightweight Windows system-tray utility written in Python that synchronizes **Virpil Constellation Alpha** grip LEDs with live **Star Citizen** ship telemetry via StarFab / StarBreaker gRPC (`localhost:2942`).

## Key Features (v2.0)

* **Built-In Dark UI Color & Mode Editor (`Select Colors...`)**:
  * **64-Color Virpil Hardware Palette**: Click any mode's color swatch to pick from all 64 native Virpil `(R, G, B)` (`0`–`3` per channel) hardware combinations.
  * **5-Option Effect Selector**: Set each telemetry or connection mode to **`Fixed`**, **`Slow`** (`1.5s` blink), **`Med`** (`0.6s` blink), **`Fast`** (`0.3s` blink), or **`Off`** (shuts down joystick LEDs completely).
  * **Per-Rule `Ignore` Toggle**: Disable individual telemetry rules (such as `SCM (Shields Offline)` or `SCM (Weapons Offline)`) without deleting them from `config/leds.json`.
  * **Instant Save & Apply + `Test LEDs`**: Saving updates `config/leds.json` and immediately applies the matching state to your sticks; **Test LEDs** cycles through every active state on demand.
* **Live Joystick Detection & Dynamic Tray Icon**:
  * Automatically detects connected Virpil USB HID devices (`VID 0x3344` / `0x03EB`) on startup and USB hotplug (`WM_DEVICECHANGE`), with a manual **Reload Joysticks** tray action.
  * Displays connected joystick count in the tray tooltip and editor header, switching the tray icon to a **yellow warning triangle** whenever `0` joysticks are detected.
* **Decoupled Plugin & Profile Architecture**:
  * Game telemetry parsing (`drivers/sc_4x.py`, `profiles/sc_4x.json`), joystick HID drivers (`drivers/virpil.py`), and LED rules (`config/leds.json`) are cleanly separated and hot-reloadable via **Reload Config**.

## Default LED States & Rules (`config/leds.json`)

| Priority | State / Rule Name | Condition (`when`) | Default Color `(R,G,B)` | Effect | Ignored by Default |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Base | **Not Connected** | Star Citizen / gRPC server offline | Dim White `(1, 1, 1)` | `Fixed` | N/A |
| Base | **Connected (Waiting for Telemetry)** | gRPC connected, awaiting first frame | Dim Green `(0, 1, 0)` | `Fixed` | N/A |
| Base | **Connected (Default / On Foot)** | Telemetry active, not seated in ship | Bright Green `(0, 3, 0)` | `Fixed` | N/A |
| `100` | **Landing Gear Moving** | `in_vehicle: true`, `gear_state: "moving"` | Orange `(3, 1, 0)` | `Fast` (`0.3s`) | `false` |
| `90` | **Landing Gear Down** | `in_vehicle: true`, `gear_state: "down"` | Orange `(3, 1, 0)` | `Fixed` | `false` |
| `70` | **Quantum Spooled** | `in_vehicle: true`, `master_mode: "NAV"`, `quantum_spool: "spooled"` | Cyan `(0, 3, 3)` | `Fast` (`0.3s`) | `false` |
| `50` | **NAV Mode** | `in_vehicle: true`, `master_mode: "NAV"` | Blue `(0, 1, 3)` | `Fixed` | `false` |
| `30` | **SCM (Shields Offline)** | `in_vehicle: true`, `master_mode: "SCM"`, `shields_state: "offline"` | Red `(3, 0, 0)` | `Med` (`0.6s`) | `true` |
| `30` | **SCM (Weapons Offline)** | `in_vehicle: true`, `master_mode: "SCM"`, `weapons_state: "offline"` | Red `(3, 0, 0)` | `Med` (`0.6s`) | `true` |
| `10` | **Seated / SCM Mode** | `in_vehicle: true` | Red `(3, 0, 0)` | `Fixed` | `false` |

## Quick Start (Windows)

1. Download **`LightFeedback.exe`** from the GitHub Releases page (or GitHub Actions build artifact) and place it in its own folder (e.g., `C:\Tools\LightFeedback\`).
2. Launch **`LightFeedback.exe`**. On first run, it automatically generates `config/config.json` and `config/leds.json`.
3. Start Star Citizen with your telemetry bridge (StarFab / StarBreaker) running on `localhost:2942`.
4. Left-click or right-click the **LightFeedback** tray icon and select **`Select Colors...`** to customize colors, effects (`Fixed`, `Slow`, `Med`, `Fast`, `Off`), or enable optional rules.

## Tray Menu Actions

* **Select Colors...** *(Default click action)*: Opens the LED Color & Mode Editor popup (with **Test LEDs**, **Cancel**, and **Save**).
* **Reload Joysticks**: Re-scans USB HID devices and updates the tray icon and connected stick count.
* **Reload Config**: Reloads `config/config.json`, `profiles/<active_profile>.json`, and external `drivers/*.py` plugins without overwriting `config/leds.json`.
* **Exit**: Turns off joystick LEDs (`0, 0, 0`) and exits cleanly.

## Building from Source

    pip install -r requirements.txt
    pyinstaller --onefile --windowed --name LightFeedback --collect-submodules drivers controller_sc_led.py
