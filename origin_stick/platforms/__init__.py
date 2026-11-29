from dataclasses import dataclass


@dataclass(frozen=True)
class Window:
    identity: int
    title: str
    rect: tuple[int, int, int, int]
