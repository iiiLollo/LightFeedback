# SC Virpil LED

Sync your **Virpil Constellation Alpha** grip LEDs with live **Star Citizen** telemetry via a lightweight Windows system tray utility.

Supports single-stick (HOTAS) and dual-stick (HOSAS) setups across **MongoosT-50CM2**, **WarBRD**, and **WarBRD-D** bases automatically.

---

## Default LED States

| Game / Ship State | LED Color | RGB Value (`0–3`) |
| :--- | :--- | :--- |
| **Star Citizen Not Running** | Pulsing Dim White (2s on / 2s off) | `[1, 1, 1]` / `[0, 0, 0]` |
| **On Foot / Unseated** | Green | `[0, 3, 0]` |
| **Ship — NAV Mode** | Blue | `[0, 0, 3]` |
| **Ship — SCM Mode** | Red | `[3, 0, 0]` |
| **Ship — Landing Gear Down** *(any mode)* | Amber / Yellow | `[3, 2, 0]` |

---

## Quick Start (Windows `.exe`)

1. Download the latest `SC-Virpil-LED.exe` from the **[Releases](../../releases)** page.
2. Enable Star Citizen's local telemetry server (see below).
3. Run `SC-Virpil-LED.exe` — a glowing status icon will appear in your Windows system tray.
4. Right-click the tray icon to **Test LEDs**, **Reload `config.json`**, or **Exit**.

> **Note:** Because this is an unsigned community utility, Windows SmartScreen may show an *Unknown Publisher* prompt on first launch. Click **More info → Run anyway**, or build from source below.

---

## Enabling Star Citizen Local Telemetry

Depending on your current Star Citizen patch (4.10.3+ / 5.0+), enable the local gRPC server on `localhost:2942` using one of these methods before launching the game:

* **Method A — Environment Variable (Recommended):**
  Open PowerShell or Command Prompt and run:
  ```powershell
  setx GRPC_CLIENT_SERVER_ENABLED true
  ```
  Restart the RSI Launcher and launch Star Citizen.

* **Method B — `user.cfg`:**
  Add the following line to your `StarCitizen\LIVE\user.cfg` file:
  ```text
  server.game.telemetry.enabled 1
  ```

---

## Customizing Colors (`config.json`)

On first launch, `SC-Virpil-LED.exe` generates a `config.json` file in the same folder. Each RGB channel uses Virpil's 2-bit brightness scale (`0` = Off, `1` = 30%, `2` = 60%, `3` = 100%).

After editing `config.json`, right-click the tray icon and select **Reload config.json**.

---

## Building from Source

```bash
git clone https://github.com/<your-username>/sc-virpil-led.git
cd sc-virpil-led
pip install -r requirements.txt pyinstaller
pyinstaller --onefile --noconsole --name "SC-Virpil-LED" --collect-all hid virpil_sc_led.py
```
The compiled binary will appear at `dist/SC-Virpil-LED.exe`.

---

## Disclaimer
This is an unofficial community tool and is not affiliated with Cloud Imperium Games or Virpil Controls.
