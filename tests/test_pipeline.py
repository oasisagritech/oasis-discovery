import sys
from pathlib import Path

import duckdb
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "examples"))
from generate_synthetic import generate  # noqa: E402
from oasis_discovery.hypothesis_writer import generate_pre_registration_markdown  # noqa: E402
from oasis_discovery.merger import build_farm_graph  # noqa: E402
from oasis_discovery.miner import benjamini_hochberg, run_discovery_scan  # noqa: E402
from oasis_discovery.validator import validate_export  # noqa: E402

SCHEMA = ROOT / "schema" / "oasis_envelope.schema.json"


@pytest.fixture(scope="module")
def farm(tmp_path_factory):
    d = tmp_path_factory.mktemp("farm")
    generate(d / "in")
    summary = build_farm_graph(d / "in", d / "farm.duckdb")
    return d, summary


def _write(tmp_path, df):
    p = tmp_path / "x.csv"
    df.to_csv(p, index=False)
    return p


def test_validator_accepts_synthetic(tmp_path):
    p = generate(tmp_path)[0]
    r = validate_export(p, SCHEMA)
    assert r.valid and r.row_count > 0 and any("SYNTHETIC" in w for w in r.warnings)


def test_validator_rejects_bad_rows(tmp_path):
    df = pd.read_csv(generate(tmp_path)[1]).head(3)
    df.loc[0, "kit_doi"] = "not-a-doi"
    df.loc[1, "kit_slug"] = "made-up-kit"
    df.loc[2, "timestamp_utc"] = "2026/03/01 10:00"
    r = validate_export(_write(tmp_path, df), SCHEMA)
    assert not r.valid
    text = " ".join(r.errors)
    assert "kit_doi" in text and "made-up-kit" in text and "timestamp_utc" in text


def test_validator_missing_column(tmp_path):
    df = pd.read_csv(generate(tmp_path)[1]).drop(columns=["quality_flag"])
    assert not validate_export(_write(tmp_path, df), SCHEMA).valid


def test_merger_tables_and_views(farm):
    d, s = farm
    assert set(s["kits"]) == {"pyroeye", "salinityeye", "wool-ridge"} and not s["rejected"]
    con = duckdb.connect(str(d / "farm.duckdb"), read_only=True)
    tables = {r[0] for r in con.execute("SHOW TABLES").fetchall()}
    assert {"kit_salinityeye", "kit_wool_ridge", "kit_index", "merged_multimodal"} <= tables
    assert con.execute("SELECT COUNT(*) FROM v_plot_timeline").fetchone()[0] == s["merged_rows"]
    assert con.execute("SELECT COUNT(*) FROM v_batch_lineage").fetchone()[0] == 3
    con.close()
    assert (d / "merged_multimodal_table.parquet").exists()


def test_merger_rejects_invalid_file(tmp_path):
    generate(tmp_path / "in")
    bad = tmp_path / "in" / "bad.csv"
    pd.read_csv(tmp_path / "in" / "wool_ridge_synthetic.csv").head(2).drop(columns=["site_id"]).to_csv(bad, index=False)
    s = build_farm_graph(tmp_path / "in", tmp_path / "f.duckdb")
    assert "bad.csv" in s["rejected"] and s["kits"] == ["pyroeye", "salinityeye", "wool-ridge"]


def test_bh_known_values():
    q = benjamini_hochberg([0.01, 0.04, 0.03, 0.005])
    assert q == pytest.approx([0.02, 0.04, 0.04, 0.02])


def test_miner_finds_planted_not_noise(farm):
    d, _ = farm
    res = run_discovery_scan(d / "farm.duckdb")
    sig = [c for c in res if c.significant]
    best = [c for c in sig if c.x_metric == "ec_25c_ms_cm" and c.y_metric == "marketable_kg_m3"]
    assert best and min(best, key=lambda c: c.mean_rho).lag_hours == 24
    assert all(c.mean_rho < 0 for c in best)
    assert not [c for c in sig if "water_temp_c" in (c.x_metric, c.y_metric)]
    assert all(c.data_origin == "SYNTHETIC" for c in res)
    assert any("Only one site" in w for w in best[0].warnings)


def test_miner_skips_flagged_rows(tmp_path):
    generate(tmp_path / "in")
    p = tmp_path / "in" / "salinityeye_synthetic.csv"
    df = pd.read_csv(p)
    df.loc[df.index[:50], "quality_flag"] = "DRIFT_WARN"
    df.to_csv(p, index=False)
    build_farm_graph(tmp_path / "in", tmp_path / "f.duckdb")
    res = run_discovery_scan(tmp_path / "f.duckdb")
    assert any("quality flag" in w for c in res for w in c.warnings)


def test_hypothesis_writer(farm, tmp_path):
    d, _ = farm
    c = [c for c in run_discovery_scan(d / "farm.duckdb") if c.significant][0]
    path = generate_pre_registration_markdown(c, "HYP-TEST", tmp_path)
    t = path.read_text(encoding="utf-8")
    assert "Hicham Haddad" in t and "SYNTHETIC_DEMO" in t and "not an independent registration" in t
