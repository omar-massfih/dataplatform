from collections.abc import Iterator
from typing import Protocol


class Source(Protocol):
    name: str

    def records(self) -> Iterator[tuple[str, list[dict]]]: ...

    def key(self, table: str) -> list[str]: ...
