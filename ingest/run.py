from ingest.extract import extract
from ingest.landing.land import land
from ingest.load import load
from ingest.manifest import load_manifest


def run(path: str) -> None:
    source = load_manifest(path)

    land(source)
    extract(source)
    load(source)
