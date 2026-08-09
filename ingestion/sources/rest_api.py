"""Pulling from an HTTP API — what bronze is built on.

Thin on purpose: dlt owns both halves. `RESTAPIConfig` is its TypedDict for
the `source:` block, and `rest_api_source` turns that block into a
`DltSource`, so the whole `source:` block a pipeline declares is dlt's own
config, named exactly as dlt names it.
"""

from __future__ import annotations

from dlt.sources.rest_api import rest_api_source
from dlt.sources.rest_api.typing import RESTAPIConfig

Spec = RESTAPIConfig
build = rest_api_source
