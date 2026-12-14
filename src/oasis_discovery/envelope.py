"""Turn a raw logger file into the shared Oasis export format.

Plain words: the plant-signal loggers write `utc_ms` and their readings. This adds the
columns every Oasis file starts with (which site, which tree, which kit) so the file can
be checked and merged with other kits.
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

ENVELOPE = ["site_id", "entity_id", "batch_id", "timestamp_utc", "kit_slug", "kit_version",
            "kit_doi", "quality_flag", "operator_id", "data_origin"]


def wrap_log(raw_csv, out_csv, *, site_id, entity_id, kit_slug, kit_version="0.1.0",
             kit_doi="pending", data_origin="REAL") -> int:
    """Write `out_csv` with envelope columns first. Returns the number of rows.

    Rows whose `status` column is present and not OK are flagged CALIBRATION_CHECK, so the
    miner leaves them out until someone has looked at them.
    """
    df = pd.read_csv(Path(raw_csv), dtype=str, keep_default_na=False)
    if "utc_ms" not in df.columns:
        raise ValueError("expected a utc_ms column (milliseconds since 1970, UTC)")
    stamps = pd.to_datetime(pd.to_numeric(df["utc_ms"]), unit="ms", utc=True)
    status = df["status"] if "status" in df.columns else pd.Series("OK", index=df.index)
    head = pd.DataFrame({
        "site_id": site_id, "entity_id": entity_id, "batch_id": "",
        "timestamp_utc": stamps.dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kit_slug": kit_slug, "kit_version": kit_version, "kit_doi": kit_doi,
        "quality_flag": status.str.upper().map(lambda s: "OK" if s == "OK" else "CALIBRATION_CHECK"),
        "operator_id": "", "data_origin": data_origin,
    }, index=df.index)
    body = df.drop(columns=[c for c in df.columns if c in ENVELOPE])
    pd.concat([head[ENVELOPE], body], axis=1).to_csv(out_csv, index=False)
    return len(df)
