from pathlib import Path

import pandas as pd

from oasis_discovery.envelope import wrap_log
from oasis_discovery.validator import validate_export

SCHEMA = Path(__file__).resolve().parents[1] / "schema" / "oasis_envelope.schema.json"


def test_raw_logger_file_becomes_a_valid_export(tmp_path):
    raw = tmp_path / "raw.csv"
    raw.write_text("utc_ms,events,status\n1797206400000,3,OK\n1797206460000,0,RAIL\n", encoding="utf-8")
    out = tmp_path / "out.csv"
    assert wrap_log(raw, out, site_id="ORCHARD-1", entity_id="TREE-01", kit_slug="xylempop",
                    data_origin="SYNTHETIC") == 2
    report = validate_export(out, SCHEMA)
    assert report.valid, report.errors
    df = pd.read_csv(out)
    assert df["timestamp_utc"][0] == "2026-12-14T00:00:00Z"
    assert list(df["quality_flag"]) == ["OK", "CALIBRATION_CHECK"]
    assert list(df["events"]) == [3, 0]
