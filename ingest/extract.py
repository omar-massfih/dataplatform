from ingest.bucket import open_bucket
from ingest.landing.writer import Writer
from ingest.manifest import Source


def extract(source: Source) -> None:
    writer = Writer(open_bucket(), source.name)

    for table, rows in source.records():
        writer.write(table, rows)
