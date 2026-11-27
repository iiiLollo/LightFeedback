import datetime
import json
import os
import sys
import threading
import time
import hid
import grpc
import pystray
from PIL import Image, ImageDraw
from grpc_reflection.v1alpha import proto_reflection_descriptor_database
from google.protobuf import descriptor_pool, message_factory


def get_app_dir() -> str:
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


CONFIG_PATH = os.path.join(get_app_dir(), "config.json")
DUMP_PATH = os.path.join(get_app_dir(), "telemetry_dump.jsonl")

DEFAULT_CONFIG = {
    "grpc_target": "localhost:2942",
    "virpil_vid": "0x3344",
    "blink_on_sec": 2.0,
    "blink_off_sec": 2.0,
    "colors": {
        "ON_FOOT": [0, 3, 0],
        "NAV_MODE": [0, 0, 3],
        "SCM_MODE": [3, 0, 0],
        "GEAR_DOWN": [3, 2, 0],
        "WAITING_ON": [1, 1, 1],
        "WAITING_OFF": [0, 0, 0],
    },
}


def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_CONFIG, f, indent=2)
        return DEFAULT_CONFIG.copy()

    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            user_cfg = json.load(f)
        merged = DEFAULT_CONFIG.copy()
        merged.update(user_cfg)
        merged["colors"] = {**DEFAULT_CONFIG["colors"], **user_cfg.get("colors", {})}
        return merged
    except Exception:
        return DEFAULT_CONFIG.copy()


def get_connected_virpil_paths(vid: int) -> list:
    seen = set()
    paths = []
    for d in hid.enumerate(vid, 0):
        key = (d["product_id"], d.get("serial_number") or d["path"])
        if key not in seen:
            seen.add(key)
            paths.append(d["path"])
    return paths


def set_all_virpil_leds(vid: int, r: int, g: int, b: int) -> int:
    color_byte = ((b & 0x03) << 4) | ((g & 0x03) << 2) | (r & 0x03)

    # 38-byte HID Feature Report: Report ID 0x02, Board 0x01 (Grip), Command 56 (All Grip LEDs)
    packet = bytearray(38)
    packet[0] = 0x02
    packet[1] = 0x01
    packet[2] = 56
    packet[3] = color_byte

    updated = 0
    for path in get_connected_virpil_paths(vid):
        dev = hid.device()
        try:
            dev.open_path(path)
            dev.send_feature_report(packet)
            updated += 1
        except OSError:
            pass
        finally:
            try:
                dev.close()
            except Exception:
                pass
    return updated


def determine_target_state(telemetry_dict: dict) -> str:
    text_blob = str(telemetry_dict).lower()

    in_vehicle = (
        telemetry_dict.get("in_vehicle", False)
        or telemetry_dict.get("is_seated", False)
        or ("vehicle" in telemetry_dict and bool(telemetry_dict["vehicle"]))
    )
    if not in_vehicle:
        return "ON_FOOT"

    gear_down = (
        telemetry_dict.get("landing_gear_deployed", False)
        or telemetry_dict.get("gear_down", False)
        or "'landing_gear': true" in text_blob
        or "'geardown': true" in text_blob
    )
    if gear_down:
        return "GEAR_DOWN"

    master_mode = str(
        telemetry_dict.get("master_mode")
        or telemetry_dict.get("flight_mode")
        or ""
    ).upper()

    if "NAV" in master_mode or "'nav'" in text_blob:
        return "NAV_MODE"

    return "SCM_MODE"


def proto_to_dict(msg) -> dict:
    result = {}
    for field, value in msg.ListFields():
        if field.type == field.TYPE_MESSAGE:
            if field.label == field.LABEL_REPEATED:
                result[field.name] = [proto_to_dict(v) for v in value]
            else:
                result[field.name] = proto_to_dict(value)
        else:
            result[field.name] = value
    return result


class VirpilTrayApp:
    def __init__(self):
        self.config = load_config()
        self.stop_event = threading.Event()
        self.testing_event = threading.Event()
        self.debug_enabled = False
        self.debug_lock = threading.Lock()
        self.current_status = "Waiting for Star Citizen..."
        self.stick_count = 0
        self.icon = None

    @property
    def vid(self) -> int:
        val = self.config.get("virpil_vid", "0x3344")
        return int(val, 16) if isinstance(val, str) else int(val)

    def _make_tray_image(self, r: int, g: int, b: int) -> Image.Image:
        rgb = (min(255, r * 85), min(255, g * 85), min(255, b * 85))
        if rgb == (0, 0, 0):
            rgb = (45, 45, 45)

        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse((6, 6, 58, 58), fill=rgb, outline=(220, 220, 220, 255), width=4)
        return img

    def write_debug_entry(self, event_type: str, payload: dict):
        if not self.debug_enabled:
            return
        record = {
            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "event": event_type,
            "data": payload,
        }
        with self.debug_lock:
            try:
                with open(DUMP_PATH, "a", encoding="utf-8") as f:
                    f.write(json.dumps(record, default=str) + "\n")
            except Exception:
                pass

    def apply_color_key(self, color_key: str, status_label: str | None = None):
        r, g, b = self.config["colors"].get(color_key, [0, 0, 0])
        self.stick_count = set_all_virpil_leds(self.vid, r, g, b)
        if status_label:
            self.current_status = status_label
        if self.icon:
            debug_tag = " [DEBUG]" if self.debug_enabled else ""
            self.icon.icon = self._make_tray_image(r, g, b)
            self.icon.title = f"LightFeedback{debug_tag} | {self.current_status} ({self.stick_count} stick)"

    def run_led_test_worker(self):
        if self.testing_event.is_set():
            return
        self.testing_event.set()
        try:
            for state in ("ON_FOOT", "NAV_MODE", "SCM_MODE", "GEAR_DOWN"):
                if self.stop_event.is_set():
                    return
                self.apply_color_key(state, f"Test: {state}")
                time.sleep(1.5)
            for _ in range(2):
                if self.stop_event.is_set():
                    return
                self.apply_color_key("WAITING_ON", "Test: Blink ON")
                time.sleep(self.config["blink_on_sec"])
                self.apply_color_key("WAITING_OFF", "Test: Blink OFF")
                time.sleep(self.config["blink_off_sec"])
        finally:
            self.testing_event.clear()

    def _stream_once(self):
        target = self.config["grpc_target"]
        channel = grpc.insecure_channel(target)
        reflection_db = proto_reflection_descriptor_database.ProtoReflectionDescriptorDatabase(channel)
        pool = descriptor_pool.DescriptorPool(reflection_db)

        services = reflection_db.get_services()
        telemetry_services = [s for s in services if "telemetry" in s.lower()]
        if not telemetry_services:
            raise RuntimeError("Telemetry service unavailable")

        service_desc = pool.FindServiceByName(telemetry_services[0])
        stream_method = next(
            (m for m in service_desc.methods if m.server_streaming),
            service_desc.methods[0],
        )

        req_cls = message_factory.GetMessageClass(stream_method.input_type)
        res_cls = message_factory.GetMessageClass(stream_method.output_type)

        rpc_path = f"/{service_desc.full_name}/{stream_method.name}"
        stub = channel.unary_stream(
            rpc_path,
            request_serializer=req_cls.SerializeToString,
            response_deserializer=res_cls.FromString,
        )

        self.write_debug_entry("stream_connected", {"rpc_path": rpc_path})
        last_state = None
        last_sticks = -1

        for response in stub(req_cls()):
            if self.stop_event.is_set():
                break

            data = proto_to_dict(response)
            state = determine_target_state(data)

            if self.debug_enabled:
                self.write_debug_entry("telemetry_frame", {"resolved_state": state, "raw": data})

            if self.testing_event.is_set():
                continue

            sticks = len(get_connected_virpil_paths(self.vid))
            if state != last_state or sticks != last_sticks:
                self.write_debug_entry("state_change", {"from": last_state, "to": state, "sticks": sticks})
                self.apply_color_key(state, f"In-Game: {state}")
                last_state = state
                last_sticks = sticks

    def background_loop(self):
        while not self.stop_event.is_set():
            if self.testing_event.is_set():
                time.sleep(0.2)
                continue

            try:
                self._stream_once()
            except Exception as exc:
                if self.stop_event.is_set():
                    break
                self.write_debug_entry("stream_waiting", {"error": str(exc)})
                if not self.testing_event.is_set():
                    self.apply_color_key("WAITING_ON", "Waiting for Star Citizen...")
                if self.stop_event.wait(self.config["blink_on_sec"]):
                    break

                if not self.testing_event.is_set():
                    self.apply_color_key("WAITING_OFF", "Waiting for Star Citizen...")
                if self.stop_event.wait(self.config["blink_off_sec"]):
                    break

    def on_test_clicked(self, icon, item):
        threading.Thread(target=self.run_led_test_worker, daemon=True).start()

    def on_debug_clicked(self, icon, item):
        self.debug_enabled = not self.debug_enabled
        if self.debug_enabled:
            self.write_debug_entry("debug_started", {"dump_path": DUMP_PATH})
        else:
            with self.debug_lock:
                try:
                    with open(DUMP_PATH, "a", encoding="utf-8") as f:
                        record = {
                            "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            "event": "debug_stopped",
                        }
                        f.write(json.dumps(record) + "\n")
                except Exception:
                    pass
        if self.icon:
            self.icon.update_menu()

    def on_reload_clicked(self, icon, item):
        self.config = load_config()
        self.current_status = "Config reloaded"

    def on_exit_clicked(self, icon, item):
        if self.debug_enabled:
            self.write_debug_entry("app_exit", {})
            self.debug_enabled = False
        self.stop_event.set()
        set_all_virpil_leds(self.vid, 0, 0, 0)
        icon.stop()

    def run(self):
        worker = threading.Thread(target=self.background_loop, daemon=True)
        worker.start()

        menu = pystray.Menu(
            pystray.MenuItem(lambda item: f"{self.current_status} ({self.stick_count} stick)", None, enabled=False),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Test LEDs", self.on_test_clicked),
            pystray.MenuItem(
                "Debug Dump (telemetry_dump.jsonl)",
                self.on_debug_clicked,
                checked=lambda item: self.debug_enabled,
            ),
            pystray.MenuItem("Reload config.json", self.on_reload_clicked),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", self.on_exit_clicked),
        )

        self.icon = pystray.Icon(
            "LightFeedback",
            self._make_tray_image(1, 1, 1),
            "LightFeedback",
            menu,
        )
        self.icon.run()


if __name__ == "__main__":
    app = VirpilTrayApp()
    app.run()
