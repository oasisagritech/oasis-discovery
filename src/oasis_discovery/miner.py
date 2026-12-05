"""Look for cross-kit relationships in the farm graph, carefully.

Plain words: for every pair of readings from two different kits, check whether one
tracks the other some hours later, plot by plot. A relationship only counts if it shows
up across plots (not just within one plot's slow drift), survives the false-alarm
correction for the many pairs tested, and still predicts on plots the model never saw.
Anything that passes is an EXPLORATORY SIGNAL to be confirmed on new data, never a result.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import duckdb
import numpy as np
import pandas as pd
from scipy import stats
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import r2_score
from sklearn.model_selection import GroupKFold

ENVELOPE = {"site_id", "entity_id", "batch_id", "timestamp_utc", "kit_slug", "kit_version",
            "kit_doi", "quality_flag", "operator_id", "data_origin"}
LAGS_HOURS = [0, 6, 12, 24, 48, 72, 168]
MIN_ENTITIES = 4
CONTROL_COLUMNS = ("water_temp_c", "air_temp_c", "ambient_temp_c")


@dataclass
class CandidateDiscovery:
    x_kit: str
    x_metric: str
    y_kit: str
    y_metric: str
    lag_hours: int
    n_entities: int
    n_pairs: int
    mean_rho: float
    p_value: float
    q_value: float = float("nan")
    groupcv_r2: float = float("nan")
    significant: bool = False
    data_origin: str = "REAL"
    warnings: list[str] = field(default_factory=list)


def benjamini_hochberg(p: list[float]) -> list[float]:
    """Adjusted p-values (q-values), written out by hand so there is nothing hidden."""
    m = len(p)
    if m == 0:
        return []
    order = np.argsort(p)
    ranked = np.asarray(p, dtype=float)[order] * m / (np.arange(m) + 1)
    q = np.minimum.accumulate(ranked[::-1])[::-1]
    out = np.empty(m)
    out[order] = np.clip(q, 0, 1)
    return out.tolist()


def _partial_rank_corr(x, y, z):
    rx, ry, rz = (stats.rankdata(v) for v in (x, y, z))
    def resid(a, b):
        slope = np.cov(a, b)[0, 1] / (np.var(b, ddof=1) or 1.0)
        return a - slope * b
    ex, ey = resid(rx, rz), resid(ry, rz)
    if np.std(ex) == 0 or np.std(ey) == 0:
        return float("nan")
    return float(np.corrcoef(ex, ey)[0, 1])


def _load(con):
    idx = con.execute("SELECT kit_slug, table_name, metrics FROM kit_index").fetchdf()
    data, warnings = {}, []
    for _, r in idx.iterrows():
        df = con.execute(f"SELECT * FROM {r.table_name}").fetchdf()
        df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
        bad = int((df["quality_flag"] != "OK").sum())
        if bad:
            warnings.append(f"{r.kit_slug}: {bad} row(s) with a quality flag other than OK were left out.")
            df = df[df["quality_flag"] == "OK"]
        data[r.kit_slug] = df.sort_values("timestamp_utc")
    return data, warnings


def _lagged_pairs(xdf, ydf, xcol, ycol, lag_h, ctrl):
    """For each y row, the x reading `lag_h` hours earlier (nearest within a tolerance)."""
    tol = pd.Timedelta(minutes=30 if lag_h == 0 else 180)
    y = ydf[["site_id", "entity_id", "timestamp_utc", ycol]].dropna().copy()
    y["target_time"] = y["timestamp_utc"] - pd.Timedelta(hours=lag_h)
    xcols = ["site_id", "entity_id", "timestamp_utc", xcol] + ([ctrl] if ctrl else [])
    x = xdf[xcols].dropna().rename(columns={"timestamp_utc": "x_time"}).sort_values("x_time")
    m = pd.merge_asof(y.sort_values("target_time"), x, left_on="target_time", right_on="x_time",
                      by=["site_id", "entity_id"], tolerance=tol, direction="nearest")
    return m.dropna(subset=[xcol])


def run_discovery_scan(db_path, min_samples: int = 20, fdr_alpha: float = 0.05, min_abs_rho: float = 0.3) -> list[CandidateDiscovery]:
    con = duckdb.connect(str(db_path), read_only=True)
    data, load_warnings = _load(con)
    con.close()
    all_synth = {k: bool((d.get("data_origin", pd.Series(dtype=str)) == "SYNTHETIC").any()) for k, d in data.items()}
    results: list[CandidateDiscovery] = []
    pair_frames = {}
    for xk, xdf in data.items():
        xmetrics = [c for c in xdf.columns if c not in ENVELOPE and pd.api.types.is_numeric_dtype(xdf[c]) and xdf[c].notna().any()]
        for yk, ydf in data.items():
            if xk == yk:
                continue
            ymetrics = [c for c in ydf.columns if c not in ENVELOPE and pd.api.types.is_numeric_dtype(ydf[c]) and ydf[c].notna().any()]
            for xc in xmetrics:
                ctrl = next((c for c in CONTROL_COLUMNS if c in xdf.columns and c != xc and xdf[c].notna().any()), None)
                for yc in ymetrics:
                    for lag in LAGS_HOURS:
                        if lag == 0 and xk > yk:
                            continue  # at lag 0 the two directions are the same test
                        m = _lagged_pairs(xdf, ydf, xc, yc, lag, ctrl)
                        rhos, n_pairs = [], 0
                        for _, g in m.groupby(["site_id", "entity_id"]):
                            if len(g) < min_samples or g[xc].nunique() < 3 or g[yc].nunique() < 3:
                                continue
                            if ctrl and g[ctrl].nunique() >= 3:
                                r = _partial_rank_corr(g[xc].to_numpy(), g[yc].to_numpy(), g[ctrl].to_numpy())
                            else:
                                r = stats.spearmanr(g[xc], g[yc])[0]
                            if np.isfinite(r):
                                rhos.append(float(np.clip(r, -0.999, 0.999)))
                                n_pairs += len(g)
                        if len(rhos) < MIN_ENTITIES:
                            continue
                        z = np.arctanh(rhos)
                        p = float(stats.ttest_1samp(z, 0.0).pvalue)  # across plots, not across rows
                        if not np.isfinite(p):
                            continue
                        cand = CandidateDiscovery(xk, xc, yk, yc, lag, len(rhos), n_pairs,
                                                  float(np.tanh(z.mean())), p)
                        cand.data_origin = "SYNTHETIC" if all_synth.get(xk) or all_synth.get(yk) else "REAL"
                        results.append(cand)
                        pair_frames[(xk, xc, yk, yc, lag)] = (m, xc, yc, ctrl)
    qs = benjamini_hochberg([c.p_value for c in results])
    sites = {s for d in data.values() for s in d["site_id"].unique()}
    for c, q in zip(results, qs):
        c.q_value = q
        c.significant = q <= fdr_alpha and abs(c.mean_rho) >= min_abs_rho
        if q <= fdr_alpha and abs(c.mean_rho) < min_abs_rho:
            c.warnings.append(f"Statistically detectable but weak (|rho| < {min_abs_rho}): not carried forward.")
        c.warnings = list(load_warnings)
        if len(sites) < 2:
            c.warnings.append("Only one site: cannot separate this relationship from site-specific conditions.")
        if c.n_entities < 5:
            c.warnings.append("Fewer than 5 plots/entities: weak basis for any generalisation.")
        ctrl_used = pair_frames[(c.x_kit, c.x_metric, c.y_kit, c.y_metric, c.lag_hours)][3]
        if not ctrl_used:
            c.warnings.append("No ambient covariate (e.g. temperature) was available to control for.")
        if c.data_origin == "SYNTHETIC":
            c.warnings.append("SYNTHETIC data: demonstration only, not evidence about any real farm.")
    # Held-out-plot check only for the ones that passed the correction (keeps it cheap and honest).
    for c in results:
        if not c.significant:
            continue
        m, xc, yc, ctrl = pair_frames[(c.x_kit, c.x_metric, c.y_kit, c.y_metric, c.lag_hours)]
        cols = [xc] + ([ctrl] if ctrl else [])
        m = m.dropna(subset=cols + [yc])
        groups = (m["site_id"] + "|" + m["entity_id"]).to_numpy()
        if len(set(groups)) < 3:
            continue
        pred = np.full(len(m), np.nan)
        for tr, te in GroupKFold(n_splits=min(5, len(set(groups)))).split(m, groups=groups):
            rf = RandomForestRegressor(n_estimators=100, max_depth=4, random_state=0)
            rf.fit(m.iloc[tr][cols], m.iloc[tr][yc])
            pred[te] = rf.predict(m.iloc[te][cols])
        c.groupcv_r2 = float(r2_score(m[yc], pred))
        if c.groupcv_r2 <= 0:
            c.warnings.append("The relationship does not predict on plots held out of training (R² <= 0).")
    results.sort(key=lambda c: (c.q_value, -abs(c.mean_rho)))
    return results
