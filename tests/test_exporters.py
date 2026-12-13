import csv
import json
from datetime import date
from pathlib import Path

import pytest
from conftest import rec

from llm_spend.domain import Directory
from llm_spend.exporters import CsvExporter, JsonExporter, exporter_for


def test_exporter_chosen_by_extension():
    assert isinstance(exporter_for(Path("a.CSV")), CsvExporter)
    assert isinstance(exporter_for(Path("a.json")), JsonExporter)
    with pytest.raises(ValueError):
        exporter_for(Path("a.xlsx"))


def test_csv_and_json_keep_exact_amounts_sorted(tmp_path):
    records = [rec(date(2026, 1, 2), "0.30"), rec(date(2026, 1, 1), "1.10")]
    CsvExporter().export(records, tmp_path / "out.csv")
    JsonExporter().export(records, tmp_path / "out.json")

    rows = list(csv.DictReader((tmp_path / "out.csv").open(encoding="utf-8")))
    assert [(r["day"], r["usd"]) for r in rows] == [("2026-01-01", "1.10"), ("2026-01-02", "0.30")]
    data = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))
    assert data[0]["usd"] == "1.10"


def test_export_includes_project_and_key_names(tmp_path):
    records = [rec(date(2026, 1, 1), "1", project="proj_a", key="key_1")]
    CsvExporter().export(records, tmp_path / "out.csv", Directory({"proj_a": "Alpha"}, {"key_1": "prod"}))
    [row] = list(csv.DictReader((tmp_path / "out.csv").open(encoding="utf-8")))
    assert (row["project_id"], row["project"], row["api_key"]) == ("proj_a", "Alpha", "prod")
