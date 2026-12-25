from extract import extract
from load import load
from manifest import load_manifest
from sources import open_source
from transform import transform


def run(path: str) -> None:
    manifest = load_manifest(path)
    source = open_source(manifest)

    extract(source)
    load(source)
    transform(source)
