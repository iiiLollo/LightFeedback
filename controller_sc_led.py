import ctypes
from ctypes import wintypes
import datetime
import importlib.util
import inspect
import json
import grpc
import logging
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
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

EFFECT_OPTIONS = ("Fixed", "Slow", "Med", "Fast", "Off")
BLINK_PRESETS = {
    "Slow": 1.5,
    "Med": 0.6,
    "Fast": 0.3,
}

DEFAULT_CONFIG = {
    "active_game": "sc_5x",
    "active_profile": "sc_5x",
    "grpc_target": "localhost:2942",
    "grpc_passphrase": "",
    "debug": False,
    "timings": {
        "test_step_sec": 1.5,
    },
}

DEFAULT_LEDS = {
    "not_connected": {
        "name": "Not Connected",
        "mode": "fixed",
        "color": list((1, 1, 1)),
    },
    "connected_idle": {
        "name": "Connected (Waiting for Telemetry)",
        "mode": "fixed",
        "color": list((0, 1, 0)),
    },
    "connected_default": {
        "name": "Connected (Default / On Foot)",
        "mode": "fixed",
        "color": list((0, 3, 0)),
    },
    "on_exit": {
        "name": "On Exit (Restore Stick Color)",
        "mode": "fixed",
        "color": list((0, 0, 0)),
    },
    "rules": [
        {
            "name": "Landing Gear Moving",
            "priority": 100,
            "when": {"in_vehicle": True, "gear_state": "moving"},
            "mode": "blink",
            "color": list((3, 1, 0)),
            "off_color": list((0, 0, 0)),
            "on_sec": 0.3,
            "off_sec": 0.3,
            "ignore": False,
        },
        {
            "name": "Landing Gear Down",
            "priority": 90,
            "when": {"in_vehicle": True, "gear_state": "down"},
            "mode": "fixed",
            "color": list((3, 1, 0)),
            "ignore": False,
        },
        {
            "name": "Quantum Traveling",
            "priority": 75,
            "when": {"in_vehicle": True, "master_mode": "NAV", "quantum_spool": "traveling"},
            "mode": "fixed",
            "color": list((0, 3, 3)),
            "ignore": False,
        },
        {
            "name": "Quantum Spooled",
            "priority": 70,
            "when": {"in_vehicle": True, "master_mode": "NAV", "quantum_spool": "spooled"},
            "mode": "blink",
            "color": list((0, 3, 3)),
            "off_color": list((0, 0, 1)),
            "on_sec": 0.3,
            "off_sec": 0.3,
            "ignore": False,
        },
        {
            "name": "NAV Mode",
            "priority": 50,
            "when": {"in_vehicle": True, "master_mode": "NAV"},
            "mode": "fixed",
            "color": list((0, 1, 3)),
            "ignore": False,
        },
        {
            "name": "SCM (Shields Offline)",
            "priority": 30,
            "when": {"in_vehicle": True, "master_mode": "SCM", "shields_state": "offline"},
            "mode": "blink",
            "color": list((3, 0, 0)),
            "off_color": list((1, 0, 0)),
            "on_sec": 0.6,
            "off_sec": 0.6,
            "ignore": True,
        },
        {
            "name": "SCM (Weapons Offline)",
            "priority": 30,
            "when": {"in_vehicle": True, "master_mode": "SCM", "weapons_state": "offline"},
            "mode": "blink",
            "color": list((3, 0, 0)),
            "off_color": list((1, 0, 0)),
            "on_sec": 0.6,
            "off_sec": 0.6,
            "ignore": True,
        },
        {
            "name": "Seated / SCM Mode",
            "priority": 10,
            "when": {"in_vehicle": True},
            "mode": "fixed",
            "color": list((3, 0, 0)),
            "ignore": False,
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
        return json.loads(json.dumps(default_data))

    try:
        with open(path, "r", encoding="utf-8") as f:
            user_data = json.load(f)
        logger.info(f"Loaded {label} successfully")
        return user_data
    except Exception as exc:
        logger.error(f"Error reading {label} ({exc}); using built-in defaults")
        return json.loads(json.dumps(default_data))


def load_config() -> dict:
    raw = load_json_with_default(CONFIG_PATH, DEFAULT_CONFIG, "config/config.json")
    merged = _deep_merge(DEFAULT_CONFIG, raw)
    configure_logging(bool(merged.get("debug", False)))
    return merged

def save_config(cfg: dict) -> None:
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    logger.info(f"Saved updated config to {CONFIG_PATH}")


def load_leds() -> dict:
    raw = load_json_with_default(LEDS_PATH, DEFAULT_LEDS, "config/leds.json")
    return {
        "not_connected": {**DEFAULT_LEDS["not_connected"], **raw.get("not_connected", {})},
        "connected_idle": {**DEFAULT_LEDS["connected_idle"], **raw.get("connected_idle", {})},
        "connected_default": {**DEFAULT_LEDS["connected_default"], **raw.get("connected_default", {})},
        "on_exit": {**DEFAULT_LEDS["on_exit"], **raw.get("on_exit", {})},
        "rules": raw.get("rules", json.loads(json.dumps(DEFAULT_LEDS["rules"]))),
    }


def save_leds(leds_cfg: dict) -> None:
    os.makedirs(os.path.dirname(LEDS_PATH), exist_ok=True)
    with open(LEDS_PATH, "w", encoding="utf-8") as f:
        json.dump(leds_cfg, f, indent=2)
    logger.info(f"Saved updated LED rules to {LEDS_PATH}")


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


def _virpil_to_hex(rgb_seq) -> str:
    vals = list(rgb_seq)
    r, g, b = int(vals.pop(0)), int(vals.pop(0)), int(vals.pop(0))
    return f"#{min(255, r * 85):02x}{min(255, g * 85):02x}{min(255, b * 85):02x}"


def _contrast_fg(rgb_seq) -> str:
    vals = list(rgb_seq)
    r, g, b = int(vals.pop(0)), int(vals.pop(0)), int(vals.pop(0))
    luminance = (r * 85 * 0.299) + (g * 85 * 0.587) + (b * 85 * 0.114)
    return "#111111" if luminance > 130 else "#f4f4f5"


def _rule_to_effect(rule: dict) -> str:
    mode = str(rule.get("mode", "fixed")).lower()
    if mode == "off":
        return "Off"
    if mode == "blink":
        on_sec = float(rule.get("on_sec", 0.6))
        if on_sec >= 1.1:
            return "Slow"
        if on_sec <= 0.42:
            return "Fast"
        return "Med"
    return "Fixed"


def _apply_effect_to_rule(rule: dict, effect: str) -> None:
    if effect == "Off":
        rule["mode"] = "off"
    elif effect in BLINK_PRESETS:
        sec = BLINK_PRESETS[effect]
        rule["mode"] = "blink"
        rule["on_sec"] = sec
        rule["off_sec"] = sec
        off_c = rule.get("off_color")
        if not off_c or list(off_c) == list(rule.get("color", list((0, 0, 0)))):
            rule["off_color"] = list((0, 0, 0))
    else:
        rule["mode"] = "fixed"


class ColorEditorWindow:
    def __init__(self, leds_cfg: dict, status_text: str, current_passphrase: str, auth_ok: bool, on_save_callback, on_save_passphrase_callback, on_preview_callback, on_close_callback):
        self.leds_cfg = json.loads(json.dumps(leds_cfg))
        self.status_text = status_text
        self.current_passphrase = current_passphrase
        self.auth_ok = auth_ok
        self.on_save_callback = on_save_callback
        self.on_save_passphrase_callback = on_save_passphrase_callback
        self.on_preview_callback = on_preview_callback
        self.on_close_callback = on_close_callback
        self.passphrase_var = None
        self.pass_border = None
        self.pass_save_btn = None
        self.root = None
        self.rows = []
        self.is_testing = False
        self.hovered_row = None
        self.test_btn = None

    def bring_to_front(self):
        if self.root is not None:
            try:
                self.root.after(0, self._focus_window)
            except Exception:
                pass

    def _focus_window(self):
        if self.root is not None:
            self.root.deiconify()
            self.root.lift()
            self.root.focus_force()

    def _open_palette_popup(self, current_rgb: list[int], on_pick):
        picker = tk.Toplevel(self.root)
        picker.title("Virpil 64-Color Palette")
        picker.configure(bg="#18181b")
        picker.resizable(False, False)
        picker.transient(self.root)
        picker.grab_set()

        tk.Label(
            picker,
            text="Pick Virpil Hardware Color (R, G, B: 0–3)",
            bg="#18181b",
            fg="#e4e4e7",
            font=("Segoe UI", 9, "bold"),
        ).pack(padx=12, pady=(10, 6))

        grid = tk.Frame(picker, bg="#18181b")
        grid.pack(padx=12, pady=(0, 12))

        for idx in range(64):
            r = (idx // 16) % 4
            g = (idx // 4) % 4
            b = idx % 4
            rgb = list((r, g, b))
            hex_col = _virpil_to_hex(rgb)
            fg_col = _contrast_fg(rgb)
            is_selected = rgb == list(current_rgb)

            btn = tk.Button(
                grid,
                text=f"{r},{g},{b}",
                width=5,
                bg=hex_col,
                fg=fg_col,
                activebackground=hex_col,
                activeforeground=fg_col,
                relief="solid" if is_selected else "flat",
                bd=2 if is_selected else 1,
                font=("Consolas", 8, "bold" if is_selected else "normal"),
                command=lambda c=rgb: (on_pick(c), picker.destroy()),
            )
            btn.grid(row=idx // 8, column=idx % 8, padx=2, pady=2)

    def _set_pass_border(self, state: str):
        if self.pass_border is None:
            return
        colors = {"ok": "#22c55e", "error": "#ef4444", "checking": "#f59e0b"}
        self.pass_border.configure(bg=colors.get(state, "#3f3f46"))

    def _handle_save_passphrase(self):
        new_pass = self.passphrase_var.get().strip() if self.passphrase_var is not None else ""
        self.current_passphrase = new_pass
        if not new_pass:
            self._set_pass_border("error")
            self.on_save_passphrase_callback("", None)
            return
        self._set_pass_border("checking")
        if self.pass_save_btn is not None:
            self.pass_save_btn.configure(state="disabled", text="Testing...")

        def _done(ok: bool):
            if self.root is None:
                return
            try:
                self.root.after(0, lambda: self._finish_pass_check(ok))
            except Exception:
                pass

        self.on_save_passphrase_callback(new_pass, _done)

    def _finish_pass_check(self, ok: bool):
        self._set_pass_border("ok" if ok else "error")
        if self.pass_save_btn is not None:
            self.pass_save_btn.configure(state="normal", text="Save")

    def _toggle_testing(self):
        self.is_testing = not self.is_testing
        if self.test_btn is not None:
            if self.is_testing:
                self.test_btn.configure(text="Testing", bg="#d97706", fg="#ffffff", activebackground="#b45309")
                if self.hovered_row is not None:
                    self._preview_row(self.hovered_row)
                else:
                    self.on_preview_callback({"name": "Testing", "mode": "off", "color": [0, 0, 0]})
            else:
                self.test_btn.configure(text="Test LEDs", bg="#3f3f46", fg="#f4f4f5", activebackground="#52525b")
                self.on_preview_callback(None)

    def _preview_row(self, rd: dict):
        self.hovered_row = rd
        if not self.is_testing:
            return
        preview = json.loads(json.dumps(rd["target"]))
        preview["color"] = list(rd["color"])
        _apply_effect_to_rule(preview, rd["effect_var"].get())
        self.on_preview_callback(preview)

    def _handle_close(self):
        if self.is_testing:
            self.is_testing = False
            self.on_preview_callback(None)
        try:
            if self.root is not None:
                self.root.quit()
                self.root.destroy()
        except Exception:
            pass
        finally:
            self.root = None
            self.on_close_callback()

    def _handle_save(self):
        for item in self.rows:
            target = item["target"]
            target["color"] = list(item["color"])
            _apply_effect_to_rule(target, item["effect_var"].get())
            if item["has_ignore"]:
                target["ignore"] = bool(item["ignore_var"].get())

        new_pass = self.passphrase_var.get().strip() if self.passphrase_var is not None else self.current_passphrase
        self.on_save_callback(self.leds_cfg, new_pass)
        self._handle_close()

    def show(self):
        self.root = tk.Tk()
        self.root.title("LightFeedback — LED Color & Mode Editor")
        self.root.configure(bg="#18181b")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self._handle_close)

        style = ttk.Style(self.root)
        try:
            style.theme_use("clam")
        except Exception:
            pass
        style.configure(
            "Dark.TCombobox",
            fieldbackground="#27272a",
            background="#3f3f46",
            foreground="#f4f4f5",
            arrowcolor="#f4f4f5",
            bordercolor="#3f3f46",
        )
        self.root.option_add("*TCombobox*Listbox.background", "#27272a")
        self.root.option_add("*TCombobox*Listbox.foreground", "#f4f4f5")
        self.root.option_add("*TCombobox*Listbox.selectBackground", "#2563eb")
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#ffffff")

        header_frame = tk.Frame(self.root, bg="#18181b")
        header_frame.pack(fill="x", padx=16, pady=(14, 6))

        tk.Label(
            header_frame,
            text="Configure LED Colors, Effects & Ignored States",
            bg="#18181b",
            fg="#f4f4f5",
            font=("Segoe UI", 11, "bold"),
        ).pack(anchor="w")

        tk.Label(
            header_frame,
            text=self.status_text,
            bg="#18181b",
            fg="#4ade80" if "0 Joystick" not in self.status_text else "#f87171",
            font=("Segoe UI", 9, "bold"),
        ).pack(anchor="w", pady=(2, 0))

        auth_row = tk.Frame(header_frame, bg="#18181b")
        auth_row.pack(fill="x", pady=(8, 2))
        tk.Label(auth_row, text="SC Comms Passphrase:", bg="#18181b", fg="#d4d4d8", font=("Segoe UI", 9, "bold")).pack(side="left")
        init_border = "#22c55e" if (self.current_passphrase.strip() and self.auth_ok) else "#ef4444"
        self.pass_border = tk.Frame(auth_row, bg=init_border, padx=2, pady=2)
        self.pass_border.pack(side="left", padx=(8, 6))
        self.passphrase_var = tk.StringVar(master=self.root, value=self.current_passphrase)
        tk.Entry(
            self.pass_border, textvariable=self.passphrase_var, width=26,
            bg="#27272a", fg="#f4f4f5", insertbackground="#f4f4f5",
            relief="flat", bd=4, font=("Consolas", 9),
        ).pack(side="left")
        self.pass_save_btn = tk.Button(
            auth_row, text="Save", width=7, bg="#2563eb", fg="#ffffff",
            activebackground="#1d4ed8", activeforeground="#ffffff",
            relief="flat", font=("Segoe UI", 8, "bold"), pady=3,
            command=self._handle_save_passphrase,
        )
        self.pass_save_btn.pack(side="left")

        table = tk.Frame(self.root, bg="#27272a", bd=1, relief="solid")
        table.pack(fill="both", padx=16, pady=6)

        headers = (
            ("Telemetry / Connection Mode", 30, "w"),
            ("Color", 12, "center"),
            ("Effect", 10, "center"),
            ("Ignore", 8, "center"),
        )
        for col_idx, (text, width, anchor) in enumerate(headers):
            tk.Label(
                table,
                text=text,
                width=width,
                anchor=anchor,
                bg="#3f3f46",
                fg="#fafafa",
                font=("Segoe UI", 9, "bold"),
                padx=8,
                pady=6,
            ).grid(row=0, column=col_idx, sticky="ew")

        entries = [
            (self.leds_cfg["not_connected"], False),
            (self.leds_cfg["connected_idle"], False),
            (self.leds_cfg["connected_default"], False),
            (self.leds_cfg["on_exit"], False),
        ] + [(rule, True) for rule in self.leds_cfg.get("rules", [])]

        self.rows = []
        for row_idx, (target, has_ignore) in enumerate(entries, start=1):
            row_bg = "#27272a" if row_idx % 2 == 1 else "#202023"
            rgb = list(target.get("color", list((0, 0, 0))))
            effect_var = tk.StringVar(master=self.root, value=_rule_to_effect(target))
            ignore_var = tk.BooleanVar(master=self.root, value=bool(target.get("ignore", False)))

            row_data = {
                "target": target,
                "color": rgb,
                "effect_var": effect_var,
                "ignore_var": ignore_var,
                "has_ignore": has_ignore,
            }

            name_lbl = tk.Label(
                table,
                text=target.get("name", f"Rule {row_idx}"),
                anchor="w",
                bg=row_bg,
                fg="#e4e4e7",
                font=("Segoe UI", 9),
                padx=8,
                pady=5,
            )
            name_lbl.grid(row=row_idx, column=0, sticky="ew")

            r_val, g_val, b_val = tuple(rgb)
            swatch_btn = tk.Button(
                table,
                text=f"({r_val}, {g_val}, {b_val})",
                width=10,
                bg=_virpil_to_hex(rgb),
                fg=_contrast_fg(rgb),
                activebackground=_virpil_to_hex(rgb),
                activeforeground=_contrast_fg(rgb),
                relief="raised",
                bd=1,
                font=("Consolas", 9, "bold"),
            )

            def _make_picker_cmd(rd=row_data, btn=swatch_btn):
                def _on_picked(new_rgb):
                    rd["color"] = list(new_rgb)
                    nr, ng, nb = tuple(new_rgb)
                    hx = _virpil_to_hex(new_rgb)
                    fg = _contrast_fg(new_rgb)
                    btn.configure(
                        text=f"({nr}, {ng}, {nb})",
                        bg=hx,
                        fg=fg,
                        activebackground=hx,
                        activeforeground=fg,
                    )
                    if self.is_testing:
                        self._preview_row(rd)
                return lambda: self._open_palette_popup(rd["color"], _on_picked)

            swatch_btn.configure(command=_make_picker_cmd())
            swatch_btn.grid(row=row_idx, column=1, padx=8, pady=4)

            effect_box = ttk.Combobox(
                table,
                textvariable=effect_var,
                values=EFFECT_OPTIONS,
                state="readonly",
                width=8,
                style="Dark.TCombobox",
                font=("Segoe UI", 9),
            )
            effect_box.grid(row=row_idx, column=2, padx=8, pady=4)

            if has_ignore:
                chk = tk.Checkbutton(
                    table,
                    variable=ignore_var,
                    bg=row_bg,
                    activebackground=row_bg,
                    selectcolor="#18181b",
                    fg="#f4f4f5",
                    activeforeground="#f4f4f5",
                    highlightthickness=0,
                    bd=0,
                )
                chk.grid(row=row_idx, column=3, padx=8, pady=4)
            else:
                tk.Label(
                    table,
                    text="—",
                    bg=row_bg,
                    fg="#71717a",
                    font=("Segoe UI", 9),
                ).grid(row=row_idx, column=3, padx=8, pady=4)

            effect_box.bind("<<ComboboxSelected>>", lambda _e, rd=row_data: self._preview_row(rd) if self.is_testing else None)
            for w in (name_lbl, swatch_btn, effect_box):
                w.bind("<Enter>", lambda _e, rd=row_data: self._preview_row(rd))
            self.rows.append(row_data)

        def _on_table_motion(event):
            if not self.is_testing:
                return
            _col, r_idx = table.grid_location(event.x, event.y)
            if 1 <= r_idx <= len(self.rows):
                rd = self.rows[r_idx - 1]
                if self.hovered_row is not rd:
                    self._preview_row(rd)

        table.bind("<Motion>", _on_table_motion)
        for child in table.winfo_children():
            child.bind("<Motion>", _on_table_motion, add="+")

        btn_bar = tk.Frame(self.root, bg="#18181b")
        btn_bar.pack(fill="x", padx=16, pady=(8, 14))

        self.test_btn = tk.Button(
            btn_bar,
            text="Test LEDs",
            width=11,
            bg="#3f3f46",
            fg="#f4f4f5",
            activebackground="#52525b",
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            pady=5,
            command=self._toggle_testing,
        )
        self.test_btn.pack(side="left")

        tk.Button(
            btn_bar,
            text="Save",
            width=11,
            bg="#2563eb",
            fg="#ffffff",
            activebackground="#1d4ed8",
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 9, "bold"),
            pady=5,
            command=self._handle_save,
        ).pack(side="right", padx=(8, 0))

        tk.Button(
            btn_bar,
            text="Cancel",
            width=11,
            bg="#3f3f46",
            fg="#e4e4e7",
            activebackground="#52525b",
            activeforeground="#ffffff",
            relief="flat",
            font=("Segoe UI", 9),
            pady=5,
            command=self._handle_close,
        ).pack(side="right")

        self.root.mainloop()

class LightFeedbackController:
    def __init__(self):
        self.config = load_config()
        self.leds = load_leds()
        self.profile = load_profile(self.config.get("active_profile", "sc_4x"))
        self.joystick_drivers, self.game_driver = load_external_drivers(self.config, self.profile)

        self.running = True
        self.stop_event = threading.Event()
        self.testing = False
        self.is_connected = False
        self.has_received_frame = False
        self.last_normalized_state = None
        self.last_rule_name = None
        self.last_wait_status = "DISCONNECTED"
        self.preview_rule = None
        self._ui_open_event = threading.Event()

        self.state_lock = threading.Lock()
        self.rule_changed_event = threading.Event()
        self.active_rule = self.leds["not_connected"]
        self.last_sent_color = None
        self.dump_lock = threading.Lock()

        self.editor_lock = threading.Lock()
        self.active_editor = None

        self.connected_joystick_count = 0
        self.usb_watcher = WindowsUsbWatcher(self._on_usb_hotplug)
        self.icon = None

    def get_joystick_status_text(self) -> str:
        total = 0
        details = []
        for drv in self.joystick_drivers:
            try:
                res = drv.refresh_devices()
                count = int(res) if isinstance(res, int) else (len(res) if res else 0)
            except Exception:
                count = 0
            total += count
            if count > 0:
                details.append(f"{drv.name}: {count}")
        self.connected_joystick_count = total
        if total == 0:
            return "Joysticks: 0 Connected"
        suffix = f" ({", ".join(details)})" if details else ""
        return f"Joysticks: {total} Connected{suffix}"

    def _update_tray_tooltip(self):
        status = self.get_joystick_status_text()
        if self.icon:
            self.icon.icon = self.create_tray_image(has_joysticks=(self.connected_joystick_count > 0))
            self.icon.title = f"LightFeedback ({self.game_driver.name}) — {status}"

    def reload_joysticks(self, icon=None, item=None):
        logger.info("Refreshing joystick device cache...")
        for drv in self.joystick_drivers:
            try:
                drv.refresh_devices()
            except Exception as exc:
                logger.error(f"JoystickDriver '{drv.name}' refresh error: {exc}")
        with self.state_lock:
            self.last_sent_color = None
        self.rule_changed_event.set()
        self._update_tray_tooltip()

    def _on_usb_hotplug(self):
        if not self.running:
            return
        self.reload_joysticks()

    def apply_color_to_sticks(self, rgb: list[int], force: bool = False):
        rgb_tuple = tuple(rgb)
        if not force and rgb_tuple == self.last_sent_color:
            return
        self.last_sent_color = rgb_tuple
        vals = list(rgb)
        r, g, b = int(vals.pop(0)), int(vals.pop(0)), int(vals.pop(0))
        total = 0
        for drv in self.joystick_drivers:
            try:
                cnt = drv.scan_and_apply(r, g, b)
                total += int(cnt) if isinstance(cnt, int) else 0
            except Exception as exc:
                logger.error(f"JoystickDriver '{drv.name}' error: {exc}")
        if total != self.connected_joystick_count:
            self.connected_joystick_count = total
            if self.icon:
                self.icon.icon = self.create_tray_image(has_joysticks=(total > 0))
                suffix = f"Joysticks: {total} Connected" if total > 0 else "Joysticks: 0 Connected"
                self.icon.title = f"LightFeedback ({self.game_driver.name}) — {suffix}"

    def set_active_rule(self, rule: dict):
        with self.state_lock:
            self.active_rule = rule
            self.last_sent_color = None
        self.rule_changed_event.set()

    def _reevaluate_current_state(self):
        if not self.is_connected:
            rule = self.leds["not_connected"]
        elif not self.has_received_frame or self.last_normalized_state is None:
            rule = self.leds["connected_idle"]
        else:
            rule = evaluate_normalized_state(self.last_normalized_state, self.leds)
        self.last_rule_name = rule.get("name")
        self.set_active_rule(rule)

    def _interruptible_sleep(self, seconds: float):
        if seconds > 0:
            self.rule_changed_event.wait(timeout=seconds)

    def led_render_loop(self):
        while self.running:
            if self.testing:
                time.sleep(0.05)
                continue

            self.rule_changed_event.clear()
            with self.state_lock:
                rule = self.preview_rule if self.preview_rule is not None else self.active_rule

            mode = str(rule.get("mode", "fixed")).lower()
            if mode == "off":
                self.apply_color_to_sticks(list((0, 0, 0)))
                self._interruptible_sleep(0.25)
            elif mode == "blink":
                on_color = rule.get("color", list((1, 1, 1)))
                off_color = rule.get("off_color", list((0, 0, 0)))
                on_sec = float(rule.get("on_sec", 0.6))
                off_sec = float(rule.get("off_sec", 0.6))

                self.apply_color_to_sticks(on_color)
                self._interruptible_sleep(on_sec)
                if not self.running or self.testing or self.rule_changed_event.is_set():
                    continue

                self.apply_color_to_sticks(off_color)
                self._interruptible_sleep(off_sec)
            else:
                self.apply_color_to_sticks(rule.get("color", list((0, 3, 0))))
                self._interruptible_sleep(0.25)

    def write_debug_dump(self, raw_hex: str, decoded: dict, normalized: dict, matched_rule: str):
        if not self.config.get("debug", False):
            return
        entry = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "matched_rule": matched_rule,
            "normalized": normalized,
            "raw_hex": raw_hex,
            "decoded": decoded,
        }
        try:
            with self.dump_lock:
                with open(DUMP_PATH, "a", encoding="utf-8") as f:
                    f.write(json.dumps(entry) + "\n")
        except Exception as exc:
            logger.error(f"Failed writing debug telemetry dump: {exc}")

    def on_game_connected(self, target: str = ""):
        self.is_connected = True
        if not self.has_received_frame:
            idle_rule = self.leds["connected_idle"]
            if self.last_rule_name != idle_rule.get("name"):
                self.last_rule_name = idle_rule.get("name")
                self.set_active_rule(idle_rule)

    def on_telemetry_frame(self, normalized: dict, raw_hex: str, decoded: dict):
        self.is_connected = True
        self.has_received_frame = True
        self.last_normalized_state = dict(normalized)
        matched_rule = evaluate_normalized_state(normalized, self.leds)
        rule_name = matched_rule.get("name")

        if rule_name != self.last_rule_name:
            self.last_rule_name = rule_name
            logger.info(f"State -> {rule_name} ({normalized})")
            self.set_active_rule(matched_rule)

        self.write_debug_dump(raw_hex, decoded, normalized, rule_name)

    def on_game_waiting(self, status_code: str):
        self.is_connected = False
        self.has_received_frame = False
        self.last_normalized_state = None
        self.last_wait_status = status_code
        if self.last_rule_name != "not_connected":
            self.last_rule_name = "not_connected"
            logger.info(f"Game telemetry unavailable ({status_code}); waiting for connection...")
            self.set_active_rule(self.leds["not_connected"])

    def telemetry_loop(self):
        while self.running:
            try:
                self.game_driver.stream(
                    on_frame=self.on_telemetry_frame,
                    on_connected=self.on_game_connected,
                    on_waiting=self.on_game_waiting,
                    stop_event=self.stop_event,
                )
            except Exception as exc:
                logger.error(f"GameDriver '{self.game_driver.name}' crashed: {exc}")
                self.on_game_waiting("DRIVER_ERROR")
                time.sleep(2.0)

    def reload_config(self, icon=None, item=None):
        logger.info("Reloading config, profile, and external drivers...")
        self.config = load_config()
        self.profile = load_profile(self.config.get("active_profile", "sc_4x"))
        self.joystick_drivers, self.game_driver = load_external_drivers(self.config, self.profile)
        with self.state_lock:
            self.last_sent_color = None
        self.rule_changed_event.set()
        self._update_tray_tooltip()

    def _save_and_test_passphrase(self, new_passphrase: str, done_cb=None):
        clean_pass = str(new_passphrase).strip()
        self.config["grpc_passphrase"] = clean_pass
        if hasattr(self.game_driver, "config") and isinstance(self.game_driver.config, dict):
            self.game_driver.config["grpc_passphrase"] = clean_pass
        save_config(self.config)
        self.reload_config()

        if not clean_pass:
            self.last_wait_status = "UNAUTHENTICATED"
            if done_cb:
                done_cb(False)
            return

        def _probe():
            ok = False
            target = self.config.get("grpc_target", "localhost:2942")
            rpc_paths = self.profile.get(
                "rpc_paths",
                ["/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream"],
            )
            channel = grpc.insecure_channel(target)
            try:
                grpc.channel_ready_future(channel).result(timeout=1.5)
                stub = channel.unary_stream(
                    rpc_paths[0],
                    request_serializer=lambda msg: msg,
                    response_deserializer=lambda raw: raw,
                )
                stream = stub(
                    b"",
                    metadata=[("authorization", f"Bearer {clean_pass}")],
                    timeout=2.5,
                )
                next(stream)
                stream.cancel()
                ok = True
                self.last_wait_status = "CONNECTED"
            except Exception as exc:
                code = exc.code().name if isinstance(exc, grpc.RpcError) else "DISCONNECTED"
                self.last_wait_status = code
                ok = False
            finally:
                try:
                    channel.close()
                except Exception:
                    pass
            if done_cb:
                done_cb(ok)

        if done_cb:
            threading.Thread(target=_probe, daemon=True).start()

    def _on_editor_saved(self, updated_leds: dict, new_passphrase: str):
        save_leds(updated_leds)
        self.leds = load_leds()
        old_pass = str(self.config.get("grpc_passphrase", "")).strip()
        if new_pass != old_pass:
            self._save_and_test_passphrase(new_pass, None)
        self._reevaluate_current_state()

    def _on_editor_closed(self):
        with self.editor_lock:
            self.active_editor = None

    def _ui_thread_loop(self):
        while self.running:
            if not self._ui_open_event.wait(timeout=0.5):
                continue
            self._ui_open_event.clear()
            if not self.running:
                break
            with self.editor_lock:
                if self.active_editor is not None:
                    continue
                cur_pass = str(self.config.get("grpc_passphrase", "")).strip()
                auth_ok = bool(cur_pass) and (self.is_connected or self.last_wait_status == "CONNECTED")
                joy_status = self.get_joystick_status_text()
                if not cur_pass:
                    joy_status = f"{joy_status}  |  SC Auth: PASSPHRASE MISSING"
                elif not self.is_connected and self.last_wait_status in ("UNAUTHENTICATED", "UNAVAILABLE"):
                    joy_status = f"{joy_status}  |  SC Auth: {self.last_wait_status}"
                editor = ColorEditorWindow(
                    leds_cfg=self.leds,
                    status_text=joy_status,
                    current_passphrase=cur_pass,
                    auth_ok=auth_ok,
                    on_save_callback=self._on_editor_saved,
                    on_save_passphrase_callback=self._save_and_test_passphrase,
                    on_preview_callback=self.preview_led_rule,
                    on_close_callback=self._on_editor_closed,
                )
                self.active_editor = editor
            try:
                editor.show()
            except Exception as exc:
                logger.error(f"Color editor error: {exc}")
                self._on_editor_closed()

    def open_color_editor(self, icon=None, item=None):
        with self.editor_lock:
            if self.active_editor is not None:
                self.active_editor.bring_to_front()
                return
        self._ui_open_event.set()

    def run_led_test_worker(self):
        if self.testing:
            return
        self.testing = True
        self.rule_changed_event.set()
        step_sec = float(self.config.get("timings", {}).get("test_step_sec", 1.5))

        try:
            sequence = [
                self.leds["not_connected"],
                self.leds["connected_idle"],
                self.leds["connected_default"],
            ] + [r for r in self.leds.get("rules", []) if not r.get("ignore", False)]

            for entry in sequence:
                if not self.running:
                    break
                logger.info(f"LED Test -> {entry.get('name', 'Unnamed')}")
                mode = str(entry.get("mode", "fixed")).lower()
                if mode == "off":
                    self.apply_color_to_sticks(list((0, 0, 0)), force=True)
                else:
                    self.apply_color_to_sticks(entry.get("color", list((1, 1, 1))), force=True)
                time.sleep(step_sec)
        finally:
            self.testing = False
            with self.state_lock:
                self.last_sent_color = None
            self.rule_changed_event.set()

    def preview_led_rule(self, rule: dict | None):
        with self.state_lock:
            self.preview_rule = rule
            self.last_sent_color = None
        if rule is None:
            self.last_rule_name = None
            self._reevaluate_current_state()
        else:
            self.rule_changed_event.set()

    def test_leds(self, icon=None, item=None):
        if not self.testing:
            threading.Thread(target=self.run_led_test_worker, daemon=True).start()

    def quit_app(self, icon=None, item=None):
        logger.info("Shutting down LightFeedback...")
        self.running = False
        self.stop_event.set()
        self.rule_changed_event.set()
        exit_cfg = self.leds.get("on_exit", {})
        if str(exit_cfg.get("mode", "fixed")).lower() == "off":
            er, eg, eb = 0, 0, 0
        else:
            vals = list(exit_cfg.get("color", list((0, 0, 0))))
            er, eg, eb = int(vals.pop(0)), int(vals.pop(0)), int(vals.pop(0))
        for drv in self.joystick_drivers:
            try:
                drv.shutdown(er, eg, eb)
            except TypeError:
                drv.shutdown()
            except Exception:
                pass
        if self.icon:
            self.icon.stop()

    def create_tray_image(self, has_joysticks: bool = True):
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        dc = ImageDraw.Draw(img)
        if has_joysticks:
            dc.ellipse((6, 6, 58, 58), fill=(15, 23, 42, 255), outline=(56, 189, 248, 255), width=4)
            dc.ellipse((20, 20, 44, 44), fill=(34, 197, 94, 255))
        else:
            triangle = ((32, 6), (59, 55), (5, 55))
            dc.polygon(triangle, fill=(250, 204, 21, 255), outline=(24, 24, 27, 255))
            dc.line(((32, 6), (59, 55), (5, 55), (32, 6)), fill=(24, 24, 27, 255), width=5, joint="curve")
            dc.rounded_rectangle((29, 21, 35, 39), radius=2, fill=(24, 24, 27, 255))
            dc.ellipse((28, 43, 36, 51), fill=(24, 24, 27, 255))
        return img

    def run(self):
        threading.Thread(target=self.led_render_loop, daemon=True).start()
        threading.Thread(target=self.telemetry_loop, daemon=True).start()
        threading.Thread(target=self._ui_thread_loop, daemon=True).start()

        status_text = self.get_joystick_status_text()
        menu = pystray.Menu(
            pystray.MenuItem("Select Colors...", self.open_color_editor, default=True),
            pystray.MenuItem("Reload Joysticks", self.reload_joysticks),
            pystray.MenuItem("Reload Config", self.reload_config),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self.quit_app),
        )
        self.icon = pystray.Icon(
            "LightFeedback",
            self.create_tray_image(has_joysticks=(self.connected_joystick_count > 0)),
            f"LightFeedback ({self.game_driver.name}) — {status_text}",
            menu,
        )

        def _on_setup(icon_instance: pystray.Icon):
            icon_instance.visible = True
            self.usb_watcher.attach_to_pystray(icon_instance)

        self.icon.run(setup=_on_setup)


def main():
    controller = LightFeedbackController()
    controller.run()


if __name__ == "__main__":
    main()
