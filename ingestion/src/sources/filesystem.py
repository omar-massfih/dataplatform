from collections.abc import Iterator

import gcsfs
from dlt.sources.filesystem import filesystem, read_csv


class FilesystemSource:
    def __init__(
        self,
        name: str,
        bucket_url: str,
        file_glob: str,
        table_name: str,
        primary_key: list[str],
    ) -> None:
        self.name = name
        self._bucket_url = bucket_url
        self._file_glob = file_glob
        self._table_name = table_name
        self._keys = {table_name: primary_key}

    def records_by_table(self) -> Iterator[tuple[str, list[dict]]]:
        if self._bucket_url.startswith("gs://") or self._bucket_url.startswith("gcs://"):
            files = filesystem(
                bucket_url=self._bucket_url,
                file_glob=self._file_glob,
                credentials=gcsfs.GCSFileSystem(token="anon"),
            )
            rows = files | read_csv(keep_default_na=False)
        else:
            files = filesystem(bucket_url=self._bucket_url, file_glob=self._file_glob)
            rows = files | read_csv(keep_default_na=False)
        records = list(rows)
        yield self._table_name, records

    def primary_key(self, table: str) -> list[str]:
        return list(self._keys[table])
