from dlt.sources.rest_api import rest_api_source


def _inject(fields: dict):
    return lambda item, meta=None: {**fields, **item}


def build(source_cfg: dict):
    raw_resources = source_cfg.get("resources", [])
    resources = [
        {k: v for k, v in res.items() if k != "add_fields"} for res in raw_resources
    ]

    source = rest_api_source({**source_cfg, "resources": resources})

    for res in raw_resources:
        if fields := res.get("add_fields"):
            source.resources[res["name"]].add_map(_inject(fields))
    return source
