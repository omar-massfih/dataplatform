from ingest.bucket import open as open_bucket
from ingest.landing.writer import Writer
from ingest.manifest import Source


def land(source: Source) -> None:
    writer = Writer(open_bucket(), source.name)

    for table, rows in source.records():
        writer.write(table, rows)
