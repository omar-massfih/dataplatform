from collections.abc import Iterator
from typing import Protocol


class Source(Protocol):
    name: str

    def records_by_table(self) -> Iterator[tuple[str, list[dict]]]: ...

    def primary_key(self, table: str) -> list[str]: ...
