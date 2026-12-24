from ingestion.extract import extract
from ingestion.load import load
from ingestion.manifest import load_manifest
from ingestion.transform import transform


def run(path: str) -> None:
    source = load_manifest(path)

    extract(source)
    load(source)
    transform(source)
