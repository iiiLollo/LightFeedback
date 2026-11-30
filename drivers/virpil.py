import logging
import hid
from drivers.base import JoystickDriver

logger = logging.getLogger("LightFeedback")


class VirpilDriver(JoystickDriver):
    name = "virpil"

    def __init__(self, config: dict):
        self.config = config
        self._cached_interfaces: list[dict] = []
        self._scanned_once = False

    def update_config(self, config: dict):
        self.config = config

    @property
    def vid(self) -> int:
        val = self.config.get("virpil_vid", "0x3344")
        return int(val, 16) if isinstance(val, str) else int(val)

    @property
    def proto(self) -> dict:
        return self.config.get("hid_protocol", {})

    def refresh_devices(self) -> int:
        pref_str = str(self.proto.get("preferred_usage_page", "0xff00"))
        pref_page = int(pref_str, 16) if pref_str.startswith("0x") else int(pref_str)

        try:
            all_devs = hid.enumerate(self.vid, 0)
        except Exception as exc:
            logger.error(f"Virpil HID enumeration failed: {exc}")
            self._cached_interfaces = []
            self._scanned_once = True
            return 0

        all_devs.sort(
            key=lambda d: (
                0 if d.get("usage_page", 0) == pref_page else 1,
                d.get("interface_number", 0),
            )
        )

        selected = []
        seen_devices = set()
        for d in all_devs:
            dev_key = (d["product_id"], d.get("serial_number") or d.get("interface_number"))
            if dev_key in seen_devices:
                continue
            if d.get("usage_page", 0) == pref_page:
                seen_devices.add(dev_key)
                selected.append(d)

        if not selected:
            for d in all_devs:
                dev_key = (d["product_id"], d.get("serial_number") or d.get("interface_number"))
                if dev_key not in seen_devices:
                    seen_devices.add(dev_key)
                    selected.append(d)

        self._cached_interfaces = selected
        self._scanned_once = True
        logger.info(f"Virpil HID scan complete: {len(selected)} stick(s) cached")
        return len(selected)

    def _build_packet(self, r: int, g: int, b: int) -> bytearray:
        proto = self.proto
        bitmask = int(proto.get("color_bitmask", 128)) & 0xFF
        color_byte = bitmask | ((b & 0x03) << 4) | ((g & 0x03) << 2) | (r & 0x03)

        pkt_len = int(proto.get("packet_length", 38))
        packet = bytearray(pkt_len)
        if pkt_len >= 1:
            packet[0] = int(proto.get("report_id", 2)) & 0xFF
        if pkt_len >= 2:
            packet[1] = int(proto.get("command_id", 101)) & 0xFF
        if pkt_len >= 3:
            packet[2] = int(proto.get("sub_command", 0)) & 0xFF

        for offset in proto.get("color_byte_offsets", list(range(2, 37))):
            idx = int(offset)
            if 0 <= idx < pkt_len - 1:
                packet[idx] = color_byte

        if pkt_len >= 4:
            packet[-1] = int(proto.get("terminator", 240)) & 0xFF

        return packet

    def scan_and_apply(self, r: int, g: int, b: int) -> int:
        if not self._scanned_once:
            self.refresh_devices()

        if not self._cached_interfaces:
            return 0

        packet = self._build_packet(r, g, b)
        active_count = 0
        still_valid = []

        for d in self._cached_interfaces:
            dev = hid.device()
            try:
                dev.open_path(d["path"])
                res = dev.send_feature_report(packet)
                if res > 0:
                    active_count += 1
                    still_valid.append(d)
            except OSError as exc:
                logger.info(
                    f"Virpil HID write failed (device disconnected?) -> "
                    f"PID={hex(d['product_id'])} ({exc})"
                )
            finally:
                try:
                    dev.close()
                except Exception:
                    pass

        self._cached_interfaces = still_valid
        return active_count

    def shutdown(self) -> None:
        self.scan_and_apply(0, 0, 0)
