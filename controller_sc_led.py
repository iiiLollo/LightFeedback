import ctypes
from ctypes import wintypes
import datetime
import importlib.util
import inspect
import json
import logging
import os
import sys
import threading
import time
import pystray
from PIL import Image, ImageDraw
from drivers.base import GameDriver, JoystickDriver


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


APP_DIR = get_app_dir()
CONFIG_DIR = os.path.join(APP_DIR, "config")
DRIVERS_DIR = os.path.join(APP_DIR, "drivers")
PROFILES_DIR = os.path.join(APP_DIR, "profiles")

CONFIG_PATH = os.path.join(CONFIG_DIR, "config.json")
LEDS_PATH = os.path.join(CONFIG_DIR, "leds.json")
LOG_PATH = os.path.join(APP_DIR, "lightfeedback.log")
DUMP_PATH = os.path.join(APP_DIR, "telemetry_dump.jsonl")

DEFAULT_CONFIG = {
    "active_game": "sc_4x",
    "active_profile": "sc_4x",
    "grpc_target": "localhost:2942",
    "debug": False,
    "timings": {
        "test_step_sec": 1.5,
    },
}

DEFAULT_LEDS = {
    "not_connected": {
        "name": "Not Connected",
        "mode": "fixed",
        "color": [1, 1, 1],
    },
    "connected_idle": {
        "name": "Connected (Waiting for Telemetry)",
        "mode": "fixed",
        "color": [0, 1, 0],
    },
    "connected_default": {
        "name": "Connected (Default / On Foot)",
        "mode": "fixed",
        "color": [0, 3, 0],
    },
    "rules": [
        {
            "name": "Landing Gear Moving",
            "priority": 100,
            "when": {"in_vehicle": True, "gear_state": "moving"},
            "mode": "blink",
            "color": [3, 1, 0],
            "off_color": [0, 0, 0],
            "on_sec": 0.35,
            "off_sec": 0.35,
        },
        {
            "name": "Landing Gear Down",
            "priority": 90,
            "when": {"in_vehicle": True, "gear_state": "down"},
            "mode": "fixed",
            "color": [3, 1, 0],
        },
        {
            "name": "Quantum Spooled",
            "priority": 70,
            "when": {"in_vehicle": True, "master_mode": "NAV", "quantum_spool": "spooled"},
            "mode": "blink",
            "color": [0, 3, 3],
            "off_color": [0, 0, 3],
            "on_sec": 0.4,
            "off_sec": 0.4,
        },
        {
            "name": "NAV Mode",
            "priority": 50,
            "when": {"in_vehicle": True, "master_mode": "NAV"},
            "mode": "fixed",
            "color": [0, 0, 3],
        },
        {
            "name": "SCM (Shields Offline)",
            "priority": 35,
            "ignore": True,
            "when": {"in_vehicle": True, "master_mode": "SCM", "shields_state": "offline"},
            "mode": "blink",
            "color": [3, 0, 0],
            "off_color": [1, 0, 0],
            "on_sec": 0.6,
            "off_sec": 0.6,
        },
        {
            "name": "SCM (Weapons Offline)",
            "priority": 30,
            "ignore": True,
            "when": {"in_vehicle": True, "master_mode": "SCM", "weapons_state": "offline"},
            "mode": "blink",
            "color": [3, 1, 0],
            "off_color": [1, 0, 0],
            "on_sec": 0.6,
            "off_sec": 0.6,
        },
        {
            "name": "Seated / SCM Mode",
            "priority": 10,
            "when": {"in_vehicle": True},
            "mode": "fixed",
            "color": [3, 3, 0],
        },
    ],
}

logger = logging.getLogger("LightFeedback")
logger.setLevel(logging.ERROR)
file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8", delay=True)
file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(file_handler)


def configure_logging(debug_enabled: bool):
    logger.setLevel(logging.INFO if debug_enabled else logging.ERROR)


def _deep_merge(base: dict, override: dict) -> dict:
    result = base.copy()
    for k, v in override.items():
        if isinstance(v, dict) and isinstance(result.get(k), dict):
            result[k] = _deep_merge(result[k], v)
        else:
            result[k] = v
    return result


def load_json_with_default(path: str, default_data: dict, label: str) -> dict:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if not os.path.exists(path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(default_data, f, indent=2)
        logger.info(f"Created default {label} at {path}")
        return default_data.copy()

    try:
        with open(path, "r", encoding="utf-8") as f:
            user_data = json.load(f)
        logger.info(f"Loaded {label} successfully")
        return user_data
    except Exception as exc:
        logger.error(f"Error reading {label} ({exc}); using built-in defaults")
        return default_data.copy()


def load_config() -> dict:
    raw = load_json_with_default(CONFIG_PATH, DEFAULT_CONFIG, "config/config.json")
    merged = _deep_merge(DEFAULT_CONFIG, raw)
    configure_logging(bool(merged.get("debug", False)))
    return merged


def load_leds() -> dict:
    raw = load_json_with_default(LEDS_PATH, DEFAULT_LEDS, "config/leds.json")
    return {
        "not_connected": {**DEFAULT_LEDS["not_connected"], **raw.get("not_connected", {})},
        "connected_idle": {**DEFAULT_LEDS["connected_idle"], **raw.get("connected_idle", {})},
        "connected_default": {**DEFAULT_LEDS["connected_default"], **raw.get("connected_default", {})},
        "rules": raw.get("rules", DEFAULT_LEDS["rules"]),
    }


def load_profile(profile_name: str) -> dict:
    os.makedirs(PROFILES_DIR, exist_ok=True)
    profile_file = os.path.join(PROFILES_DIR, f"{profile_name}.json")
    if not os.path.exists(profile_file):
        logger.error(f"Profile {profile_file} not found; driver will use its built-in fallback")
        return {}

    try:
        with open(profile_file, "r", encoding="utf-8") as f:
            data = json.load(f)
        logger.info(f"Loaded telemetry profile '{profile_name}'")
        return data
    except Exception as exc:
        logger.error(f"Failed parsing profile {profile_file}: {exc}")
        return {}


def load_external_drivers(config: dict, profile: dict) -> tuple[list[JoystickDriver], GameDriver]:
    if APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)

    joystick_drivers: list[JoystickDriver] = []
    game_drivers: dict[str, GameDriver] = {}

    if os.path.isdir(DRIVERS_DIR):
        for fname in sorted(os.listdir(DRIVERS_DIR)):
            if not fname.endswith(".py") or fname in ("__init__.py", "base.py"):
                continue
            mod_path = os.path.join(DRIVERS_DIR, fname)
            mod_name = f"external_driver_{fname[:-3]}"
            try:
                spec = importlib.util.spec_from_file_location(mod_name, mod_path)
                if spec and spec.loader:
                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)
                    for _, obj in inspect.getmembers(module, inspect.isclass):
                        if issubclass(obj, JoystickDriver) and obj is not JoystickDriver:
                            joystick_drivers.append(obj(config))
                            logger.info(f"Loaded JoystickDriver: {obj.name} ({fname})")
                        elif issubclass(obj, GameDriver) and obj is not GameDriver:
                            game_drivers[obj.name] = obj(config, profile)
                            logger.info(f"Loaded GameDriver: {obj.name} ({fname})")
            except Exception as exc:
                logger.error(f"Failed loading driver {fname}: {exc}")

    if not joystick_drivers:
        from drivers.virpil import VirpilDriver
        joystick_drivers.append(VirpilDriver(config))

    wanted_game = config.get("active_game", "sc_4x")
    selected_game = game_drivers.get(wanted_game) or next(iter(game_drivers.values()), None)
    if selected_game is None:
        from drivers.sc_4x import StarCitizen4xDriver
        selected_game = StarCitizen4xDriver(config, profile)

    return joystick_drivers, selected_game


def evaluate_normalized_state(state: dict, leds_cfg: dict) -> dict:
    rules = sorted(
        leds_cfg.get("rules", []),
        key=lambda r: int(r.get("priority", 0)),
        reverse=True,
    )
    for rule in rules:
        if rule.get("ignore", False):
            continue
        when = rule.get("when", {})
        if all(state.get(k) == v for k, v in when.items()):
            return rule
    return leds_cfg.get("connected_default", DEFAULT_LEDS["connected_default"])


class WindowsUsbWatcher:
    WM_DEVICECHANGE = 0x0219
    DBT_DEVNODES_CHANGED = 0x0007
    GWLP_WNDPROC = -4

    def __init__(self, on_usb_change, debounce_sec: float = 0.75):
        self.on_usb_change = on_usb_change
        self.debounce_sec = debounce_sec
        self._timer = None
        self._lock = threading.Lock()
        self._old_wndproc = None
        self._new_wndproc = None

    def _trigger_debounced(self):
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self.debounce_sec, self.on_usb_change)
            self._timer.daemon = True
            self._timer.start()

    def attach_to_pystray(self, icon: pystray.Icon):
        if sys.platform != "win32":
            return
        hwnd = getattr(icon, "_hwnd", None)
        if not hwnd:
            logger.info("pystray HWND unavailable; USB auto-detection disabled")
            return

        user32 = ctypes.windll.user32
        WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )

        user32.CallWindowProcW.argtypes = [
            ctypes.c_void_p, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        ]
        user32.CallWindowProcW.restype = ctypes.c_ssize_t

        set_window_long = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        set_window_long.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
        set_window_long.restype = ctypes.c_void_p

        def _wndproc(h, msg, wparam, lparam):
            if msg == self.WM_DEVICECHANGE and wparam == self.DBT_DEVNODES_CHANGED:
                self._trigger_debounced()
            return user32.CallWindowProcW(self._old_wndproc, h, msg, wparam, lparam)

        self._new_wndproc = WNDPROC(_wndproc)
        self._old_wndproc = set_window_long(
            hwnd, self.GWLP_WNDPROC, ctypes.cast(self._new_wndproc, ctypes.c_void_p)
        )
        logger.info("Attached Windows USB hotplug listener (WM_DEVICECHANGE)")


class LightFeedbackController:
    def __init__(self):
        self.config = load_config()
        self.leds = load_leds()
        self.profile = load_profile(self.config.get("active_profile", "sc_4x"))
        self.joystick_drivers, self.game_driver = load_external_drivers(self.config, self.profile)

        self.stop_event = threading.Event()
        self.testing_event = threading.Event()
        self.rule_changed_event = threading.Event()
        self.state_lock = threading.Lock()
        self.hid_lock = threading.Lock()

        self.active_rule = self.leds.get("not_connected", DEFAULT_LEDS["not_connected"])
        self.stick_count = 0
        self.last_rgb = (0, 0, 0)
        self.last_rule_name = None
        self.has_received_frame = False
        self.icon = None
        self.usb_watcher = WindowsUsbWatcher(self._on_usb_hotplug)

        logger.info("=== LightFeedback Controller starting ===")
        self.refresh_joysticks(apply_current=False)

    @property
    def debug_enabled(self) -> bool:
        return bool(self.config.get("debug", False))

    def _make_tray_image(self, r: int, g: int, b: int, no_sticks: bool = False) -> Image.Image:
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)

        if no_sticks:
            draw.ellipse((4, 4, 60, 60), fill=(35, 35, 38, 255), outline=(220, 70, 70, 255), width=4)
            eye_color = (235, 235, 235, 255)
            draw.line((17, 20, 26, 29), fill=eye_color, width=4)
            draw.line((26, 20, 17, 29), fill=eye_color, width=4)
            draw.line((38, 20, 47, 29), fill=eye_color, width=4)
            draw.line((47, 20, 38, 29), fill=eye_color, width=4)
            draw.arc((22, 34, 42, 50), start=75, end=285, fill=eye_color, width=3)
            draw.arc((22, 34, 42, 50), start=255, end=105, fill=eye_color, width=3)
            return img

        rgb = (min(255, r * 85), min(255, g * 85), min(255, b * 85))
        if rgb == (0, 0, 0):
            rgb = (45, 45, 45)
        draw.ellipse((6, 6, 58, 58), fill=rgb, outline=(220, 220, 220, 255), width=4)
        return img

    def refresh_joysticks(self, apply_current: bool = True):
        with self.hid_lock:
            total = 0
            for drv in self.joystick_drivers:
                try:
                    total += drv.refresh_devices()
                except Exception as exc:
                    logger.error(f"JoystickDriver '{drv.name}' refresh error: {exc}")

            if total != self.stick_count:
                logger.info(f"Connected joystick count changed: {self.stick_count} -> {total}")
            self.stick_count = total

        if apply_current:
            rule = self.get_active_rule()
            self.apply_rgb(rule.get("color", self.last_rgb), rule.get("name", "Refreshed"))
        if self.icon:
            self.icon.update_menu()

    def _on_usb_hotplug(self):
        if self.stop_event.is_set():
            return
        logger.info("USB device change detected -> scanning for joysticks")
        self.refresh_joysticks(apply_current=True)

    def apply_rgb(self, rgb_seq, status_label: str):
        r, g, b = (int(rgb_seq[0]), int(rgb_seq[1]), int(rgb_seq[2]))
        self.last_rgb = (r, g, b)

        with self.hid_lock:
            total_sticks = 0
            for drv in self.joystick_drivers:
                try:
                    total_sticks += drv.scan_and_apply(r, g, b)
                except Exception as exc:
                    logger.error(f"JoystickDriver '{drv.name}' error: {exc}")

            if total_sticks != self.stick_count:
                logger.info(f"Connected joystick count changed: {self.stick_count} -> {total_sticks}")
            self.stick_count = total_sticks

        if self.icon:
            no_sticks = self.stick_count == 0
            self.icon.icon = self._make_tray_image(r, g, b, no_sticks=no_sticks)
            stick_text = "No Joysticks Found" if no_sticks else f"{self.stick_count} stick(s)"
            self.icon.title = f"LightFeedback | {status_label} ({stick_text})"

    def set_active_rule(self, rule: dict):
        with self.state_lock:
            self.active_rule = rule
        self.rule_changed_event.set()

    def get_active_rule(self) -> dict:
        with self.state_lock:
            return self.active_rule.copy()

    def _interruptible_sleep(self, duration_sec: float) -> bool:
        deadline = time.monotonic() + max(0.05, duration_sec)
        while not self.stop_event.is_set():
            if self.rule_changed_event.is_set():
                return False
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return True
            self.stop_event.wait(min(0.05, remaining))
        return False

    def led_render_loop(self):
        blink_on = True
        last_signature = None

        while not self.stop_event.is_set():
            if self.testing_event.is_set():
                time.sleep(0.1)
                continue

            if self.rule_changed_event.is_set():
                self.rule_changed_event.clear()
                blink_on = True
                last_signature = None

            rule = self.get_active_rule()
            mode = str(rule.get("mode", "fixed")).lower()
            name = rule.get("name", "Active")
            color = rule.get("color", [0, 0, 0])

            if mode == "blink":
                off_color = rule.get("off_color", [0, 0, 0])
                current_rgb = color if blink_on else off_color
                wait_sec = float(rule.get("on_sec" if blink_on else "off_sec", 1.0))
                self.apply_rgb(current_rgb, name)
                blink_on = not blink_on
                last_signature = None
                self._interruptible_sleep(wait_sec)
            else:
                blink_on = True
                sig = (name, tuple(color))
                if sig != last_signature:
                    self.apply_rgb(color, name)
                    last_signature = sig
                self._interruptible_sleep(0.25)

    def on_telemetry_frame(self, normalized: dict, raw_hex: str, raw_decoded: dict):
        self.has_received_frame = True
        matched = evaluate_normalized_state(normalized, self.leds)
        rule_name = matched.get("name", "Unknown")

        if self.debug_enabled:
            record = {
                "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                "matched_rule": rule_name,
                "normalized": normalized,
                "raw_hex": raw_hex,
                "decoded": raw_decoded,
            }
            try:
                with open(DUMP_PATH, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, default=str) + "\n")
            except Exception as exc:
                logger.error(f"Dump write error: {exc}")

        if rule_name != self.last_rule_name:
            logger.info(f"State -> {rule_name} | {normalized} (sticks={self.stick_count})")
            self.set_active_rule(matched)
            self.last_rule_name = rule_name

    def on_game_connected(self, rpc_path: str):
        logger.info(f"Connected to {self.game_driver.name}: {rpc_path}")
        if not self.has_received_frame:
            idle_rule = self.leds.get("connected_idle", DEFAULT_LEDS["connected_idle"])
            if self.last_rule_name != idle_rule.get("name"):
                self.set_active_rule(idle_rule)
                self.last_rule_name = idle_rule.get("name")

    def on_game_waiting(self, reason: str):
        if reason != "DISCONNECTED":
            logger.info(f"Waiting for {self.game_driver.name} ({reason})")
        self.has_received_frame = False
        disc_rule = self.leds.get("not_connected", DEFAULT_LEDS["not_connected"])
        if self.last_rule_name != disc_rule.get("name"):
            self.set_active_rule(disc_rule)
            self.last_rule_name = disc_rule.get("name")

    def run_led_test_worker(self):
        if self.testing_event.is_set():
            return
        self.testing_event.set()
        logger.info("Starting LED test sequence")
        step_sec = float(self.config.get("timings", {}).get("test_step_sec", 1.5))

        try:
            active_rules = [r for r in self.leds.get("rules", []) if not r.get("ignore", False)]
            items = [
                self.leds.get("not_connected", DEFAULT_LEDS["not_connected"]),
                self.leds.get("connected_idle", DEFAULT_LEDS["connected_idle"]),
                self.leds.get("connected_default", DEFAULT_LEDS["connected_default"]),
            ] + active_rules
            for rule in items:
                if self.stop_event.is_set():
                    return
                self.apply_rgb(rule.get("color", [0, 0, 0]), f"Test: {rule.get('name', 'Rule')}")
                if self.stop_event.wait(step_sec):
                    return
        finally:
            self.testing_event.clear()
            self.rule_changed_event.set()
            logger.info("Finished LED test sequence")

    def on_test_clicked(self, icon, item):
        threading.Thread(target=self.run_led_test_worker, daemon=True).start()

    def on_reload_joysticks_clicked(self, icon, item):
        logger.info("User triggered 'Reload Joysticks'")
        self.refresh_joysticks(apply_current=True)

    def on_reload_all_clicked(self, icon, item):
        logger.info("User triggered 'Reload Config, LEDs & Drivers'")
        self.config = load_config()
        self.leds = load_leds()
        self.profile = load_profile(self.config.get("active_profile", "sc_4x"))
        with self.hid_lock:
            self.joystick_drivers, self.game_driver = load_external_drivers(self.config, self.profile)
        self.last_rule_name = None
        self.refresh_joysticks(apply_current=True)
        self.rule_changed_event.set()

    def on_exit_clicked(self, icon, item):
        logger.info("=== LightFeedback exiting ===")
        self.stop_event.set()
        with self.hid_lock:
            for drv in self.joystick_drivers:
                try:
                    drv.shutdown()
                except Exception:
                    pass
        icon.stop()

    def _status_label(self, item) -> str:
        name = self.get_active_rule().get("name", "Idle")
        if self.stick_count == 0:
            return f"{name} | No Joysticks Found (x_x)"
        return f"{name} | {self.stick_count} joystick(s)"

    def _on_tray_ready(self, icon):
        icon.visible = True
        self.usb_watcher.attach_to_pystray(icon)
        rule = self.get_active_rule()
        self.apply_rgb(rule.get("color", [1, 1, 1]), rule.get("name", "Not Connected"))

    def run(self):
        threading.Thread(target=self.led_render_loop, daemon=True).start()
        threading.Thread(
            target=self.game_driver.stream,
            args=(self.on_telemetry_frame, self.on_game_connected, self.on_game_waiting, self.stop_event),
            daemon=True,
        ).start()

        menu = pystray.Menu(
            pystray.MenuItem(self._status_label, None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Test LEDs", self.on_test_clicked),
            pystray.MenuItem("Reload Joysticks", self.on_reload_joysticks_clicked),
            pystray.MenuItem("Reload Config, LEDs & Drivers", self.on_reload_all_clicked),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self.on_exit_clicked),
        )

        self.icon = pystray.Icon(
            "LightFeedback",
            self._make_tray_image(1, 1, 1, no_sticks=True),
            "LightFeedback",
            menu,
        )
        self.icon.run(setup=self._on_tray_ready)


if __name__ == "__main__":
    app = LightFeedbackController()
    app.run()
