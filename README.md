# LightFeedback (Star Citizen → Virpil LED Controller)

Sync your **Virpil Constellation Alpha** grip LEDs with live **Star Citizen** telemetry via a lightweight Windows system-tray utility.

Supports single-stick (HOTAS) and dual-stick (HOSAS) setups across **MongoosT-50CM2**, **WarBRD**, and **WarBRD-D** bases automatically—including USB plug-and-play detection while running.

---

## Default LED States

| Game / Ship State | LED Behavior | RGB Value (`0–3`) |
| :--- | :--- | :--- |
| **Star Citizen Closed** | Pulsing Dim White (`2s` on / `2s` off) | `[1, 1, 1]` / `[0, 0, 0]` |
| **On Foot / Unseated** | Solid Green | `[0, 3, 0]` |
| **Ship — NAV Mode** | Solid Blue | `[0, 0, 3]` |
| **Ship — Quantum Spooled** | Pulsing Cyan / Blue (`0.4s` on / `0.4s` off) | `[0, 3, 3]` / `[0, 0, 3]` |
| **Ship — SCM Mode** | Solid Red | `[3, 0, 0]` |
| **Ship — SCM (Weapons / Shields Offline)** | Pulsing Bright / Dim Red (`0.6s` on / `0.6s` off) | `[3, 0, 0]` / `[1, 0, 0]` |
| **Ship — Landing Gear Moving** | Fast-Blinking Amber (`0.35s` on / `0.35s` off) | `[3, 2, 0]` / `[0, 0, 0]` |
| **Ship — Landing Gear Down** *(any mode)* | Solid Amber | `[3, 2, 0]` |

---

## Quick Start (Windows)

1. **Download & Extract:** Download the latest `LightFeedback-Windows.zip` from the **[Releases](../../releases)** page and extract `SC-Virpil-LED.exe`, `config/`, `drivers/`, and `profiles/` into a folder (e.g., `C:\utils\LightFeedback\`).
2. **Enable Star Citizen Telemetry:** Turn on Star Citizen's local gRPC server (instructions below).
3. **Run `SC-Virpil-LED.exe`:** A glowing status icon will appear in your Windows system tray.
4. **Tray Controls:** Right-click the tray icon anytime to **Test LEDs**, **Reload Joysticks**, **Reload Config, LEDs & Drivers**, or **Exit**.

> **Note:** Because this is an unsigned community utility, Windows SmartScreen may show an *Unknown Publisher* prompt on first launch. Click **More info → Run anyway**, or build from source below.

---

## Enabling Star Citizen Local Telemetry

Enable the local gRPC telemetry stream (`localhost:2942`) using one of these methods before launching the game:

* **Method A — Environment Variable (Recommended):**
  Open PowerShell or Command Prompt and run:
  ```powershell
  setx GRPC_CLIENT_SERVER_ENABLED true
  ```
  Fully quit the **RSI Launcher** (including from the Windows system tray) and relaunch both the launcher and Star Citizen.

* **Method B — `user.cfg`:**
  Add the following line to your `StarCitizen\LIVE\user.cfg` file:
  ```text
  server.game.telemetry.enabled 1
  ```

---

## Customizing Colors & Rules (`config/leds.json`)

You can customize LED colors, blink intervals, and rule priorities in `config/leds.json` without rebuilding the `.exe`. Each RGB channel uses Virpil's 2-bit brightness scale (`0` = Off, `1` = 30%, `2` = 60%, `3` = 100%).

After editing `config/leds.json`, right-click the tray icon and select **Reload Config, LEDs & Drivers**.

* **Silent by Default:** Produces zero log or dump files unless `"debug": true` is enabled in `config/config.json`.

---

## Architecture & Technical Specs (v2.0)

`LightFeedback v2.0` uses a decoupled plugin and profile design so future Star Citizen patches (`4.x` → `5.x`) or new hardware drivers never require recompiling the executable:

* **`config/leds.json`:** Game- and version-agnostic LED rules (`fixed` or `blink`), RGB colors, and priority overrides.
* **`drivers/virpil.py`:** Self-contained USB HID proxy supporting Virpil bases (tested on `VPC-JOY-20261027` with WarBRD & MongoosT-50CM2) with cached device paths and automatic USB hotplug detection.
* **`drivers/sc_4x.py` & `profiles/sc_4x.json`:** Decoupled Star Citizen telemetry parser and protobuf field map.

> **Technical Deep-Dive:** See [ARCHITECTURE_AND_SPECS.md](ARCHITECTURE_AND_SPECS.md) for the v2.0 modular plugin design, verified Virpil `0x65` USB HID byte protocol, and Star Citizen protobuf field mappings.

---

## Building from Source

```bash
git clone https://github.com/iiiLollo/LightFeedback.git
cd LightFeedback
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --noconsole --name "SC-Virpil-LED" --collect-all hid --collect-all grpc controller_sc_led.py
```
The compiled binary will appear at `dist/SC-Virpil-LED.exe`.

---

## Disclaimer
This is an unofficial community tool and is not affiliated with Cloud Imperium Games or Virpil Controls.
