"""What a pipeline's `type:` selects.

One registry, not two: a type's spec and its builder are the same fact, and
splitting them let them disagree — a type present in one and missing from the
other raised a bare `KeyError` out of `config.parse` instead of a
`ConfigError`. Pairing them makes that unrepresentable.

`build` returns a `DltSource`, not a list of resources, because that is what
`dagster_dlt.dlt_assets` requires — and `pipeline.run()` accepts it just the
same, so Dagster and `run.py` construct work identically.

A module per type, so adding one is a new file plus a line here.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, NamedTuple

import dlt

from . import filesystem, rest_api


class SourceType(NamedTuple):
    """`spec` validates the `source:` block, `build` turns it into a source."""

    spec: Any
    build: Callable[[dict], dlt.sources.DltSource]


SOURCE_TYPES = {
    "rest_api": SourceType(spec=rest_api.Spec, build=rest_api.build),
    "filesystem_source": SourceType(spec=filesystem.Spec, build=filesystem.build),
}
