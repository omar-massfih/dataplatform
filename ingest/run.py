from ingest.extract import run as extract
from ingest.landing.run import run as land
from ingest.manifest import load


def run(path: str) -> None:
    source = load(path)

    land(source)
    extract(source)
