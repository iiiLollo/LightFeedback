# LightFeedback (Star Citizen → Virpil LED Controller)

Lightweight Windows system-tray utility that syncs **Virpil Controls** Constellation Alpha grip LEDs with live **Star Citizen** telemetry over gRPC.

> **Technical Deep-Dive:** See [ARCHITECTURE_AND_SPECS.md](ARCHITECTURE_AND_SPECS.md) for the v2.0 modular plugin design, verified Virpil `0x65` USB HID byte protocol, and Star Citizen protobuf field mappings.

---

## Features (v2.0 Modular Architecture)

* **Zero-Rebuild Plugin & Profile Design:**
  * **`config/leds.json`:** Game- and version-agnostic LED rules (`fixed` or `blink`), RGB colors, and priority overrides.
  * **`drivers/virpil.py`:** Hardware proxy supporting Virpil bases (tested on `VPC-JOY-20261027` with WarBRD & MongoosT-50CM2).
  * **`drivers/sc_4x.py` & `profiles/sc_4x.json`:** Decoupled Star Citizen telemetry parser and field map—ready for future `5.x` updates without recompiling the `.exe`.
* **Default Visual Feedback States:**
  * **Star Citizen Closed:** Blinking Dim White (`2s` on / `2s` off)
  * **On Foot / Unseated:** Solid Green
  * **Seated in Ship (SCM Mode):** Solid Red
  * **NAV Mode:** Solid Blue
  * **Landing Gear Moving:** Fast-Blinking Amber (`0.35s` on / `0.35s` off)
  * **Landing Gear Down:** Solid Amber
* **Silent by Default:** Produces zero log or dump files unless `"debug": true` is enabled in `config/config.json`.

---

## Quick Setup (Windows)

1. **Enable Star Citizen Local Telemetry:**
   * Open PowerShell or Command Prompt and run:
     ```powershell
     setx GRPC_CLIENT_SERVER_ENABLED true
     ```
   * Fully quit the **RSI Launcher** (including from the Windows system tray) and relaunch both the launcher and Star Citizen.
2. **Extract `LightFeedback-Windows.zip`:**
   * Extract `SC-Virpil-LED.exe`, `config/`, `drivers/`, and `profiles/` into a folder (e.g., `C:\utils\LightFeedback\`).
3. **Run `SC-Virpil-LED.exe`:**
   * Right-click the system tray icon to run **Test LEDs**, **Reload Joysticks**, or **Reload Config, LEDs & Drivers**.
   * Customize colors, blink speeds, or rule priorities anytime in `config/leds.json`.
