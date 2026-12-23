from ingest.manifest import Source
from ingest.raw.writer import write_raw_file


def extract(source: Source) -> None:
    for table, rows in source.records():
        write_raw_file(source.name, table, rows)
