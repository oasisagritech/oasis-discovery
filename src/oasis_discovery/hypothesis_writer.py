"""Turn a candidate into a pre-registration draft (a Markdown file).

The draft is a starting point for a NEW confirmatory test on NEW data. A file in git
carries a commit date, but that is not an independent registration: register the plan
on OSF (or similar) before collecting the confirmation data.
"""
from __future__ import annotations

import math
from pathlib import Path

from scipy import stats

from .miner import CandidateDiscovery

PI_LINE = "Principal Investigator: Hicham Haddad (ORCID 0009-0006-3958-1190), Oasis Agritech"


def _cohort2_n(rho: float, alpha: float = 0.05, power: float = 0.8, shrink: float = 0.5) -> int:
    """Plots needed in the confirmation cohort, assuming the true effect is half what was seen."""
    r = abs(rho) * shrink
    if r < 0.05:
        return 0
    z = math.atanh(r)
    n = ((stats.norm.ppf(1 - alpha / 2) + stats.norm.ppf(power)) / z) ** 2 + 3
    return int(math.ceil(n))


def generate_pre_registration_markdown(candidate: CandidateDiscovery, hyp_id: str, out_dir) -> Path:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    c = candidate
    synthetic = c.data_origin == "SYNTHETIC"
    status = "SYNTHETIC_DEMO (no real data; example only)" if synthetic else "EXPLORATORY_SIGNAL (unconfirmed)"
    n2 = _cohort2_n(c.mean_rho)
    direction = "lower" if c.mean_rho < 0 else "higher"
    lines = [
        f"# {hyp_id}: {c.x_kit}.{c.x_metric} -> {c.y_kit}.{c.y_metric}",
        "",
        PI_LINE,
        f"Status: **{status}**",
        "",
        "## What was seen",
        f"- Higher `{c.x_metric}` ({c.x_kit}) went with {direction} `{c.y_metric}` ({c.y_kit}) "
        f"when `{c.x_metric}` was measured {c.lag_hours} h earlier.",
        f"- Mean within-plot Spearman rho {c.mean_rho:.2f} across {c.n_entities} plots ({c.n_pairs} paired readings); "
        f"corrected q = {c.q_value:.3g}.",
        "- Cross-validated R² on held-out plots: "
        + ("not computed" if math.isnan(c.groupcv_r2) else f"{c.groupcv_r2:.2f}") + ".",
        "- Direction is NOT established: a link seen here can run the other way or come from a shared cause.",
        "",
        "## Confirmation hypothesis (to be tested on new data)",
        f"`{c.y_metric}` is {direction} when `{c.x_metric}` measured {c.lag_hours} h earlier is higher, "
        f"in a new cohort of plots, with the same sign as above.",
        "",
        "## Planned confirmation cohort",
        f"- New plots needed: about {n2 if n2 else 'not estimable'} (80% power, alpha 0.05, assuming the true effect is half the one seen).",
        "- At least 2 sites; record an ambient covariate (temperature) at every reading.",
        "- Same kit versions, same analysis code, quality-flagged rows excluded.",
        "",
        "## Warnings from the scan",
    ] + [f"- {w}" for w in c.warnings] + [
        "",
        "## Before you rely on this",
        "Register this plan on OSF before collecting the confirmation data. The date of this file in git is not an independent registration.",
        "",
    ]
    path = out / f"{hyp_id}.md"
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
