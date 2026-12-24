from extract import extract
from load import load
from manifest import load_manifest
from transform import transform


def run(path: str) -> None:
    source = load_manifest(path)

    extract(source)
    load(source)
    transform(source)
