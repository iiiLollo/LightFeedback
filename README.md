# LightFeedback (Star Citizen -> Virpil LED Controller)

**LightFeedback** is a lightweight Windows system-tray utility that syncs **Virpil Constellation Alpha** grip LEDs with live **Star Citizen 5.0+** gRPC telemetry (`localhost:2942`).

---

## What's New in v3.0.0
* **Star Citizen 5.0+ Telemetry (`sc_5x`)**: Full support for `sc.game.telemetry.v1.GameTelemetryService/TelemetryStream` with `Bearer <passphrase>` gRPC authentication.
* **Live Passphrase Validator & Inline Save**: Paste your Star Citizen Comms passphrase directly in **Select Colors...**, click **Save**, and get instant **Green / Red** connection verification.
* **Interactive Hover LED Preview**: Toggle **Test LEDs** -> **Testing** and hover over any state row to preview its live color and blink speed on your Virpil sticks.
* **Client, Menu & Quantum States**: Dedicated rules for **Main Menu**, **Loading Screen**, **Pause Menu**, **Quantum Spooled**, **Quantum Traveling**, and **On Exit (Restore Stick Color)**.

---

## Installation (Windows)

### Option A: Pre-Built Release (Recommended)
1. Download the latest `LightFeedback-Windows.zip` from the **GitHub Releases** (or **Actions -> Build LightFeedback Windows Executable** artifact).
2. Extract the archive to a permanent folder of your choice (for example, `C:\Tools\LightFeedback\`).
   > **Important:** Keep `LightFeedback.exe` in a writable folder (not `C:\Program Files\`) so it can create and save `config/config.json`, `config/leds.json`, and `lightfeedback.log` next to the executable.
3. Plug in your **Virpil Constellation Alpha** grip(s) (Left and/or Right).
4. Double-click **`LightFeedback.exe`**. Look for the green LED icon in your **Windows System Tray** (bottom-right near the clock; click `^` if hidden).

### Option B: Run from Source (Python 3.11+)
```bash
git clone <your-repo-url>
cd sc-virpil-led
pip install -r requirements.txt
python controller_sc_led.py
```

---

## Star Citizen 5.0 Setup (Required)
Star Citizen 5.0 streams telemetry over local gRPC (`localhost:2942`) and requires a **Bearer passphrase** generated inside the game:

1. Launch **Star Citizen 5.0** and open **Options -> Comms** (or **Settings -> Comms / Telemetry**).
2. Enable **Game Telemetry / Telemetry Stream** (if toggled off by default).
3. Locate the **Telemetry Passphrase** displayed in the Comms settings and copy it (or click **Generate / Refresh Passphrase** if none is shown yet).
   > **Note:** Every time you generate a new passphrase in Star Citizen, open telemetry streams disconnect with `UNAUTHENTICATED` until you paste the new passphrase into LightFeedback.
4. Right-click the **LightFeedback** icon in your Windows System Tray -> click **Select Colors...**.
5. Paste the passphrase into the **SC Comms Passphrase** box at the top of the window and click **Save & Apply**.

---

## How to Verify It Works
1. **Before Star Citizen connects:** Your Virpil grip LEDs blink **Red** (`Not Connected`).
2. **In Star Citizen Main Menu / Loading Screen:** As soon as the passphrase is accepted, the LEDs switch to steady **Dim Green** (`Main Menu / Loading`).
3. **In Universe (On Foot):** Once you spawn into the persistent universe, the LEDs turn **Bright Green** (`In Universe`).
4. **Seated in Pilot Seat:**
   * **SCM Mode**: **Cyan**
   * **NAV Mode**: **Blue**
   * **Quantum Spooled (Aligning)**: **Fast Blinking Cyan**
   * **Quantum Traveling**: **Steady Cyan**
   * **Landing Gear Moving / Down**: **Blinking / Solid Amber**
   * **Shields / Weapons Powered Off**: **Magenta / Purple**
5. **Hardware Check Without Launching the Game:** Right-click the tray icon -> **Test LEDs** to cycle through all configured states on your sticks.

---

## Customizing Colors & Exit Behavior
Right-click the tray icon -> **Select Colors...**:
* **64-Color Virpil Palette**: Click any swatch to assign one of Virpil's hardware RGB levels (`0–3`).
* **Mode & Speed**: Choose `Fixed`, `Slow`, `Normal`, `Fast`, `Custom` blink timing, or `Off`.
* **Ignore Checkbox**: Check **Ignore** on any rule you don't want overriding lower-priority states (for example, `Pause Menu Open` is ignored by default).
* **On Exit (Restore Stick Color)**: Set the exact color LightFeedback sends to your Virpil grips when you click **Quit** (for example, matching your default VPC Configurator profile color).

---

## Troubleshooting
* **Header shows `0 Joystick(s) Found`:** Ensure your Virpil stick is plugged in (`VID 0x3344`) and close VPC Configurator if it is actively holding an exclusive HID write session, then click **Reload Config** in the tray menu.
* **Header shows `SC Auth: UNAUTHENTICATED` or `UNAVAILABLE`:**
  * `UNAVAILABLE`: Star Citizen hasn't enabled telemetry or hasn't generated a passphrase yet in **Settings -> Comms**.
  * `UNAUTHENTICATED`: The passphrase in **Select Colors... -> SC Comms Passphrase** does not match the current passphrase shown in Star Citizen.
* **Logs:** Enable `"debug": true` in `config/config.json` and check `lightfeedback.log` in the app folder for detailed connection and frame diagnostics.
