---
name: enso-warming-audit
description: Quantify how ENSO relates to monthly global surface-temperature anomalies and whether the estimated warming trend persists after ENSO adjustment using NASA GISTEMP and NOAA ONI snapshots. Use for reproducible ENSO-adjusted warming audits and regeneration of the accompanying evidence pack.
---

# ENSO-adjusted warming audit

## Purpose

Separate the short-term global-temperature footprint of the El Niño–Southern Oscillation (ENSO) from the multi-decade warming signal in monthly observations. The workflow follows the adjustment logic of Foster and Rahmstorf (2011): model a seasonal cycle and time trend, add a lagged ENSO index, and compare the baseline and adjusted estimates with uncertainty and sensitivity checks.

The result is an **observational association**, not a causal attribution. Never describe the ENSO-adjusted slope as the human-caused trend; it is the trend remaining after a linear adjustment for one natural mode.

## Inputs

Accept two unmodified snapshots:

- `gistemp.csv`: NASA GISTEMP v4 land–ocean monthly global temperature anomalies. Skip the title line, read the `Year` column and `Jan`–`Dec`, and parse values in °C relative to 1951–1980. Ignore `***` and incomplete future months.
- `oni.txt`: NOAA CPC Oceanic Niño Index, one fixed-width row per three-month season (`SEAS YR TOTAL ANOM`). Map `DJF` through `NDJ` to the center calendar month from January through December; use `ANOM` as the ONI value in °C.

Use complete calendar years only. The reference analysis window is 1980–2025.

Read [references/method-notes.md](references/method-notes.md) for the equations, lag convention, inference choices, and interpretation boundaries.

## Workflow

1. **Audit and parse the snapshots.**
   - Record file size and SHA-256 in the run manifest.
   - Reject duplicate `(year, month)` pairs, non-finite values, missing months in the selected window, and values outside broad plausibility bounds (temperature ±5 °C; ONI ±8 °C).
   - Align temperature at month `t` to ONI at month `t - lag`; positive lags mean ENSO leads temperature.

2. **Scan ENSO lead times.**
   - For lags 0–12 months, compute Pearson correlation between temperature and lagged ONI over the complete analysis window.
   - Select the lag with the largest positive correlation as the main lag. Report the full scan so the selection is transparent.

3. **Fit the two-level model.**
   - Baseline: monthly temperature regressed on an intercept, centered decimal time, and 11 month indicators.
   - ENSO model: baseline plus ONI at the selected lag.
   - Use ordinary least squares for point estimates and a Newey–West/Bartlett HAC covariance with 12 monthly lags for 95% confidence intervals. Center the time variable before reporting the intercept; express slopes as °C per decade.
   - Report the warming slope in both models, ENSO coefficient and interval, R², adjusted R², residual RMSE, and AIC difference.

4. **Stress-test the result.**
   - Compare baseline and ENSO RMSE using 10 contiguous time-block cross-validation folds and a 1980–2010 → 2011–2025 temporal holdout.
   - Re-estimate the adjusted slope for lags 0–6 and for 1980–1999, 1998–2025, 2000–2025, and full-window models with HAC bandwidths 6, 12, and 18.
   - Inspect residual serial correlation with the Durbin–Watson statistic; do not claim that ENSO removes all serial dependence.

5. **Generate evidence outputs.**
   - Run `scripts/run_pipeline.py` from any working directory. Defaults resolve relative to the repository root.
   - Write tidy monthly and annual CSV files, machine-readable JSON results, a plain-text validation log, the run manifest, and browser-ready JSON/CSV in `docs/data/`.
   - Preserve raw input snapshots. Regenerate outputs from checked-in raw files whenever code or documentation changes.

## Quality gates

Treat any failed gate as an error and stop before labeling results publishable:

- Reference window has exactly 552 unique monthly records (46 complete years), with no missing temperature or aligned ONI values.
- The HAC covariance has positive finite diagonal entries.
- On the reference full window, the ENSO coefficient is positive and its 95% interval excludes zero.
- The ENSO-adjusted warming slope is positive, its 95% interval excludes zero, and model R² improves by at least 0.02 over the seasonal-plus-trend baseline.
- Lag-selected model RMSE is lower than baseline RMSE in both time-block cross-validation and the temporal holdout.
- The adjusted slope stays positive in every reported sensitivity model.
- No generated CSV or JSON contains `NaN`, `Infinity`, or missing required keys.

## Outputs

Expected repository layout after a run:

```text
data/raw/                         unmodified NASA and NOAA snapshots + source manifest
data/processed/enso_monthly.csv   aligned monthly analysis table
results/summary.json              primary estimates and diagnostics
results/annual.csv                observed, ENSO contribution, and adjusted annual means
results/lag_scan.csv              correlation by ENSO lead time
results/robustness.csv            period, lag, and HAC-bandwidth sensitivity
results/validation.log            gate results and run metadata
results/run_manifest.json         inputs, hashes, parameters, and outputs
docs/data/analysis.json           compact browser-ready data and precomputed scenario grid
docs/data/enso_monthly.csv        downloadable copy of the analysis table
```

## Commands

Refresh source snapshots only when the task requires current data:

```powershell
python skills/enso-warming-audit/scripts/fetch_sources.py --output-dir data/raw
```

Run the workflow on the checked-in snapshots:

```powershell
python skills/enso-warming-audit/scripts/run_pipeline.py
```

Run integrity checks:

```powershell
python -m unittest discover -s tests -v
```

In the final interpretation, lead with the adjusted slope, the lagged ENSO coefficient, and the improvement in explained variance; state the window and HAC interval with each estimate. Mention that linear ENSO adjustment does not remove volcanic, solar, aerosol, or autocorrelated variability.
