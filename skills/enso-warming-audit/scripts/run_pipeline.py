#!/usr/bin/env python3
"""Run the reproducible ENSO-adjusted global warming audit."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import platform
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np


SKILL_DIR = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = Path(__file__).resolve().parents[3]

MONTHS = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
]
SEASON_TO_MONTH = {
    "DJF": 1,
    "JFM": 2,
    "FMA": 3,
    "MAM": 4,
    "AMJ": 5,
    "MJJ": 6,
    "JJA": 7,
    "JAS": 8,
    "ASO": 9,
    "SON": 10,
    "OND": 11,
    "NDJ": 12,
}
PERIODS = [
    {"id": "full", "label": "1980–2025", "start_year": 1980, "end_year": 2025},
    {"id": "early", "label": "1980–1999", "start_year": 1980, "end_year": 1999},
    {"id": "recent", "label": "2000–2025", "start_year": 2000, "end_year": 2025},
    {"id": "long_recent", "label": "1998–2025", "start_year": 1998, "end_year": 2025},
]


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def month_number(year: int, month: int) -> int:
    return year * 12 + month - 1


def shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    absolute = month_number(year, month) + delta
    return absolute // 12, absolute % 12 + 1


def parse_gistemp(path: Path) -> dict[tuple[int, int], float]:
    text = path.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    try:
        header_index = next(i for i, line in enumerate(lines) if line.lstrip().startswith("Year,"))
    except StopIteration as exc:
        raise ValueError("GISTEMP header starting with 'Year,' was not found") from exc

    reader = csv.DictReader(lines[header_index:], skipinitialspace=True)
    values: dict[tuple[int, int], float] = {}
    for row in reader:
        raw_year = (row.get("Year") or "").strip()
        if not raw_year.isdigit():
            continue
        year = int(raw_year)
        for month, month_label in enumerate(MONTHS, start=1):
            raw_value = (row.get(month_label) or "").strip()
            if not raw_value or "*" in raw_value:
                continue
            value = float(raw_value)
            if not math.isfinite(value) or not -5.0 <= value <= 5.0:
                raise ValueError(f"Implausible GISTEMP value {value!r} at {year}-{month:02d}")
            key = (year, month)
            if key in values:
                raise ValueError(f"Duplicate GISTEMP month {key}")
            values[key] = value
    if not values:
        raise ValueError("No usable GISTEMP observations were parsed")
    return values


def parse_oni(path: Path) -> dict[tuple[int, int], float]:
    text = path.read_text(encoding="utf-8-sig")
    values: dict[tuple[int, int], float] = {}
    for line_number, line in enumerate(text.splitlines(), start=1):
        bits = line.split()
        if len(bits) != 4:
            continue
        season, raw_year, _raw_total, raw_anomaly = bits
        if season not in SEASON_TO_MONTH:
            continue
        try:
            year = int(raw_year)
            anomaly = float(raw_anomaly)
        except ValueError as exc:
            raise ValueError(f"Could not parse ONI row {line_number}: {line!r}") from exc
        if not math.isfinite(anomaly) or not -8.0 <= anomaly <= 8.0:
            raise ValueError(f"Implausible ONI value {anomaly!r} on row {line_number}")
        key = (year, SEASON_TO_MONTH[season])
        if key in values:
            raise ValueError(f"Duplicate ONI center month {key}")
        values[key] = anomaly
    if not values:
        raise ValueError("No usable ONI observations were parsed")
    return values


def build_monthly_records(
    temperature: dict[tuple[int, int], float],
    oni: dict[tuple[int, int], float],
    start_year: int,
    end_year: int,
    max_lag: int = 12,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    missing_temperature: list[str] = []
    missing_oni: list[str] = []
    for year in range(start_year, end_year + 1):
        for month in range(1, 13):
            key = (year, month)
            if key not in temperature:
                missing_temperature.append(f"{year}-{month:02d}")
                continue
            lag_values: list[float | None] = []
            for lag in range(max_lag + 1):
                lag_year, lag_month = shift_month(year, month, -lag)
                lag_key = (lag_year, lag_month)
                if lag_key not in oni:
                    missing_oni.append(f"{year}-{month:02d} lag {lag}")
                    lag_values.append(None)
                else:
                    lag_values.append(oni[lag_key])
            records.append(
                {
                    "year": year,
                    "month": month,
                    "temperature": temperature[key],
                    "oni_same_month": oni.get(key),
                    "oni_lags": lag_values,
                }
            )

    expected_n = (end_year - start_year + 1) * 12
    if missing_temperature or missing_oni or len(records) != expected_n:
        parts = []
        if missing_temperature:
            parts.append(f"temperature missing for {missing_temperature[:6]}")
        if missing_oni:
            parts.append(f"ONI missing for {missing_oni[:6]}")
        raise ValueError(
            f"Incomplete analysis grid ({len(records)}/{expected_n}); " + "; ".join(parts)
        )
    return records


def pearson(x: Iterable[float], y: Iterable[float]) -> float:
    xa = np.asarray(list(x) if not isinstance(x, np.ndarray) else x, dtype=float)
    ya = np.asarray(list(y) if not isinstance(y, np.ndarray) else y, dtype=float)
    if len(xa) != len(ya) or len(xa) < 3:
        raise ValueError("Pearson correlation needs two equally sized arrays of length >= 3")
    if np.std(xa) == 0 or np.std(ya) == 0:
        return 0.0
    return float(np.corrcoef(xa, ya)[0, 1])


def period_records(
    records: list[dict[str, Any]], start_year: int, end_year: int
) -> list[dict[str, Any]]:
    selected = [r for r in records if start_year <= r["year"] <= end_year]
    expected_n = (end_year - start_year + 1) * 12
    if len(selected) != expected_n:
        raise ValueError(f"Expected {expected_n} rows for {start_year}-{end_year}, found {len(selected)}")
    return selected


def build_design(
    records: list[dict[str, Any]], lag: int, include_enso: bool
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    n = len(records)
    decimal_time = np.array(
        [r["year"] + (r["month"] - 1) / 12.0 for r in records], dtype=float
    )
    time_center = float(np.mean(decimal_time))
    centered_time = decimal_time - time_center
    months = np.array([r["month"] for r in records], dtype=int)
    columns = [
        np.ones(n, dtype=float),
        centered_time,
        *[(months == m).astype(float) for m in range(2, 13)],
    ]
    if include_enso:
        oni_lagged = np.array([r["oni_lags"][lag] for r in records], dtype=float)
        columns.append(oni_lagged)
    else:
        oni_lagged = np.empty(0, dtype=float)
    X = np.column_stack(columns)
    y = np.array([r["temperature"] for r in records], dtype=float)
    context = {
        "time_center": time_center,
        "decimal_time": decimal_time,
        "oni_lagged": oni_lagged,
    }
    return y, X, context


def ols_hac(y: np.ndarray, X: np.ndarray, bandwidth: int = 12) -> dict[str, Any]:
    n, k = X.shape
    if n <= k:
        raise ValueError(f"Not enough observations ({n}) for {k} parameters")
    xtx = X.T @ X
    if np.linalg.matrix_rank(xtx) != k:
        raise ValueError("Design matrix is rank deficient")
    xtx_inv = np.linalg.inv(xtx)
    beta = xtx_inv @ X.T @ y
    fitted = X @ beta
    residuals = y - fitted

    # Bartlett-kernel Newey-West covariance with finite-sample correction.
    scores = X * residuals[:, None]
    meat = scores.T @ scores
    for ell in range(1, bandwidth + 1):
        weight = 1.0 - ell / (bandwidth + 1.0)
        left = scores[ell:]
        right = scores[:-ell]
        gamma = left.T @ right
        meat += weight * (gamma + gamma.T)
    meat *= n / (n - k)
    covariance = xtx_inv @ meat @ xtx_inv
    standard_errors = np.sqrt(np.diag(covariance))
    if not np.all(np.isfinite(covariance)) or not np.all(np.isfinite(standard_errors)):
        raise ValueError("Non-finite HAC covariance")
    if not np.all(standard_errors > 0):
        raise ValueError("HAC covariance has a non-positive diagonal")
    return {
        "beta": beta,
        "covariance": covariance,
        "standard_errors": standard_errors,
        "fitted": fitted,
        "residuals": residuals,
        "n": n,
        "k": k,
    }


def ols_point(y: np.ndarray, X: np.ndarray) -> np.ndarray:
    beta, *_ = np.linalg.lstsq(X, y, rcond=None)
    return beta


def fit_statistics(y: np.ndarray, fitted: np.ndarray, k: int) -> dict[str, float]:
    residuals = y - fitted
    sse = float(residuals @ residuals)
    tss = float(np.sum((y - np.mean(y)) ** 2))
    n = len(y)
    r2 = 1.0 - sse / tss
    adjusted_r2 = 1.0 - (1.0 - r2) * (n - 1) / (n - k)
    rmse = math.sqrt(sse / n)
    mae = float(np.mean(np.abs(residuals)))
    aic = n * math.log(sse / n) + 2 * k
    return {
        "r2": r2,
        "adjusted_r2": adjusted_r2,
        "rmse": rmse,
        "mae": mae,
        "aic": aic,
        "sse": sse,
    }


def ci95(estimate: float, standard_error: float) -> tuple[float, float]:
    return estimate - 1.96 * standard_error, estimate + 1.96 * standard_error


def fit_period(
    records: list[dict[str, Any]],
    start_year: int,
    end_year: int,
    lag: int,
    bandwidth: int = 12,
) -> dict[str, Any]:
    selected = period_records(records, start_year, end_year)
    y, X_base, context_base = build_design(selected, lag, include_enso=False)
    _y2, X_enso, context_enso = build_design(selected, lag, include_enso=True)
    base = ols_hac(y, X_base, bandwidth=bandwidth)
    enso = ols_hac(y, X_enso, bandwidth=bandwidth)
    base_stats = fit_statistics(y, base["fitted"], X_base.shape[1])
    enso_stats = fit_statistics(y, enso["fitted"], X_enso.shape[1])

    baseline_slope_decade = float(base["beta"][1] * 10.0)
    adjusted_slope_decade = float(enso["beta"][1] * 10.0)
    adjusted_se_decade = float(enso["standard_errors"][1] * 10.0)
    adjusted_ci_low, adjusted_ci_high = ci95(adjusted_slope_decade, adjusted_se_decade)
    enso_coefficient = float(enso["beta"][-1])
    enso_ci_low, enso_ci_high = ci95(
        enso_coefficient, float(enso["standard_errors"][-1])
    )
    lagged_oni = context_enso["oni_lagged"]
    lag_correlation = pearson(lagged_oni, y)
    residual = enso["residuals"]
    n = len(residual)
    dw = float(np.sum(np.diff(residual) ** 2) / np.sum(residual**2))

    return {
        "start_year": start_year,
        "end_year": end_year,
        "n": n,
        "lag_months": lag,
        "hac_bandwidth": bandwidth,
        "baseline_slope_c_per_decade": baseline_slope_decade,
        "baseline_slope_ci_low": ci95(
            baseline_slope_decade, float(base["standard_errors"][1] * 10.0)
        )[0],
        "baseline_slope_ci_high": ci95(
            baseline_slope_decade, float(base["standard_errors"][1] * 10.0)
        )[1],
        "adjusted_slope_c_per_decade": adjusted_slope_decade,
        "adjusted_slope_ci_low": adjusted_ci_low,
        "adjusted_slope_ci_high": adjusted_ci_high,
        "enso_coefficient_c_per_c": enso_coefficient,
        "enso_ci_low": enso_ci_low,
        "enso_ci_high": enso_ci_high,
        "lag_correlation": lag_correlation,
        "r2_baseline": base_stats["r2"],
        "r2_enso": enso_stats["r2"],
        "delta_r2": enso_stats["r2"] - base_stats["r2"],
        "adjusted_r2_baseline": base_stats["adjusted_r2"],
        "adjusted_r2_enso": enso_stats["adjusted_r2"],
        "rmse_baseline": base_stats["rmse"],
        "rmse_enso": enso_stats["rmse"],
        "aic_baseline": base_stats["aic"],
        "aic_enso": enso_stats["aic"],
        "delta_aic": enso_stats["aic"] - base_stats["aic"],
        "durbin_watson_enso": dw,
        "time_center": context_enso["time_center"],
        "_base": base,
        "_enso": enso,
        "_y": y,
        "_context_base": context_base,
        "_context_enso": context_enso,
    }


def lag_scan(records: list[dict[str, Any]], max_lag: int = 12) -> list[dict[str, float]]:
    y = np.array([r["temperature"] for r in records], dtype=float)
    rows = []
    for lag in range(max_lag + 1):
        x = np.array([r["oni_lags"][lag] for r in records], dtype=float)
        rows.append({"lag_months": lag, "correlation": pearson(x, y)})
    return rows


def cross_validation(
    records: list[dict[str, Any]], start_year: int, end_year: int, lag: int, folds: int = 10
) -> dict[str, Any]:
    selected = period_records(records, start_year, end_year)
    y, X_base, _ = build_design(selected, lag, include_enso=False)
    _y, X_enso, _ = build_design(selected, lag, include_enso=True)
    n = len(y)
    residual_base = np.empty(n, dtype=float)
    residual_enso = np.empty(n, dtype=float)
    for fold in range(folds):
        test_start = fold * n // folds
        test_end = (fold + 1) * n // folds
        test = np.arange(test_start, test_end)
        train_mask = np.ones(n, dtype=bool)
        train_mask[test] = False
        train = np.flatnonzero(train_mask)
        beta_base = ols_point(y[train], X_base[train])
        beta_enso = ols_point(y[train], X_enso[train])
        residual_base[test] = y[test] - X_base[test] @ beta_base
        residual_enso[test] = y[test] - X_enso[test] @ beta_enso
    return {
        "method": f"{folds} contiguous time blocks; pooled held-out residuals",
        "folds": folds,
        "n_predictions": n,
        "baseline_rmse": float(np.sqrt(np.mean(residual_base**2))),
        "enso_rmse": float(np.sqrt(np.mean(residual_enso**2))),
        "baseline_mae": float(np.mean(np.abs(residual_base))),
        "enso_mae": float(np.mean(np.abs(residual_enso))),
    }


def temporal_holdout(
    records: list[dict[str, Any]],
    train_start: int = 1980,
    train_end: int = 2010,
    test_start: int = 2011,
    test_end: int = 2025,
    lag: int = 3,
) -> dict[str, Any]:
    train_records = period_records(records, train_start, train_end)
    test_records = period_records(records, test_start, test_end)
    y_train, Xb_train, _ = build_design(train_records, lag, include_enso=False)
    _yt, Xe_train, _ = build_design(train_records, lag, include_enso=True)
    y_test, Xb_test, _ = build_design(test_records, lag, include_enso=False)
    _y2, Xe_test, _ = build_design(test_records, lag, include_enso=True)
    base_beta = ols_point(y_train, Xb_train)
    enso_beta = ols_point(y_train, Xe_train)
    base_residual = y_test - Xb_test @ base_beta
    enso_residual = y_test - Xe_test @ enso_beta

    def metrics(residual: np.ndarray) -> dict[str, float]:
        return {
            "rmse": float(np.sqrt(np.mean(residual**2))),
            "mae": float(np.mean(np.abs(residual))),
            "bias": float(np.mean(residual)),
        }

    return {
        "train": f"{train_start}-{train_end}",
        "test": f"{test_start}-{test_end}",
        "n_train": len(train_records),
        "n_test": len(test_records),
        "baseline": metrics(base_residual),
        "enso": metrics(enso_residual),
    }


def write_csv(path: Path, fieldnames: list[str], rows: Iterable[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
    )


def rounded_record(result: dict[str, Any], keys: list[str] | None = None, digits: int = 8) -> dict[str, Any]:
    chosen = keys or [k for k in result if not k.startswith("_")]
    return {
        key: round(float(result[key]), digits) if isinstance(result[key], (float, np.floating)) else result[key]
        for key in chosen
    }


def build_outputs(
    records: list[dict[str, Any]],
    results_dir: Path,
    processed_dir: Path,
    site_data_dir: Path,
    input_dir: Path,
    args: argparse.Namespace,
) -> dict[str, Any]:
    generated_at = utc_now()
    start_year, end_year = args.start_year, args.end_year
    scan = lag_scan(records, max_lag=args.max_lag)
    main_scan_row = max(scan, key=lambda row: row["correlation"])
    main_lag = int(main_scan_row["lag_months"])
    main = fit_period(records, start_year, end_year, main_lag, bandwidth=args.hac_bandwidth)
    cv = cross_validation(records, start_year, end_year, main_lag, folds=10)
    holdout = temporal_holdout(records, lag=main_lag)

    # Detail for the processed monthly table and validation figures.
    monthly_detail: list[dict[str, Any]] = []
    beta = main["_enso"]["beta"]
    gamma = float(beta[-1])
    mean_lagged_oni = float(np.mean(main["_context_enso"]["oni_lagged"]))
    for index, record in enumerate(records):
        lagged_oni = float(record["oni_lags"][main_lag])
        contribution = gamma * (lagged_oni - mean_lagged_oni)
        monthly_detail.append(
            {
                "year": record["year"],
                "month": record["month"],
                "date": f"{record['year']}-{record['month']:02d}",
                "temperature_c": record["temperature"],
                "oni_same_month_c": record["oni_same_month"],
                "oni_lagged_c": lagged_oni,
                "enso_contribution_c": contribution,
                "adjusted_temperature_c": record["temperature"] - contribution,
                "baseline_fitted_c": float(main["_base"]["fitted"][index]),
                "enso_fitted_c": float(main["_enso"]["fitted"][index]),
                "baseline_residual_c": float(main["_base"]["residuals"][index]),
                "enso_residual_c": float(main["_enso"]["residuals"][index]),
            }
        )

    annual_detail: list[dict[str, Any]] = []
    for year in range(start_year, end_year + 1):
        rows = [row for row in monthly_detail if row["year"] == year]
        observed = float(np.mean([row["temperature_c"] for row in rows]))
        adjustment = float(np.mean([row["enso_contribution_c"] for row in rows]))
        lagged = float(np.mean([row["oni_lagged_c"] for row in rows]))
        annual_detail.append(
            {
                "year": year,
                "observed_c": observed,
                "enso_contribution_c": adjustment,
                "adjusted_c": observed - adjustment,
                "oni_lagged_mean_c": lagged,
                "n_months": len(rows),
            }
        )

    robustness: list[dict[str, Any]] = []
    robustness_specs = [
        ("period", "full_1980_2025", 1980, 2025, main_lag, args.hac_bandwidth),
        ("period", "early_1980_1999", 1980, 1999, main_lag, args.hac_bandwidth),
        ("period", "strong_enso_1998_2025", 1998, 2025, main_lag, args.hac_bandwidth),
        ("period", "recent_2000_2025", 2000, 2025, main_lag, args.hac_bandwidth),
        *[
            ("lag", f"lag_{lag}_months", start_year, end_year, lag, args.hac_bandwidth)
            for lag in range(0, 7)
        ],
        *[
            ("hac_bandwidth", f"hac_{bandwidth}_months", start_year, end_year, main_lag, bandwidth)
            for bandwidth in (6, 12, 18)
        ],
    ]
    for kind, name, p_start, p_end, lag, bandwidth in robustness_specs:
        fitted = fit_period(records, p_start, p_end, lag, bandwidth=bandwidth)
        row = rounded_record(fitted)
        row["analysis_type"] = kind
        row["analysis"] = name
        robustness.append(row)

    scenario_grid: list[dict[str, Any]] = []
    for period in PERIODS:
        for lag in range(0, 7):
            fitted = fit_period(
                records,
                period["start_year"],
                period["end_year"],
                lag,
                bandwidth=args.hac_bandwidth,
            )
            row = rounded_record(fitted)
            row["period_id"] = period["id"]
            scenario_grid.append(row)

    source_manifest_path = input_dir / "source_manifest.json"
    source_manifest = (
        json.loads(source_manifest_path.read_text(encoding="utf-8"))
        if source_manifest_path.exists()
        else {"sources": []}
    )
    input_files = [
        {
            "path": str((input_dir / name).relative_to(REPOSITORY_ROOT)).replace("\\", "/")
            if (input_dir / name).is_relative_to(REPOSITORY_ROOT)
            else str(input_dir / name),
            "bytes": (input_dir / name).stat().st_size,
            "sha256": sha256_file(input_dir / name),
        }
        for name in ("gistemp.csv", "oni.txt")
    ]

    main_public = rounded_record(main)
    summary = {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "title": "ENSO-adjusted global surface warming audit",
        "window": {"start_year": start_year, "end_year": end_year, "n_months": len(records)},
        "parameters": {
            "lag_scan_max": args.max_lag,
            "lag_selection": "maximum positive Pearson correlation on the full reference window",
            "selected_lag_months": main_lag,
            "main_hac_bandwidth_months": args.hac_bandwidth,
            "onset_convention": "temperature at t paired with ONI centered at t - lag",
        },
        "input_integrity": {
            "n_files": len(input_files),
            "n_unique_months": len({(r["year"], r["month"]) for r in records}),
            "temperature_range_c": [
                round(min(r["temperature"] for r in records), 4),
                round(max(r["temperature"] for r in records), 4),
            ],
            "oni_range_c": [
                round(min(r["oni_same_month"] for r in records), 4),
                round(max(r["oni_same_month"] for r in records), 4),
            ],
        },
        "main_model": main_public,
        "validation": {
            "blocked_cross_validation": cv,
            "temporal_holdout": holdout,
        },
        "sensitivity": {
            "rows": len(robustness),
            "all_adjusted_slopes_positive": all(
                row["adjusted_slope_c_per_decade"] > 0 for row in robustness
            ),
            "adjusted_slope_range_c_per_decade": [
                min(row["adjusted_slope_c_per_decade"] for row in robustness),
                max(row["adjusted_slope_c_per_decade"] for row in robustness),
            ],
        },
    }

    gate_rows: list[tuple[str, bool, str]] = []
    gate_rows.append(
        (
            "Complete monthly analysis grid",
            len(records) == (end_year - start_year + 1) * 12
            and len({(r["year"], r["month"]) for r in records}) == len(records)
            and all(r["temperature"] is not None for r in records)
            and all(all(v is not None for v in r["oni_lags"]) for r in records),
            f"{len(records)} unique complete months in {start_year}-{end_year}",
        )
    )
    gate_rows.append(
        (
            "Positive finite HAC covariance",
            bool(np.all(np.diag(main["_enso"]["covariance"]) > 0))
            and bool(np.all(np.isfinite(main["_enso"]["covariance"]))),
            f"n={main['n']}, parameters={main['_enso']['k']}, bandwidth={main['hac_bandwidth']}",
        )
    )
    gate_rows.append(
        (
            "Positive lagged ENSO association",
            main["enso_coefficient_c_per_c"] > 0 and main["enso_ci_low"] > 0,
            f"gamma={main['enso_coefficient_c_per_c']:.4f} °C/°C, 95% CI "
            f"[{main['enso_ci_low']:.4f}, {main['enso_ci_high']:.4f}]",
        )
    )
    gate_rows.append(
        (
            "Positive adjusted warming trend",
            main["adjusted_slope_c_per_decade"] > 0 and main["adjusted_slope_ci_low"] > 0,
            f"slope={main['adjusted_slope_c_per_decade']:.4f} °C/decade, 95% CI "
            f"[{main['adjusted_slope_ci_low']:.4f}, {main['adjusted_slope_ci_high']:.4f}]",
        )
    )
    gate_rows.append(
        (
            "Explained variance gain at least 0.02",
            main["delta_r2"] >= 0.02,
            f"R² {main['r2_baseline']:.4f} → {main['r2_enso']:.4f}; delta={main['delta_r2']:.4f}",
        )
    )
    gate_rows.append(
        (
            "Blocked cross-validation RMSE improves",
            cv["enso_rmse"] < cv["baseline_rmse"],
            f"{cv['baseline_rmse']:.5f} → {cv['enso_rmse']:.5f} °C",
        )
    )
    gate_rows.append(
        (
            "Temporal holdout RMSE improves",
            holdout["enso"]["rmse"] < holdout["baseline"]["rmse"],
            f"{holdout['baseline']['rmse']:.5f} → {holdout['enso']['rmse']:.5f} °C",
        )
    )
    gate_rows.append(
        (
            "Adjusted slope positive in every sensitivity model",
            all(row["adjusted_slope_c_per_decade"] > 0 for row in robustness),
            f"range {summary['sensitivity']['adjusted_slope_range_c_per_decade'][0]:.4f}–"
            f"{summary['sensitivity']['adjusted_slope_range_c_per_decade'][1]:.4f} °C/decade",
        )
    )

    # Serialization with allow_nan=False supplies the final finite-output gate.
    serialized_payloads = [summary]
    try:
        for payload in serialized_payloads:
            json.dumps(payload, allow_nan=False)
        finite_ok = True
        finite_detail = "strict JSON serialization accepted every numeric field"
    except (TypeError, ValueError) as exc:
        finite_ok = False
        finite_detail = str(exc)
    gate_rows.append(("Finite output values", finite_ok, finite_detail))

    failed = [row for row in gate_rows if not row[1]]
    validation_lines = [
        "ENSO-adjusted global warming audit — validation record",
        f"generated_at_utc: {generated_at}",
        f"window: {start_year}-{end_year}; n={len(records)}",
        f"selected_lag_months: {main_lag}",
        "",
    ]
    validation_lines.extend(
        f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}"
        for name, passed, detail in gate_rows
    )
    validation_lines.append("")
    validation_lines.append(f"OVERALL: {'PASS' if not failed else 'FAIL'} ({len(gate_rows) - len(failed)}/{len(gate_rows)} gates)")

    results_dir.mkdir(parents=True, exist_ok=True)
    processed_dir.mkdir(parents=True, exist_ok=True)
    site_data_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "validation.log").write_text("\n".join(validation_lines) + "\n", encoding="utf-8")
    if failed:
        raise RuntimeError(
            "Quality gates failed: " + "; ".join(name for name, passed, _ in failed if not passed)
        )

    write_json(results_dir / "summary.json", summary)
    write_csv(
        results_dir / "lag_scan.csv",
        ["lag_months", "correlation"],
        [{**row, "correlation": f"{row['correlation']:.8f}"} for row in scan],
    )
    write_csv(
        results_dir / "robustness.csv",
        [
            "analysis_type",
            "analysis",
            "start_year",
            "end_year",
            "n",
            "lag_months",
            "hac_bandwidth",
            "baseline_slope_c_per_decade",
            "baseline_slope_ci_low",
            "baseline_slope_ci_high",
            "adjusted_slope_c_per_decade",
            "adjusted_slope_ci_low",
            "adjusted_slope_ci_high",
            "enso_coefficient_c_per_c",
            "enso_ci_low",
            "enso_ci_high",
            "lag_correlation",
            "r2_baseline",
            "r2_enso",
            "delta_r2",
            "rmse_baseline",
            "rmse_enso",
            "delta_aic",
            "durbin_watson_enso",
        ],
        robustness,
    )
    write_csv(
        results_dir / "annual.csv",
        [
            "year",
            "observed_c",
            "enso_contribution_c",
            "adjusted_c",
            "oni_lagged_mean_c",
            "n_months",
        ],
        [
            {
                **row,
                "observed_c": f"{row['observed_c']:.6f}",
                "enso_contribution_c": f"{row['enso_contribution_c']:.6f}",
                "adjusted_c": f"{row['adjusted_c']:.6f}",
                "oni_lagged_mean_c": f"{row['oni_lagged_mean_c']:.6f}",
            }
            for row in annual_detail
        ],
    )

    monthly_fields = [
        "year",
        "month",
        "date",
        "temperature_c",
        "oni_same_month_c",
        f"oni_lag{main_lag}_c",
        "enso_contribution_c",
        "adjusted_temperature_c",
        "baseline_fitted_c",
        "enso_fitted_c",
        "baseline_residual_c",
        "enso_residual_c",
    ]
    monthly_rows = []
    for row in monthly_detail:
        rendered = dict(row)
        rendered[f"oni_lag{main_lag}_c"] = rendered.pop("oni_lagged_c")
        for key, value in list(rendered.items()):
            if isinstance(value, float):
                rendered[key] = f"{value:.6f}"
        monthly_rows.append(rendered)
    write_csv(processed_dir / "enso_monthly.csv", monthly_fields, monthly_rows)
    shutil.copyfile(processed_dir / "enso_monthly.csv", site_data_dir / "enso_monthly.csv")

    site_payload = {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "parameters": summary["parameters"],
        "window": summary["window"],
        "main_model": main_public,
        "periods": PERIODS,
        "scenario_grid": scenario_grid,
        "lag_scan": scan,
        "robustness": robustness,
        "validation": summary["validation"],
        "sensitivity": summary["sensitivity"],
        "monthly": [
            {
                "y": r["year"],
                "m": r["month"],
                "t": round(r["temperature"], 5),
                "oni": [round(v, 5) for v in r["oni_lags"]],
            }
            for r in records
        ],
        "sources": [
            {
                "kind": "method",
                "title": "Global temperature evolution 1979–2010",
                "authors": "Grant Foster; Stefan Rahmstorf",
                "year": 2011,
                "venue": "Environmental Research Letters 6(4), 044022",
                "url": "https://doi.org/10.1088/1748-9326/6/4/044022",
            },
            {
                "kind": "data",
                "title": "GISTEMP v4 Land-Ocean Temperature Index",
                "authors": "NASA Goddard Institute for Space Studies",
                "url": "https://data.giss.nasa.gov/gistemp/",
                "snapshot_url": "https://data.giss.nasa.gov/gistemp/tabledata_v4/GLB.Ts+dSST.csv",
            },
            {
                "kind": "data",
                "title": "Oceanic Niño Index (ONI)",
                "authors": "NOAA Climate Prediction Center",
                "url": "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/ensostuff/ONI_change.shtml",
                "snapshot_url": "https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt",
            },
            {
                "kind": "dataset",
                "title": "ERSSTv5",
                "authors": "Boyin Huang et al.",
                "year": 2017,
                "venue": "Journal of Climate 30, 8179–8205",
                "url": "https://doi.org/10.1175/JCLI-D-16-0836.1",
            },
            {
                "kind": "dataset",
                "title": "GISTEMP uncertainty model",
                "authors": "Nathan J. L. Lenssen et al.",
                "year": 2019,
                "venue": "JGR: Atmospheres 124, 6307–6326",
                "url": "https://doi.org/10.1029/2018JD029522",
            },
        ],
        "raw_source_manifest": source_manifest,
    }
    write_json(site_data_dir / "analysis.json", site_payload)

    output_files: list[dict[str, Any]] = []
    relative_outputs = [
        results_dir / "summary.json",
        results_dir / "annual.csv",
        results_dir / "lag_scan.csv",
        results_dir / "robustness.csv",
        results_dir / "validation.log",
        processed_dir / "enso_monthly.csv",
        site_data_dir / "analysis.json",
        site_data_dir / "enso_monthly.csv",
    ]
    for path in relative_outputs:
        output_files.append(
            {
                "path": str(path.relative_to(REPOSITORY_ROOT)).replace("\\", "/")
                if path.is_relative_to(REPOSITORY_ROOT)
                else str(path),
                "bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
        )
    manifest = {
        "schema_version": 1,
        "generated_at_utc": generated_at,
        "command": " ".join([Path(sys.executable).name, *sys.argv]),
        "runtime": {
            "python": platform.python_version(),
            "numpy": np.__version__,
            "platform": platform.platform(),
        },
        "parameters": {
            "start_year": start_year,
            "end_year": end_year,
            "max_lag": args.max_lag,
            "hac_bandwidth": args.hac_bandwidth,
            "selected_lag": main_lag,
        },
        "inputs": input_files,
        "outputs": output_files,
        "quality_gates": [
            {"name": name, "passed": bool(passed), "detail": detail}
            for name, passed, detail in gate_rows
        ],
    }
    write_json(results_dir / "run_manifest.json", manifest)
    return {
        "summary": summary,
        "manifest": manifest,
        "validation": validation_lines,
        "site_payload": site_payload,
    }


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=REPOSITORY_ROOT / "data" / "raw")
    parser.add_argument("--results-dir", type=Path, default=REPOSITORY_ROOT / "results")
    parser.add_argument(
        "--processed-dir", type=Path, default=REPOSITORY_ROOT / "data" / "processed"
    )
    parser.add_argument(
        "--site-data-dir", type=Path, default=REPOSITORY_ROOT / "docs" / "data"
    )
    parser.add_argument("--start-year", type=int, default=1980)
    parser.add_argument("--end-year", type=int, default=2025)
    parser.add_argument("--max-lag", type=int, default=12)
    parser.add_argument("--hac-bandwidth", type=int, default=12)
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = parse_args(argv)
    input_dir = args.input_dir.resolve()
    results_dir = args.results_dir.resolve()
    processed_dir = args.processed_dir.resolve()
    site_data_dir = args.site_data_dir.resolve()

    gistemp_path = input_dir / "gistemp.csv"
    oni_path = input_dir / "oni.txt"
    if not gistemp_path.exists() or not oni_path.exists():
        raise FileNotFoundError(
            f"Raw inputs not found in {input_dir}. Run fetch_sources.py first."
        )

    temperature = parse_gistemp(gistemp_path)
    oni = parse_oni(oni_path)
    records = build_monthly_records(
        temperature,
        oni,
        start_year=args.start_year,
        end_year=args.end_year,
        max_lag=args.max_lag,
    )
    outputs = build_outputs(
        records=records,
        results_dir=results_dir,
        processed_dir=processed_dir,
        site_data_dir=site_data_dir,
        input_dir=input_dir,
        args=args,
    )
    main_model = outputs["summary"]["main_model"]
    print("\n".join(outputs["validation"]))
    print()
    print(
        f"Adjusted warming slope: {main_model['adjusted_slope_c_per_decade']:.4f} °C/decade "
        f"(95% HAC CI {main_model['adjusted_slope_ci_low']:.4f} to "
        f"{main_model['adjusted_slope_ci_high']:.4f})"
    )
    print(
        f"Lagged ONI coefficient: {main_model['enso_coefficient_c_per_c']:.4f} °C per °C "
        f"(95% HAC CI {main_model['enso_ci_low']:.4f} to {main_model['enso_ci_high']:.4f})"
    )
    print(
        f"R²: {main_model['r2_baseline']:.4f} → {main_model['r2_enso']:.4f}; "
        f"selected lag: {main_model['lag_months']} months"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
