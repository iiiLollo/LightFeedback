from abc import ABC, abstractmethod
from typing import Callable


class JoystickDriver(ABC):
    name: str = "base_joystick"

    @abstractmethod
    def scan_and_apply(self, r: int, g: int, b: int) -> int:
        pass

    @abstractmethod
    def shutdown(self) -> None:
        pass


class GameDriver(ABC):
    name: str = "base_game"

    @abstractmethod
    def stream(
        self,
        on_frame: Callable[[dict, str], None],
        on_connected: Callable[[str], None],
        on_waiting: Callable[[str], None],
        stop_event,
    ) -> None:
        pass

