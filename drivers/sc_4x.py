import logging
import struct
import time
import grpc
from drivers.base import GameDriver

logger = logging.getLogger("LightFeedback")

_MISSING = object()

FALLBACK_PROFILE = {
    "profile_name": "Star Citizen 4.x (Built-in)",
    "rpc_paths": [
        "/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream",
        "/sc.game.telemetry.v1.GameTelemetryService/StreamTelemetry",
    ],
    "mappings": {
        "in_vehicle": {"path": "f3", "op": "exists"},
        "gear_state": {"path": "f3.f2.f8.f1.f2", "cases": {"2": "moving", "3": "down"}, "default": "up"},
        "master_mode": {"path": "f3.f2.f7.f4", "cases": {"2": "NAV", "1": "SCM"}, "default": "SCM"},
        "weapons_shields": {"path": "f3.f2.f7.f6", "cases": {"1": "offline", "2": "active"}, "default": "active"},
        "quantum_spool": {"path": "f3.f2.f7.f7", "cases": {"4": "spooled"}, "default": "idle"},
    },
}


def _read_varint(buf: bytes, pos: int) -> tuple[int, int]:
    val = 0
    shift = 0
    while pos < len(buf):
        b = buf[pos]
        pos += 1
        val |= (b & 0x7F) << shift
        if not (b & 0x80):
            return val, pos
        shift += 7
    raise ValueError("Truncated varint")


def _decode_proto_fields(buf: bytes, depth: int = 0) -> dict:
    if depth > 8:
        return {}
    pos = 0
    out = {}
    while pos < len(buf):
        tag, pos = _read_varint(buf, pos)
        field_num = tag >> 3
        wire_type = tag & 0x07
        if field_num == 0:
            raise ValueError("Invalid field 0")

        key = f"f{field_num}"
        if wire_type == 0:
            val, pos = _read_varint(buf, pos)
        elif wire_type == 1:
            if pos + 8 > len(buf):
                raise ValueError("Truncated 64-bit")
            val = round(struct.unpack("<d", buf[pos : pos + 8])[0], 4)
            pos += 8
        elif wire_type == 2:
            length, pos = _read_varint(buf, pos)
            if pos + length > len(buf):
                raise ValueError("Truncated length-delimited")
            chunk = buf[pos : pos + length]
            pos += length
            if length == 0:
                val = ""
            else:
                try:
                    val = _decode_proto_fields(chunk, depth + 1)
                except Exception:
                    try:
                        text = chunk.decode("utf-8")
                        if all(32 <= ord(c) <= 126 or c in "\r\n\t" for c in text):
                            val = text
                        else:
                            val = list(chunk[:16])
                    except Exception:
                        val = list(chunk[:16])
        elif wire_type == 5:
            if pos + 4 > len(buf):
                raise ValueError("Truncated 32-bit")
            val = round(struct.unpack("<f", buf[pos : pos + 4])[0], 4)
            pos += 4
        else:
            raise ValueError(f"Unsupported wire type {wire_type}")

        if key in out:
            if isinstance(out[key], list):
                out[key].append(val)
            else:
                out[key] = [out[key], val]
        else:
            out[key] = val

    return out


def _get_by_path(data: dict, path: str):
    cur = data
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except Exception:
                return _MISSING
        else:
            return _MISSING
    return cur


class StarCitizen4xDriver(GameDriver):
    name = "sc_4x"

    def __init__(self, config: dict, profile: dict):
        self.config = config
        self.profile = profile if profile and "mappings" in profile else FALLBACK_PROFILE.copy()

    def normalize(self, decoded: dict) -> dict:
        """Applies profiles/sc_4x.json mappings to produce standard semantic state."""
        mappings = self.profile.get("mappings", {})
        state = {}

        for key, rule in mappings.items():
            raw_val = _get_by_path(decoded, rule.get("path", ""))
            if rule.get("op") == "exists":
                state[key] = raw_val is not _MISSING and raw_val is not None
            elif "cases" in rule:
                if raw_val is _MISSING:
                    state[key] = rule.get("default")
                else:
                    state[key] = rule["cases"].get(str(raw_val), rule.get("default"))
            else:
                state[key] = rule.get("default") if raw_val is _MISSING else raw_val

        return state

    def _stream_rpc(self, channel: grpc.Channel, rpc_path: str, on_frame, on_connected, stop_event):
        stub = channel.unary_stream(
            rpc_path,
            request_serializer=lambda msg: msg,
            response_deserializer=lambda raw: raw,
        )

        # Wait until gRPC channel socket actually connects to localhost:2942
        grpc.channel_ready_future(channel).result(timeout=2.0)
        on_connected(rpc_path)

        for raw_response in stub(b""):
            if stop_event.is_set():
                break

            try:
                decoded = _decode_proto_fields(raw_response)
            except Exception:
                decoded = {}

            normalized = self.normalize(decoded)
            on_frame(normalized, raw_response.hex(), decoded)

    def stream(self, on_frame, on_connected, on_waiting, stop_event) -> None:
        last_wait_log = 0.0
        rpc_paths = self.profile.get(
            "rpc_paths",
            ["/sc.game.telemetry.v1.GameTelemetryService/TelemetryStream"],
        )

        while not stop_event.is_set():
            target = self.config.get("grpc_target", "localhost:2942")
            connected = False

            for rpc_path in rpc_paths:
                if stop_event.is_set():
                    break
                channel = grpc.insecure_channel(target)
                try:
                    self._stream_rpc(channel, rpc_path, on_frame, on_connected, stop_event)
                    connected = True
                    break
                except grpc.FutureTimeoutError:
                    now = time.time()
                    if now - last_wait_log > 30:
                        on_waiting("CONNECT_TIMEOUT")
                        last_wait_log = now
                    break
                except grpc.RpcError as exc:
                    if exc.code() == grpc.StatusCode.UNIMPLEMENTED:
                        continue
                    now = time.time()
                    if now - last_wait_log > 30:
                        on_waiting(exc.code().name)
                        last_wait_log = now
                    break
                except Exception as exc:
                    logger.error(f"SC 4.x telemetry error on {rpc_path}: {exc}")
                    break
                finally:
                    try:
                        channel.close()
                    except Exception:
                        pass

            if not connected and not stop_event.is_set():
                on_waiting("DISCONNECTED")
                if stop_event.wait(1.0):
                    break
