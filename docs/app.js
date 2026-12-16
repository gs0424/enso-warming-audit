(() => {
  "use strict";

  const state = {
    periodId: "full",
    lag: 3,
    analysis: null,
    annualRows: [],
    mainGeometry: null,
    lagGeometry: null,
  };

  const $ = (id) => document.getElementById(id);
  const fmtSigned = (value, digits = 3) =>
    `${value >= 0 ? "+" : "−"}${Math.abs(value).toFixed(digits)}`;
  const fmtFixed = (value, digits = 3) => Number(value).toFixed(digits);
  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

  function repositoryBase() {
    const host = window.location.hostname;
    if (host.endsWith(".github.io")) {
      const owner = host.slice(0, -".github.io".length);
      const segment = window.location.pathname.split("/").filter(Boolean)[0];
      if (owner && segment) {
        return `https://github.com/${owner}/${segment}`;
      }
    }
    return null;
  }

  function configureRepositoryLinks() {
    const base = repositoryBase();
    const navLink = $("repo-nav-link");
    const footerLink = $("footer-repo-link");
    const skillLink = $("skill-link");
    const runLogLink = $("run-log-link");

    if (!base) {
      navLink.href = "#workflow";
      footerLink.href = "#workflow";
      skillLink.href = "#workflow";
      runLogLink.href = "#workflow";
      return;
    }

    navLink.href = base;
    footerLink.href = base;
    navLink.target = "_blank";
    navLink.rel = "noopener";
    footerLink.target = "_blank";
    footerLink.rel = "noopener";
    skillLink.href = `${base}/blob/main/skills/enso-warming-audit/SKILL.md`;
    skillLink.target = "_blank";
    skillLink.rel = "noopener";
    runLogLink.href = `${base}/blob/main/reports/WORKFLOW_RUN.md`;
    runLogLink.target = "_blank";
    runLogLink.rel = "noopener";
  }

  function setMobileNavigation() {
    const toggle = document.querySelector(".nav-toggle");
    const links = $("nav-links");
    if (!toggle || !links) return;

    const close = () => {
      links.classList.remove("is-open");
      toggle.setAttribute("aria-expanded", "false");
    };

    toggle.addEventListener("click", () => {
      const open = links.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", String(open));
    });

    links.addEventListener("click", (event) => {
      if (event.target.closest("a")) close();
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") close();
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth > 860) close();
    });
  }

  function setupRevealAnimations() {
    const elements = [...document.querySelectorAll(".reveal")];
    if (
      !("IntersectionObserver" in window) ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    ) {
      elements.forEach((element) => element.classList.add("is-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.08 },
    );
    elements.forEach((element) => observer.observe(element));
  }

  function scenarioFor(periodId, lag) {
    const scenario = state.analysis.scenario_grid.find(
      (row) => row.period_id === periodId && row.lag_months === lag,
    );
    if (!scenario) throw new Error(`Missing scenario ${periodId}/${lag}`);
    return scenario;
  }

  function periodFor(periodId) {
    return state.analysis.periods.find((period) => period.id === periodId);
  }

  function computeAnnualRows(period, lag, gamma) {
    const monthly = state.analysis.monthly.filter(
      (row) => row.y >= period.start_year && row.y <= period.end_year,
    );
    const meanOni =
      monthly.reduce((sum, row) => sum + row.oni[lag], 0) / Math.max(1, monthly.length);
    const grouped = new Map();

    monthly.forEach((row) => {
      const contribution = gamma * (row.oni[lag] - meanOni);
      if (!grouped.has(row.y)) {
        grouped.set(row.y, {
          year: row.y,
          observedSum: 0,
          contributionSum: 0,
          oniSum: 0,
          count: 0,
        });
      }
      const bucket = grouped.get(row.y);
      bucket.observedSum += row.t;
      bucket.contributionSum += contribution;
      bucket.oniSum += row.oni[lag];
      bucket.count += 1;
    });

    return [...grouped.values()].map((bucket) => {
      const observed = bucket.observedSum / bucket.count;
      const contribution = bucket.contributionSum / bucket.count;
      return {
        year: bucket.year,
        observed,
        contribution,
        adjusted: observed - contribution,
        oniMean: bucket.oniSum / bucket.count,
      };
    });
  }

  function niceStep(rawStep) {
    const power = 10 ** Math.floor(Math.log10(rawStep));
    const fraction = rawStep / power;
    const niceFraction =
      fraction <= 1 ? 1 : fraction <= 2 ? 2 : fraction <= 2.5 ? 2.5 : fraction <= 5 ? 5 : 10;
    return niceFraction * power;
  }

  function ticksFor(min, max, target = 5) {
    const step = niceStep((max - min) / target);
    const first = Math.ceil(min / step) * step;
    const ticks = [];
    for (let value = first; value <= max + step * 0.001; value += step) {
      ticks.push(Number(value.toFixed(10)));
    }
    return ticks;
  }

  function updateHero() {
    const main = state.analysis.main_model;
    $("hero-months").textContent = String(state.analysis.window.n_months);
    $("hero-slope").textContent = fmtSigned(main.adjusted_slope_c_per_decade);
    $("hero-ci").textContent = `${fmtFixed(main.adjusted_slope_ci_low, 3)} — ${fmtFixed(
      main.adjusted_slope_ci_high,
      3,
    )}`;
    $("hero-gamma").textContent = `${fmtSigned(main.enso_coefficient_c_per_c)} °C/°C`;
    $("hero-r2").textContent = `${fmtFixed(main.r2_baseline)} → ${fmtFixed(main.r2_enso)}`;
  }

  function populateControls() {
    const select = $("period-select");
    select.replaceChildren();
    state.analysis.periods.forEach((period) => {
      const option = document.createElement("option");
      option.value = period.id;
      option.textContent = period.label;
      select.append(option);
    });
    select.value = "full";

    const range = $("lag-range");
    range.value = String(state.analysis.parameters.selected_lag_months);

    select.addEventListener("change", () => {
      state.periodId = select.value;
      updateInteractiveView();
    });

    range.addEventListener("input", () => {
      state.lag = Number(range.value);
      updateInteractiveView();
    });

    $("reset-view").addEventListener("click", () => {
      state.periodId = "full";
      state.lag = state.analysis.parameters.selected_lag_months;
      select.value = state.periodId;
      range.value = String(state.lag);
      updateInteractiveView();
    });
  }

  function updateInteractiveView() {
    const period = periodFor(state.periodId);
    const scenario = scenarioFor(state.periodId, state.lag);
    $("lag-output").textContent = `${state.lag} 个月`;

    $("metric-slope").textContent = fmtSigned(scenario.adjusted_slope_c_per_decade);
    $("metric-slope-ci").textContent = `95% CI ${fmtFixed(
      scenario.adjusted_slope_ci_low,
    )} — ${fmtFixed(scenario.adjusted_slope_ci_high)}`;
    $("metric-gamma").textContent = fmtSigned(scenario.enso_coefficient_c_per_c);
    $("metric-gamma-ci").textContent = `95% CI ${fmtFixed(scenario.enso_ci_low)} — ${fmtFixed(
      scenario.enso_ci_high,
    )}`;
    $("metric-r2").textContent = fmtSigned(scenario.delta_r2);
    $("metric-r2-detail").textContent = `${fmtFixed(scenario.r2_baseline)} → ${fmtFixed(
      scenario.r2_enso,
    )}`;
    $("metric-r").textContent = fmtFixed(scenario.lag_correlation);
    $("metric-rmse").textContent = `RMSE ${fmtFixed(scenario.rmse_baseline)} → ${fmtFixed(
      scenario.rmse_enso,
    )} °C`;

    $("chart-title").textContent = `年度温度：观测值与 ENSO 校正值`;
    $("chart-subtitle").textContent = `${period.label} · 滞后 ${state.lag} 个月的 ONI · 每 1 °C 对应 ${fmtFixed(
      scenario.enso_coefficient_c_per_c,
      3,
    )} °C 调整`;

    state.annualRows = computeAnnualRows(
      period,
      state.lag,
      scenario.enso_coefficient_c_per_c,
    );
    populateAnnualTable();
    renderMainChart();
  }

  function populateAnnualTable() {
    const body = $("annual-table-body");
    const fragment = document.createDocumentFragment();
    state.annualRows.forEach((row) => {
      const tr = document.createElement("tr");
      const values = [
        String(row.year),
        fmtFixed(row.observed, 3),
        fmtSigned(row.contribution, 3),
        fmtFixed(row.adjusted, 3),
        fmtSigned(row.oniMean, 3),
      ];
      values.forEach((value, index) => {
        const cell = document.createElement(index === 0 ? "th" : "td");
        if (index === 0) cell.scope = "row";
        cell.textContent = value;
        tr.append(cell);
      });
      fragment.append(tr);
    });
    body.replaceChildren(fragment);
  }

  function renderMainChart() {
    const wrap = $("main-chart-wrap");
    const rows = state.annualRows;
    if (!rows.length) return;

    const width = Math.max(300, Math.round(wrap.clientWidth || 900));
    const compact = width < 560;
    const height = compact ? 438 : 510;
    const margin = {
      left: compact ? 43 : 56,
      right: compact ? 14 : 24,
      top: 20,
      bottom: 14,
    };
    const mainBottom = height - (compact ? 145 : 154);
    const bandTop = mainBottom + (compact ? 39 : 46);
    const bandBottom = height - 20;
    const left = margin.left;
    const right = width - margin.right;
    const top = margin.top;

    const allValues = rows.flatMap((row) => [row.observed, row.adjusted]);
    let yMin = Math.floor((Math.min(...allValues) - 0.06) * 10) / 10;
    let yMax = Math.ceil((Math.max(...allValues) + 0.08) * 10) / 10;
    yMin = Math.min(yMin, 0);
    const x = (year) =>
      left + ((year - rows[0].year) / Math.max(1, rows[rows.length - 1].year - rows[0].year)) * (right - left);
    const y = (value) => mainBottom - ((value - yMin) / (yMax - yMin)) * (mainBottom - top);

    const yTicks = ticksFor(yMin, yMax, compact ? 4 : 5);
    const tickStep = compact ? 10 : 5;
    const yearTicks = [];
    for (
      let year = Math.ceil(rows[0].year / tickStep) * tickStep;
      year <= rows[rows.length - 1].year;
      year += tickStep
    ) {
      yearTicks.push(year);
    }
    if (yearTicks[yearTicks.length - 1] !== rows[rows.length - 1].year) {
      yearTicks.push(rows[rows.length - 1].year);
    }

    const pathFor = (key) =>
      rows
        .map((row, index) => `${index === 0 ? "M" : "L"}${x(row.year).toFixed(2)},${y(row[key]).toFixed(2)}`)
        .join(" ");

    const maxContribution = Math.max(0.04, ...rows.map((row) => Math.abs(row.contribution)));
    const zeroBand = (bandTop + bandBottom) / 2;
    const maxBarHeight = (bandBottom - bandTop) / 2 - 10;
    const slot = (right - left) / rows.length;
    const barWidth = Math.max(3, Math.min(13, slot * 0.58));

    let markup = `
      <svg id="main-chart-svg" class="main-chart-svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="main-chart-title main-chart-desc">
        <title id="main-chart-title">${rows[0].year} 至 ${rows[rows.length - 1].year} 年观测年均温与 ENSO 校正年均温</title>
        <desc id="main-chart-desc">折线图显示观测和校正后的年度温度异常；下方柱状图显示每年 ENSO 对温度的年均贡献。最新一年观测为 ${rows[rows.length - 1].observed.toFixed(2)} 摄氏度，校正后为 ${rows[rows.length - 1].adjusted.toFixed(2)} 摄氏度。</desc>
    `;

    yTicks.forEach((tick) => {
      const py = y(tick);
      markup += `<line class="chart-grid" x1="${left}" y1="${py}" x2="${right}" y2="${py}" />`;
      markup += `<text class="chart-axis-text" x="${left - 8}" y="${py + 4}" text-anchor="end">${tick.toFixed(1)}</text>`;
    });

    yearTicks.forEach((year) => {
      const px = x(year);
      markup += `<line class="chart-grid" x1="${px}" y1="${top}" x2="${px}" y2="${mainBottom}" />`;
      markup += `<text class="chart-axis-text" x="${px}" y="${mainBottom + 18}" text-anchor="middle">${year}</text>`;
    });

    markup += `<line class="chart-axis" x1="${left}" y1="${top}" x2="${left}" y2="${mainBottom}" />`;
    markup += `<line class="chart-axis" x1="${left}" y1="${mainBottom}" x2="${right}" y2="${mainBottom}" />`;
    markup += `<text class="chart-axis-text" x="${left}" y="${top - 6}">°C</text>`;
    markup += `<path class="chart-series observed-line" d="${pathFor("observed")}" />`;
    markup += `<path class="chart-series adjusted-line" d="${pathFor("adjusted")}" />`;

    markup += `<line class="chart-axis" x1="${left}" y1="${bandTop - 8}" x2="${right}" y2="${bandTop - 8}" opacity="0.45" />`;
    markup += `<text class="chart-band-label" x="${left}" y="${bandTop + 3}">ENSO 调整项 · 年均 °C</text>`;
    markup += `<line class="chart-band-zero" x1="${left}" y1="${zeroBand}" x2="${right}" y2="${zeroBand}" />`;
    markup += `<text class="chart-axis-text" x="${left - 8}" y="${zeroBand - 7}" text-anchor="end">偏暖</text>`;
    markup += `<text class="chart-axis-text" x="${left - 8}" y="${zeroBand + 16}" text-anchor="end">偏冷</text>`;

    rows.forEach((row) => {
      const barHeight = (Math.abs(row.contribution) / maxContribution) * maxBarHeight;
      const barY = row.contribution >= 0 ? zeroBand - barHeight : zeroBand;
      const barX = x(row.year) - barWidth / 2;
      markup += `<rect class="enso-bar ${row.contribution >= 0 ? "pos" : "neg"}" x="${barX.toFixed(
        2,
      )}" y="${barY.toFixed(2)}" width="${barWidth.toFixed(2)}" height="${Math.max(
        1.5,
        barHeight,
      ).toFixed(2)}" rx="2" />`;
    });

    const firstPoint = rows[0];
    markup += `<line id="hover-crosshair" class="hover-crosshair" x1="${x(firstPoint.year)}" y1="${top}" x2="${x(
      firstPoint.year,
    )}" y2="${bandBottom}" visibility="hidden" />`;
    markup += `<circle id="hover-observed" class="hover-marker" r="4.5" cx="${x(
      firstPoint.year,
    )}" cy="${y(firstPoint.observed)}" fill="var(--coral)" visibility="hidden" />`;
    markup += `<circle id="hover-adjusted" class="hover-marker" r="4.5" cx="${x(
      firstPoint.year,
    )}" cy="${y(firstPoint.adjusted)}" fill="var(--teal)" visibility="hidden" />`;
    markup += `<rect id="chart-hit-area" class="chart-hit-area" x="${left}" y="${top}" width="${
      right - left
    }" height="${bandBottom - top}" tabindex="-1" />`;
    markup += `</svg>`;

    wrap.innerHTML = `${markup}<div class="chart-tooltip" id="chart-tooltip" role="status" aria-live="polite"></div>`;
    state.mainGeometry = {
      width,
      height,
      left,
      right,
      top,
      mainBottom,
      bandBottom,
      y,
      x,
      rows,
    };
    attachMainChartInteraction();
  }

  function attachMainChartInteraction() {
    const wrap = $("main-chart-wrap");
    const svg = $("main-chart-svg");
    const hitArea = $("chart-hit-area");
    const tooltip = $("chart-tooltip");
    const crosshair = $("hover-crosshair");
    const observedMarker = $("hover-observed");
    const adjustedMarker = $("hover-adjusted");
    const geometry = state.mainGeometry;
    if (!svg || !hitArea || !tooltip || !geometry) return;

    const hide = () => {
      tooltip.classList.remove("is-visible");
      crosshair.setAttribute("visibility", "hidden");
      observedMarker.setAttribute("visibility", "hidden");
      adjustedMarker.setAttribute("visibility", "hidden");
    };

    const show = (event) => {
      const bounds = svg.getBoundingClientRect();
      const svgX = ((event.clientX - bounds.left) / bounds.width) * geometry.width;
      const ratio = clamp((svgX - geometry.left) / (geometry.right - geometry.left), 0, 1);
      const index = Math.round(ratio * (geometry.rows.length - 1));
      const row = geometry.rows[index];
      const px = geometry.x(row.year);
      const observedY = geometry.y(row.observed);
      const adjustedY = geometry.y(row.adjusted);

      crosshair.setAttribute("x1", String(px));
      crosshair.setAttribute("x2", String(px));
      crosshair.setAttribute("visibility", "visible");
      observedMarker.setAttribute("cx", String(px));
      observedMarker.setAttribute("cy", String(observedY));
      observedMarker.setAttribute("visibility", "visible");
      adjustedMarker.setAttribute("cx", String(px));
      adjustedMarker.setAttribute("cy", String(adjustedY));
      adjustedMarker.setAttribute("visibility", "visible");

      tooltip.innerHTML = `
        <strong>${row.year} 年</strong>
        <div class="tooltip-row"><span>观测年均</span><b>${fmtSigned(row.observed)} °C</b></div>
        <div class="tooltip-row"><span>ENSO 贡献</span><b>${fmtSigned(row.contribution)} °C</b></div>
        <div class="tooltip-row"><span>校正后</span><b>${fmtSigned(row.adjusted)} °C</b></div>
        <div class="tooltip-row"><span>滞后 ONI 年均</span><b>${fmtSigned(row.oniMean)} °C</b></div>
      `;

      const relativeX = (px / geometry.width) * bounds.width;
      const relativeY = (Math.min(observedY, adjustedY) / geometry.height) * bounds.height;
      tooltip.style.left = `${clamp(relativeX, 105, bounds.width - 105)}px`;
      tooltip.style.top = `${Math.max(112, relativeY - 10)}px`;
      tooltip.classList.add("is-visible");
    };

    hitArea.addEventListener("pointermove", show);
    hitArea.addEventListener("pointerenter", show);
    hitArea.addEventListener("pointerleave", hide);
  }

  function renderLagScan() {
    const container = $("lag-chart");
    const width = Math.max(270, Math.round(container.clientWidth || 520));
    const compact = width < 430;
    const height = compact ? 244 : 252;
    const margin = { left: compact ? 34 : 42, right: 12, top: 22, bottom: 35 };
    const rows = state.analysis.lag_scan;
    const maxValue = Math.ceil(Math.max(...rows.map((row) => row.correlation)) * 100) / 100;
    const yMax = Math.min(0.3, maxValue + 0.02);
    const left = margin.left;
    const right = width - margin.right;
    const top = margin.top;
    const bottom = height - margin.bottom;
    const step = (right - left) / rows.length;
    const barWidth = Math.max(8, step * 0.58);
    const y = (value) => bottom - (value / yMax) * (bottom - top);

    const ticks = ticksFor(0, yMax, 4);
    let markup = `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="lag-chart-title lag-chart-desc">
      <title id="lag-chart-title">ENSO 不同领先月数下的 Pearson 相关系数</title>
      <desc id="lag-chart-desc">0 到 12 个月的相关系数柱状图，峰值位于领先 3 个月，r 等于 0.198。</desc>`;
    ticks.forEach((tick) => {
      const py = y(tick);
      markup += `<line class="secondary-grid" x1="${left}" y1="${py}" x2="${right}" y2="${py}" />`;
      markup += `<text class="chart-axis-text" x="${left - 6}" y="${py + 4}" text-anchor="end">${tick.toFixed(
        2,
      )}</text>`;
    });
    markup += `<line class="chart-axis" x1="${left}" y1="${top}" x2="${left}" y2="${bottom}" />`;
    rows.forEach((row, index) => {
      const px = left + step * (index + 0.5);
      const py = y(row.correlation);
      const best = row.lag_months === state.analysis.parameters.selected_lag_months;
      markup += `<rect class="lag-scan-bar ${best ? "is-best" : ""}" x="${(px - barWidth / 2).toFixed(
        2,
      )}" y="${py.toFixed(2)}" width="${barWidth.toFixed(2)}" height="${(bottom - py).toFixed(
        2,
      )}" rx="3" />`;
      markup += `<text class="chart-axis-text" x="${px}" y="${bottom + 19}" text-anchor="middle">${row.lag_months}</text>`;
      if (best) {
        markup += `<text x="${px}" y="${py - 7}" text-anchor="middle" font-size="11" font-weight="700" fill="var(--teal-deep)">${row.correlation.toFixed(
          3,
        )}</text>`;
      }
    });
    markup += `<text class="chart-axis-text" x="${(left + right) / 2}" y="${height - 2}" text-anchor="middle">ONI 领先月数</text></svg>`;
    container.innerHTML = markup;
    state.lagGeometry = width;
  }

  function sensitivityLabel(row) {
    return `${row.start_year}–${row.end_year}`;
  }

  function renderSensitivity() {
    const container = $("sensitivity-chart");
    const width = Math.max(270, Math.round(container.clientWidth || 520));
    const compact = width < 430;
    const height = 252;
    const rows = state.analysis.robustness.filter((row) => row.analysis_type === "period");
    const margin = { left: compact ? 70 : 86, right: compact ? 48 : 58, top: 22, bottom: 29 };
    const left = margin.left;
    const right = width - margin.right;
    const top = margin.top;
    const bottom = height - margin.bottom;
    const xMax = Math.ceil(
      Math.max(...rows.map((row) => row.adjusted_slope_ci_high)) * 12,
    ) / 12;
    const x = (value) => left + (value / xMax) * (right - left);
    const rowStep = (bottom - top) / rows.length;
    const ticks = ticksFor(0, xMax, 4);

    let markup = `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" role="img" aria-labelledby="sensitivity-title sensitivity-desc">
      <title id="sensitivity-title">不同时段中的基线斜率与 ENSO 校正斜率</title>
      <desc id="sensitivity-desc">四个时段均有正的趋势。实心点为校正后斜率，横线为百分之九十五置信区间，空心点为未校正基线。</desc>`;
    ticks.forEach((tick) => {
      const px = x(tick);
      markup += `<line class="secondary-grid" x1="${px}" y1="${top}" x2="${px}" y2="${bottom}" />`;
      markup += `<text class="chart-axis-text" x="${px}" y="${bottom + 19}" text-anchor="middle">${tick.toFixed(
        1,
      )}</text>`;
    });
    markup += `<text class="chart-axis-text" x="${(left + right) / 2}" y="${height - 1}" text-anchor="middle">°C / 十年</text>`;
    rows.forEach((row, index) => {
      const cy = top + rowStep * (index + 0.5);
      const low = x(row.adjusted_slope_ci_low);
      const high = x(row.adjusted_slope_ci_high);
      const estimate = x(row.adjusted_slope_c_per_decade);
      const baseline = x(row.baseline_slope_c_per_decade);
      markup += `<text class="chart-axis-text" x="${left - 10}" y="${cy + 4}" text-anchor="end">${sensitivityLabel(
        row,
      )}</text>`;
      markup += `<line class="sensitivity-ci" x1="${low}" y1="${cy}" x2="${high}" y2="${cy}" />`;
      markup += `<circle class="sensitivity-base" r="4.5" cx="${baseline}" cy="${cy}" />`;
      markup += `<circle class="sensitivity-dot" r="4.5" cx="${estimate}" cy="${cy}" />`;
      const clampedValueX = Math.min(estimate, right + 7);
      if (!compact) {
        markup += `<text x="${clampedValueX + 8}" y="${cy - 8}" font-size="10.5" font-family="var(--font-mono)" fill="var(--ink-soft)">${row.adjusted_slope_c_per_decade.toFixed(
          3,
        )}</text>`;
      }
    });
    markup += `</svg>`;
    container.innerHTML = markup;
  }

  function populateRobustnessTable() {
    const body = $("robustness-table-body");
    const fragment = document.createDocumentFragment();
    const typeLabels = {
      period: "时段",
      lag: "滞后",
      hac_bandwidth: "带宽",
    };
    state.analysis.robustness.forEach((row) => {
      const tr = document.createElement("tr");
      const values = [
        typeLabels[row.analysis_type] || row.analysis_type,
        `${row.start_year}–${row.end_year}`,
        `${row.lag_months} 月`,
        `${row.hac_bandwidth} 月`,
        fmtSigned(row.adjusted_slope_c_per_decade),
        `${fmtFixed(row.adjusted_slope_ci_low)}–${fmtFixed(row.adjusted_slope_ci_high)}`,
        fmtSigned(row.enso_coefficient_c_per_c),
        fmtSigned(row.delta_r2),
      ];
      values.forEach((value) => {
        const td = document.createElement("td");
        td.textContent = value;
        tr.append(td);
      });
      fragment.append(tr);
    });
    body.replaceChildren(fragment);
  }

  function populateSources() {
    const list = $("source-list");
    const fragment = document.createDocumentFragment();
    state.analysis.sources.forEach((source) => {
      const li = document.createElement("li");
      const link = document.createElement("a");
      link.href = source.url;
      link.target = "_blank";
      link.rel = "noopener";
      link.textContent = source.title;
      const detail = document.createElement("p");
      const parts = [source.authors, source.year ? String(source.year) : null, source.venue].filter(Boolean);
      detail.textContent = parts.join(" · ");
      li.append(link, detail);
      fragment.append(li);
    });
    list.replaceChildren(fragment);

    const generated = new Date(state.analysis.generated_at_utc);
    $("generated-stamp").textContent = `数据生成于 ${generated.toLocaleString("zh-CN", {
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
    })}`;
  }

  function attachChartResizers() {
    let frame = 0;
    const redraw = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        if (!state.analysis) return;
        renderMainChart();
        renderLagScan();
        renderSensitivity();
      });
    };

    if ("ResizeObserver" in window) {
      const observer = new ResizeObserver(redraw);
      observer.observe($("main-chart-wrap"));
      observer.observe($("lag-chart"));
      observer.observe($("sensitivity-chart"));
    } else {
      window.addEventListener("resize", redraw);
    }
  }

  async function initialize() {
    setMobileNavigation();
    configureRepositoryLinks();
    setupRevealAnimations();

    const response = await fetch("./data/analysis.json", { cache: "no-store" });
    if (!response.ok) {
      throw new Error(`analysis.json request failed with ${response.status}`);
    }
    state.analysis = await response.json();
    state.lag = state.analysis.parameters.selected_lag_months;

    updateHero();
    populateControls();
    populateSources();
    populateRobustnessTable();
    renderLagScan();
    renderSensitivity();
    updateInteractiveView();
    attachChartResizers();
  }

  initialize().catch((error) => {
    console.error(error);
    const wrap = $("main-chart-wrap");
    if (wrap) {
      wrap.innerHTML =
        '<div class="chart-loading">无法载入分析数据。请通过 GitHub Pages 或本地 HTTP 服务打开本页，并检查 docs/data/analysis.json。</div>';
    }
  });
})();
