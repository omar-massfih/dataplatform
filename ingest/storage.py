from typing import Any

import fsspec


def open(url: str) -> tuple[Any, str]:
    return fsspec.core.url_to_fs(url)
