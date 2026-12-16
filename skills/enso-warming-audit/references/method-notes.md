# Method notes

## Index alignment

NOAA writes ONI as overlapping three-month means. For example, `DJF 2024` covers December 2023 through February 2024 and is centered on January 2024. The pipeline maps seasons to center months so every monthly temperature at calendar month `t` can be paired with the ONI centered at `t - lag`.

## Main model

For monthly observation `t`, let `T_t` be the GISTEMP anomaly, `x_t` be decimal time in years centered within the selected window, and `M_t` be month-of-year indicators (February through December, with January as reference).

Baseline:

```text
T_t = alpha + beta * x_t + season(M_t) + epsilon_t
```

ENSO-adjusted model:

```text
T_t = alpha + beta * x_t + season(M_t) + gamma * ONI_(t-lag) + epsilon_t
```

`beta` is the warming slope (converted to °C per decade). `gamma` is the average temperature difference associated with a 1 °C change in lagged ONI after the linear trend and monthly means are held fixed.

The displayed ENSO-adjusted monthly series is:

```text
T_adjusted,t = T_t - gamma * (ONI_(t-lag) - mean(ONI_lagged))
```

Centering the ONI term leaves the sample-mean temperature unchanged. The annual ENSO contribution is the annual mean of `gamma * (ONI - mean ONI)`.

## Uncertainty

Monthly climate residuals remain serially correlated. The pipeline therefore uses a Bartlett-kernel Newey–West covariance:

```text
V = (X'X)^-1 S (X'X)^-1
S = sum_t (X_t X_t' e_t^2)
    + sum_l w_l sum_t (X_t X_(t-l)' e_t e_(t-l) + transpose)
w_l = 1 - l / (L + 1)
```

The main bandwidth is `L = 12` months with a finite-sample factor `n / (n - k)`. Slopes use °C per decade; intervals use 1.96 standard errors. The pipeline also reports HAC bandwidths 6 and 18.

## Model selection and validation

The ENSO lead time is chosen by the maximum positive correlation across lags 0–12 in the full window. This makes the main lag transparent but does not account for selection uncertainty; the lag sensitivity table is therefore essential.

Cross-validation uses 10 contiguous blocks. For each block, models are fit on the other blocks and evaluated on the held-out block; residuals are pooled. The temporal holdout trains on 1980–2010 and evaluates 2011–2025. Neither check constitutes a real-time forecast experiment.

## Interpretation limits

- GISTEMP and ONI are observational products with their own homogenization and sampling uncertainty.
- ONI is not a complete climate-forcing index. Volcanic aerosols, solar variability, aerosols, and unforced internal variability remain in residuals.
- Linear adjustment is an approximation. ENSO's teleconnection pattern and time lag may vary by event and background climate.
- A warming trend after ENSO adjustment is an observational residual trend, not a formal causal attribution.
- HAC inference addresses serial correlation in the linear model but relies on a chosen bandwidth and large-sample normal approximations.

## Primary references

- Foster, G., & Rahmstorf, S. (2011). Global temperature evolution 1979–2010. *Environmental Research Letters*, 6(4), 044022. https://doi.org/10.1088/1748-9326/6/4/044022
- Lenssen, N. J. L., et al. (2019). Improvements in the GISTEMP uncertainty model. *Journal of Geophysical Research: Atmospheres*, 124, 6307–6326. https://doi.org/10.1029/2018JD029522
- Huang, B., et al. (2017). Extended Reconstructed Sea Surface Temperature, Version 5 (ERSSTv5). *Journal of Climate*, 30, 8179–8205. https://doi.org/10.1175/JCLI-D-16-0836.1
- NOAA National Centers for Environmental Prediction, Climate Prediction Center. Oceanic Niño Index. https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/ensostuff/ONI_change.shtml
