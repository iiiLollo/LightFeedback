import logging
import time
import grpc
from drivers.base import GameDriver
from drivers.sc_4x import _decode_proto_fields, _get_by_path, _MISSING

logger = logging.getLogger("LightFeedback")


class StarCitizen5xDriver(GameDriver):
    name = "sc_5x"

    def __init__(self, config: dict, profile: dict):
        self.config = config
        self.profile = profile if profile and "mappings" in profile else {}

    def normalize(self, decoded: dict) -> dict:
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

    def _get_metadata(self) -> list[tuple[str, str]]:
        passphrase = str(self.config.get("grpc_passphrase", "")).strip()
        if not passphrase:
            return []
        return [("authorization", f"Bearer {passphrase}")]

    def _stream_rpc(self, channel: grpc.Channel, rpc_path: str, on_frame, on_connected, stop_event):
        stub = channel.unary_stream(
            rpc_path,
            request_serializer=lambda msg: msg,
            response_deserializer=lambda raw: raw,
        )
        metadata = self._get_metadata()
        announced = False

        for raw_response in stub(b"", metadata=metadata):
            if stop_event.is_set():
                break
            if not announced:
                on_connected(self.config.get("grpc_target", "localhost:2942"))
                announced = True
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
            channel = grpc.insecure_channel(target)
            try:
                grpc.channel_ready_future(channel).result(timeout=1.5)
            except Exception:
                try:
                    channel.close()
                except Exception:
                    pass
                on_waiting("DISCONNECTED")
                if stop_event.wait(1.0):
                    break
                continue

            connected_ok = False
            for rpc_path in rpc_paths:
                if stop_event.is_set():
                    break
                try:
                    self._stream_rpc(channel, rpc_path, on_frame, on_connected, stop_event)
                    connected_ok = True
                    break
                except grpc.RpcError as exc:
                    code = exc.code()
                    if code == grpc.StatusCode.UNIMPLEMENTED:
                        continue
                    now = time.time()
                    if now - last_wait_log > 15 or code in (
                        grpc.StatusCode.UNAUTHENTICATED,
                        grpc.StatusCode.UNAVAILABLE,
                    ):
                        on_waiting(code.name)
                        last_wait_log = now
                    break
                except Exception as exc:
                    logger.error(f"SC 5.x telemetry error on {rpc_path}: {exc}")
                    break

            try:
                channel.close()
            except Exception:
                pass

            if not connected_ok and not stop_event.is_set():
                if stop_event.wait(1.2):
                    break
