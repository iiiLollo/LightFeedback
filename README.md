# LightFeedback — Star Citizen → Virpil LED Controller

**LightFeedback** is a lightweight, modular Windows system-tray utility that syncs your **Virpil Constellation Alpha** grip LEDs with live **Star Citizen 4.x** telemetry over gRPC.

No external vJoy, Joystick Gremlin, or VPC Configurator scripts are required at runtime—LightFeedback reads Star Citizen's local telemetry stream directly and sends native USB HID feature reports straight to your grips.

---

## Default LED States & Priority

Rules are evaluated from highest `priority` to lowest. Any rule with `"ignore": true` is skipped during live telemetry and **Test LEDs**, allowing optional alerts to ship pre-configured without activating by default.

| Priority | State / Rule | Default LED Behavior | Trigger Condition |
| :---: | :--- | :--- | :--- |
| **100** | **Landing Gear Moving** | **Blinking Red** (`0.35s` on / `0.35s` off) | `in_vehicle: true`, `gear_state: "moving"` |
| **90** | **Landing Gear Down** | **Steady Red** | `in_vehicle: true`, `gear_state: "down"` |
| **70** | **Quantum Spooled** | **Pulsing Cyan / Blue** (`0.4s` on / `0.4s` off) | `in_vehicle: true`, `master_mode: "NAV"`, `quantum_spool: "spooled"` |
| **50** | **NAV Mode** | **Steady Blue** | `in_vehicle: true`, `master_mode: "NAV"` |
| **30** | **SCM (Shields Offline)** *(ignored by default)* | **Pulsing Red** (`0.6s` on / `0.6s` off) | `in_vehicle: true`, `master_mode: "SCM"`, `shields_state: "offline"` (`"ignore": true`) |
| **30** | **SCM (Weapons Offline)** *(ignored by default)* | **Pulsing Red** (`0.6s` on / `0.6s` off) | `in_vehicle: true`, `master_mode: "SCM"`, `weapons_state: "offline"` (`"ignore": true`) |
| **10** | **Seated / SCM Mode** | **Steady Yellow** | `in_vehicle: true` (default flight mode) |
| **Fallback** | **Connected (Default / On Foot)** | **Steady Bright Green** | gRPC streaming active, `in_vehicle: false` |
| **Standby** | **Connected (Waiting for Telemetry)** | **Steady Dim Green** | Game running / gRPC channel ready, waiting for shard spawn |
| **Idle** | **Not Connected** | **Steady Dim White** | Star Citizen closed or gRPC unavailable |

---

## Quick Start (Windows)

1. Download **`LightFeedback-Windows.zip`** from the [Releases](../../releases) page and extract it anywhere (e.g., `C:\Tools\LightFeedback\`).
2. Keep the folder structure intact:
   ```text
   LightFeedback/
   ├── LightFeedback.exe
   ├── config/
   │   └── leds.json
   ├── drivers/
   │   ├── base.py
   │   ├── sc_4x.py
   │   └── virpil.py
   └── profiles/
       └── sc_4x.json
   ```
3. Double-click **`LightFeedback.exe`**.
   * *Windows SmartScreen Note:* Because the executable is self-built via GitHub Actions without a paid Authenticode certificate, Windows may show *"Windows protected your PC"*. Click **More info → Run anyway**.
4. Look for the **LightFeedback** status icon in your Windows system tray (bottom-right).
   * **Colored circle:** Active LED color synced to your grips.
   * **Dead-face icon `(x_x)`:** No Virpil joysticks detected (plugging in a stick auto-detects via Windows USB hotplug events, or click **Reload Joysticks**).

---

## Enabling Star Citizen Telemetry

LightFeedback connects to Star Citizen's local gRPC telemetry endpoint (`localhost:2942`). Ensure telemetry output is enabled in Star Citizen's game settings (or `USER.cfg` if required by your patch) so `GameTelemetryService` listens on port `2942`.

---

## Customizing Colors, Rules & `"ignore"` Flags (`config/leds.json`)

Every LED color uses Virpil's native 2-bit per channel scale (`0` = off, `1` = dim, `2` = medium, `3` = bright) formatted as `[R, G, B]`:
* `[0, 0, 0]` — Off
* `[1, 1, 1]` — Dim White
* `[0, 1, 0]` — Dim Green
* `[0, 3, 0]` — Bright Green
* `[3, 3, 0]` — Bright Yellow
* `[0, 0, 3]` — Bright Blue
* `[0, 3, 3]` — Bright Cyan
* `[3, 0, 0]` — Bright Red

### Enabling Optional Rules (`"ignore": false`)
`config/leds.json` includes pre-mapped rules for **SCM (Shields Offline)** and **SCM (Weapons Offline)** with `"ignore": true` so your grips stay **Steady Yellow** throughout SCM flight by default. To enable either alert:
1. Open `config/leds.json` in any text editor.
2. Change `"ignore": true` to `"ignore": false` on the rule you want to activate.
3. Right-click the tray icon → **Reload Config, LEDs & Drivers**.

---

## Tray Menu Actions

* **Status Header:** Displays the active rule name and connected stick count.
* **Test LEDs:** Cycles through all active (non-ignored) states on your grips so you can verify colors without launching Star Citizen.
* **Reload Joysticks:** Forces a fresh USB HID scan if a grip was disconnected or missed during wake/sleep.
* **Reload Config, LEDs & Drivers:** Hot-reloads `config/config.json`, `config/leds.json`, `profiles/*.json`, and `drivers/*.py` without restarting the app.
* **Exit:** Turns grip LEDs off (`[0, 0, 0]`) and closes the tray utility.

---

## Building from Source

```bash
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --noconsole --name "LightFeedback" --collect-all hid --collect-all grpc controller_sc_led.py
```

Copy `drivers/`, `profiles/`, and `config/` alongside `dist/LightFeedback.exe`.
