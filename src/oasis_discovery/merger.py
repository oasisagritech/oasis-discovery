"""Put every kit's validated export into one DuckDB file and build one merged table.

Plain words: each kit's readings stay in their own table. The merged table lines up,
for the same site and the same plot/tank/bin, each reading of the anchor kit with the
most recent reading of every other kit taken no more than `tolerance_minutes` before it.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import duckdb
import pandas as pd

from .validator import validate_export, _load_rows

ENVELOPE_COLS = [
    "site_id", "entity_id", "batch_id", "timestamp_utc", "kit_slug", "kit_version",
    "kit_doi", "quality_flag", "operator_id", "data_origin",
]


def _table_name(slug: str) -> str:
    return "kit_" + re.sub(r"[^a-z0-9]+", "_", slug.lower()).strip("_")


def _find_files(input_dir: Path) -> list[Path]:
    return sorted(p for p in input_dir.iterdir() if p.suffix.lower() in (".csv", ".jsonl", ".ndjson"))


def build_farm_graph(input_dir, db_path, tolerance_minutes: int = 30, anchor_kit: str | None = None,
                     schema_path=None) -> dict:
    """Validate and load all exports in input_dir. Returns a summary dict.

    Files that fail validation are NOT loaded; they are listed under "rejected".
    """
    input_dir, db_path = Path(input_dir), Path(db_path)
    schema_path = Path(schema_path) if schema_path else Path(__file__).resolve().parents[2] / "schema" / "oasis_envelope.schema.json"
    registry = json.loads((schema_path.parent / "kit_registry.json").read_text(encoding="utf-8"))
    metrics = {k["kit_slug"]: [m["column"] for m in k["core_metrics"]] for k in registry["kits"]}

    frames: dict[str, pd.DataFrame] = {}
    rejected: dict[str, list[str]] = {}
    for f in _find_files(input_dir):
        rep = validate_export(f, schema_path)
        if not rep.valid:
            rejected[f.name] = rep.errors
            continue
        df = _load_rows(f)
        df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
        for slug, part in df.groupby("kit_slug"):
            for c in part.columns:
                if c not in ENVELOPE_COLS:
                    part[c] = pd.to_numeric(part[c], errors="coerce")
            frames[slug] = pd.concat([frames[slug], part]) if slug in frames else part.copy()

    if db_path.exists():
        db_path.unlink()
    con = duckdb.connect(str(db_path))
    index_rows = []
    for slug, df in frames.items():
        df = df.sort_values("timestamp_utc").reset_index(drop=True)
        frames[slug] = df
        con.register("tmp_df", df)
        con.execute(f'CREATE TABLE {_table_name(slug)} AS SELECT * FROM tmp_df')
        con.unregister("tmp_df")
        index_rows.append({"kit_slug": slug, "table_name": _table_name(slug), "rows": len(df),
                           "metrics": ",".join(c for c in df.columns if c not in ENVELOPE_COLS)})
    idx = pd.DataFrame(index_rows, columns=["kit_slug", "table_name", "rows", "metrics"])
    con.register("tmp_idx", idx)
    con.execute("CREATE TABLE kit_index AS SELECT * FROM tmp_idx")

    merged = pd.DataFrame()
    if frames:
        anchor = anchor_kit if anchor_kit in frames else max(frames, key=lambda s: len(frames[s]))
        merged = frames[anchor].copy()
        prefix = anchor.replace("-", "_")
        merged = merged.rename(columns={c: f"{prefix}__{c}" for c in merged.columns
                                        if c not in ("site_id", "entity_id", "timestamp_utc")})
        merged = merged.sort_values("timestamp_utc")
        for slug, df in frames.items():
            if slug == anchor:
                continue
            p = slug.replace("-", "_")
            right = df.rename(columns={c: f"{p}__{c}" for c in df.columns
                                       if c not in ("site_id", "entity_id", "timestamp_utc")})
            right = right.sort_values("timestamp_utc")
            merged = pd.merge_asof(
                merged, right, on="timestamp_utc", by=["site_id", "entity_id"],
                tolerance=pd.Timedelta(minutes=tolerance_minutes), direction="backward")
        con.register("tmp_m", merged)
        con.execute("CREATE TABLE merged_multimodal AS SELECT * FROM tmp_m")
        con.execute("CREATE VIEW v_plot_timeline AS SELECT * FROM merged_multimodal ORDER BY site_id, entity_id, timestamp_utc")
        if any("batch_id" in df.columns for df in frames.values()):
            parts = []
            for slug, df in frames.items():
                parts.append(f"SELECT '{slug}' AS kit_slug, site_id, entity_id, batch_id, "
                             f"MIN(timestamp_utc) AS first_seen, MAX(timestamp_utc) AS last_seen, COUNT(*) AS n "
                             f"FROM {_table_name(slug)} WHERE batch_id IS NOT NULL AND batch_id <> '' "
                             f"GROUP BY site_id, entity_id, batch_id")
            con.execute("CREATE VIEW v_batch_lineage AS " + " UNION ALL ".join(parts))
        out = db_path.with_name("merged_multimodal_table")
        merged.to_csv(out.with_suffix(".csv"), index=False)
        merged.to_parquet(out.with_suffix(".parquet"), index=False)
    con.close()
    return {"kits": sorted(frames), "rows": {k: len(v) for k, v in frames.items()},
            "merged_rows": len(merged), "rejected": rejected, "tolerance_minutes": tolerance_minutes,
            "known_metrics": {k: metrics.get(k, []) for k in frames}}
