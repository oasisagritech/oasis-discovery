"""Check that an export file follows the Oasis envelope contract.

Plain words: every kit writes rows with the same first columns (site, plot, time,
kit name and version, quality flag). This checks a CSV/JSONL file has them, before
anything is merged.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd
try:
    from jsonschema import Draft202012Validator
except ImportError:  # older jsonschema: the schema only uses features shared with draft 7
    from jsonschema import Draft7Validator as Draft202012Validator

KIT_ROW_LIMIT_ERRORS = 50


@dataclass
class ValidationReport:
    valid: bool
    row_count: int
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _load_rows(file_path: Path) -> pd.DataFrame:
    if file_path.suffix.lower() == ".csv":
        return pd.read_csv(file_path, dtype=str, keep_default_na=False)
    if file_path.suffix.lower() in (".jsonl", ".ndjson"):
        return pd.read_json(file_path, lines=True, dtype=str)
    raise ValueError(f"Unsupported file type: {file_path.suffix} (use .csv or .jsonl)")


def validate_export(file_path, schema_path) -> ValidationReport:
    file_path, schema_path = Path(file_path), Path(schema_path)
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    registry_path = schema_path.parent / "kit_registry.json"
    registry = (
        json.loads(registry_path.read_text(encoding="utf-8")) if registry_path.exists() else None
    )
    try:
        df = _load_rows(file_path)
    except Exception as exc:  # unreadable file is a validation failure, not a crash
        return ValidationReport(False, 0, [f"Cannot read file: {exc}"])

    validator = Draft202012Validator(schema)
    errors: list[str] = []
    warnings: list[str] = []
    props = schema.get("properties", {})
    for i, row in enumerate(df.to_dict(orient="records"), start=1):
        rec = {}
        for k, v in row.items():
            if k not in props:
                continue
            if v == "" or v is None:
                # empty cell: null for nullable fields, otherwise left out so "required" catches it
                if "null" in _types(props[k]):
                    rec[k] = None
                continue
            rec[k] = v
        for err in validator.iter_errors(rec):
            if len(errors) < KIT_ROW_LIMIT_ERRORS:
                where = ".".join(str(p) for p in err.path) or "row"
                errors.append(f"row {i}: {where}: {err.message}")
    if len(errors) >= KIT_ROW_LIMIT_ERRORS:
        errors.append(f"(stopped listing after {KIT_ROW_LIMIT_ERRORS} errors)")

    if registry is not None and "kit_slug" in df.columns:
        known = {k["kit_slug"] for k in registry.get("kits", [])}
        for slug in sorted(set(df["kit_slug"]) - known):
            errors.append(f"kit_slug '{slug}' is not in kit_registry.json")
    if "data_origin" in df.columns and (df["data_origin"] == "SYNTHETIC").any():
        warnings.append("File contains SYNTHETIC rows: results are demonstrations, not findings.")
    if "quality_flag" in df.columns:
        bad = int((df["quality_flag"] != "OK").sum())
        if bad:
            warnings.append(f"{bad} row(s) carry a quality flag other than OK; the miner will skip them.")
    if "timestamp_utc" in df.columns and df["timestamp_utc"].is_monotonic_decreasing is False:
        pass  # order is not required
    return ValidationReport(not errors, len(df), errors, warnings)


def _types(prop: dict) -> list[str]:
    t = prop.get("type", [])
    return t if isinstance(t, list) else [t]
