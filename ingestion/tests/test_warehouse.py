import pytest

from ingestion.warehouse import WarehouseError, read_dataset, write_dataset


def test_write_dataset_without_credentials_is_a_warehouse_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    with pytest.raises(WarehouseError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        write_dataset("holidays_load", "holidays", [])


def test_read_dataset_without_credentials_is_a_warehouse_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DESTINATION__POSTGRES__CREDENTIALS", raising=False)
    with pytest.raises(WarehouseError, match="DESTINATION__POSTGRES__CREDENTIALS"):
        read_dataset("holidays_load", "holidays")
