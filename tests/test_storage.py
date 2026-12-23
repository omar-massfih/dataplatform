from pathlib import Path

from ingest import storage


def test_open_file_url_reads_and_writes(tmp_path: Path) -> None:
    fs, root = storage.open(tmp_path.as_uri())
    key = f"{root.rstrip('/')}/hello.txt"
    with fs.open(key, "w") as handle:
        handle.write("ok")
    assert (tmp_path / "hello.txt").read_text(encoding="utf-8") == "ok"
    with fs.open(key, "r") as handle:
        assert handle.read() == "ok"
