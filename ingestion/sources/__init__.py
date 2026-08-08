"""What a pipeline's `type:` selects.

One registry, not two: a type's spec and its builder are the same fact, and
splitting them let them disagree — a type present in one and missing from the
other raised a bare `KeyError` out of `config.parse` instead of a
`ConfigError`. Pairing them makes that unrepresentable.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple

from dlt.sources.rest_api import rest_api_resources
from dlt.sources.rest_api.typing import RESTAPIConfig


class SourceType(NamedTuple):
    """`spec` validates the `source:` block, `build` turns it into resources."""

    spec: Any
    build: Callable[[dict], Any]


SOURCE_TYPES = {
    "rest_api": SourceType(spec=RESTAPIConfig, build=rest_api_resources),
}
