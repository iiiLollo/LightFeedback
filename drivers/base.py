from abc import ABC, abstractmethod
from typing import Callable


class JoystickDriver(ABC):
    name: str = "base_joystick"
    supported_vids: list[int] = []

    def refresh_devices(self) -> int:
        return 0

    @abstractmethod
    def scan_and_apply(self, r: int, g: int, b: int) -> int:
        pass

    @abstractmethod
    def shutdown(self, r: int = 0, g: int = 0, b: int = 0) -> None:
        pass


class GameDriver(ABC):
    name: str = "base_game"

    @abstractmethod
    def stream(
        self,
        on_frame: Callable[[dict, str, dict], None],
        on_connected: Callable[[str], None],
        on_waiting: Callable[[str], None],
        stop_event,
    ) -> None:
        pass
