# Oasis Discovery

A small offline tool that takes the exports of several Oasis kits, checks they follow one shared format, lines them up in time, and looks (carefully) for relationships between kits. Result: a list of **exploratory signals** and draft pre-registrations to confirm on new data.

**Stage: research prototype. All example data is SYNTHETIC. Nothing here is a finding about any real farm.**

## What it does, in farm words
1. `validator.py` – every kit writes the same first columns (site, plot/tank/bin, time, kit and version, quality flag). A file that does not fit is rejected, with the row and reason.
2. `merger.py` – good files go into one DuckDB file; the merged table lines each reading up with the latest reading of the other kits on the same plot (default: within 30 min before).
3. `miner.py` – for each pair of readings from different kits and several time lags, it measures how they move together plot by plot, then checks the pattern holds across plots, applies a false-alarm correction (Benjamini-Hochberg) and a minimum strength (|rho| >= 0.3), and tests prediction on plots held out of training.
4. `hypothesis_writer.py` – writes a draft plan for a confirmation test on new data.

## Raw logger files
The plant-signal loggers write `utc_ms` plus readings. `oasis_discovery.envelope.wrap_log(raw, out, site_id=..., entity_id=..., kit_slug=...)` adds the shared columns.

## Run
```
pip install -e .[dev]
python examples/generate_synthetic.py examples/data
pytest -q
```

## Limits
- Readings flagged anything but `OK` are left out.
- A link found here may run the other way or come from a shared cause (for example weather); lag 0 hides the direction.
- One site cannot separate a relationship from that site's conditions; the scan warns each time.
- `schema/kit_registry.json` lists all 39 kits on oasisagritech.org; five of them (status `planned`) have no repository yet. Metric names for kits not yet built or not yet checked against real exports (`columns_verified: false`) are PROPOSED.
- A hypothesis file committed to git is not an independent registration. Register on OSF before collecting confirmation data.

MIT licence. Author: Hicham Haddad (ORCID 0009-0006-3958-1190), Oasis Agritech.

## Cite
Haddad H. (2026). Oasis Discovery v0.1.0 [Software]. Oasis Agritech. https://doi.org/10.5281/zenodo.24876734

## Use of AI

Much of this repository (code, designs and documentation) was produced with generative AI tools, including Anthropic's Claude, OpenAI Codex and Google Gemini, under the direction of the author. Check anything here before you rely on it. See [AI-USE.md](.github/AI-USE.md) and [how generative AI was used](https://oasisagritech.org/pricing/#ai).

The [`LICENSES/`](LICENSES/) folder and [`REUSE.toml`](REUSE.toml) record which licence covers each file, in the machine-readable [REUSE](https://reuse.software/) format. Security problems: see [SECURITY.md](.github/SECURITY.md). Contributions: see [CONTRIBUTING.md](.github/CONTRIBUTING.md).
