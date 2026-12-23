from ingest.extract import extract
from ingest.load import load
from ingest.manifest import load_manifest
from ingest.transform import transform


def run(path: str) -> None:
    source = load_manifest(path)

    extract(source)
    load(source)
    transform(source)
