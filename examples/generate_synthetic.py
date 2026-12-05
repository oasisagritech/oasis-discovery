"""Make three SYNTHETIC export files for demonstrating the pipeline.

Everything here is invented. One relationship is planted on purpose (salinity of the
root zone 24 h earlier lowers marketable potato yield per m3 of water) so the tests can
check the miner finds it; water temperature is pure noise so the tests can check it does not.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

SITE = "EG-SADAT-01"
PLOTS = [f"PLOT-{i:02d}" for i in range(1, 7)]


def _base(slug, version, ts, entity, batch=None):
    return {"site_id": SITE, "entity_id": entity, "batch_id": batch or "", "timestamp_utc": ts,
            "kit_slug": slug, "kit_version": version, "kit_doi": "pending", "quality_flag": "OK",
            "operator_id": "synthetic", "data_origin": "SYNTHETIC"}


def generate(out_dir, seed: int = 7) -> list[Path]:
    rng = np.random.default_rng(seed)
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    start = pd.Timestamp("2026-03-01T00:00:00Z")
    sal, wool, char = [], [], []
    for pi, plot in enumerate(PLOTS):
        plot_ec = 2.0 + 0.4 * pi + rng.normal(0, 0.2)
        ecs = {}
        for h in range(0, 24 * 21, 6):
            t = start + pd.Timedelta(hours=h)
            ec = plot_ec + 0.8 * np.sin(h / 48) + rng.normal(0, 0.25)
            ecs[t] = ec
            row = _base("salinityeye", "0.1.0", t.strftime("%Y-%m-%dT%H:%M:%SZ"), plot)
            row.update(ec_25c_ms_cm=round(ec, 3), water_temp_c=round(22 + rng.normal(0, 2), 2))
            sal.append(row)
        for d in range(1, 21):
            t = start + pd.Timedelta(days=d, hours=12)
            ec_prev = ecs[t - pd.Timedelta(hours=24)]
            y = 5.0 - 0.6 * ec_prev + rng.normal(0, 0.15)
            row = _base("wool-ridge", "0.2.0", t.strftime("%Y-%m-%dT%H:%M:%SZ"), plot)
            row.update(marketable_kg_m3=round(y, 3))
            wool.append(row)
    for b in range(1, 4):
        for k in range(10):
            t = start + pd.Timedelta(days=b * 5, minutes=10 * k)
            row = _base("pyroeye", "0.1.0", t.strftime("%Y-%m-%dT%H:%M:%SZ"), f"KILN-{b}", f"CHAR-2026-0{b}")
            row.update(core_temp_c=round(300 + 40 * k + rng.normal(0, 5), 1))
            char.append(row)
    paths = []
    for name, rows in (("salinityeye_synthetic.csv", sal), ("wool_ridge_synthetic.csv", wool),
                       ("pyroeye_synthetic.csv", char)):
        p = out / name
        pd.DataFrame(rows).to_csv(p, index=False)
        paths.append(p)
    return paths


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else str(Path(__file__).parent / "data")
    for p in generate(target):
        print("wrote", p)
