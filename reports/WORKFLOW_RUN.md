# SKILL 调用与验证记录

本文件记录自定义工作流从“建立定义”到“实际调用、科学计算、网站验证”的真实执行链。每一步的机器可读证据保存在 `results/`、`data/` 和 `docs/data/` 中。

## 1. 调用对象与任务

- **自定义 SKILL**：`skills/enso-warming-audit/SKILL.md`
- **方法说明**：`skills/enso-warming-audit/references/method-notes.md`
- **科研问题**：1980–2025 年，ENSO 与全球地表月温度异常有何关联？对 ENSO 做线性调整后，长期升温趋势是否仍然存在？
- **文献依据**：Foster 与 Rahmstorf（2011）在 *Environmental Research Letters* 提出的 ENSO 调整思路（DOI: `10.1088/1748-9326/6/4/044022`）。
- **原始数据**：NASA GISTEMP v4 月异常；NOAA CPC Oceanic Niño Index。

## 2. 建立与校验 SKILL

先用 `skill-creator` 初始化 `.agents/openai.yaml` 和资源目录，再写入本次科研任务的输入规范、季节中心月映射、模型、质量门与输出约定。执行官方结构校验后返回：

```text
Skill is valid!
```

工作流的关键约束是：

1. 只使用完整日历年，并把 1980–2025 年 552 个唯一月份作为主窗口。
2. NOAA 三月滑动季节按中心月映射；温度 `t` 与 ONI `t − lag` 对齐。
3. 主模型同时包含季节项、线性趋势与滞后 ONI，使用 Bartlett 核 Newey–West HAC（12 个月）。
4. 任何门禁失败都不得发布结果；需要保留 10 个连续时间块验证、时间外推、滞后和带宽敏感性。

## 3. 数据快照与可追溯性

调用 `fetch_sources.py` 保存未修改的公开快照，并写入 `data/raw/source_manifest.json`。

| 文件 | 发布方 | 字节数 | SHA-256 |
|---|---|---:|---|
| `data/raw/gistemp.csv` | NASA GISS | 12,890 | `013cf13e48b738c7a15e702c780d85bcc35bb16903e3ad98e88c74850d739b6a` |
| `data/raw/oni.txt` | NOAA CPC | 23,075 | `437ecb9a1775e8954a4cb88abbf52d6f436077b0e3799c637228d364768c14e8` |

## 4. 实际执行工作流

按 SKILL 中的命令调用确定性脚本：

```powershell
python skills/enso-warming-audit/scripts/run_pipeline.py
```

### 4.1 自动质量门

脚本输出 `OVERALL: PASS (9/9 gates)`，完整文本见 `results/validation.log`。

| 质量门 | 实际结果 |
|---|---|
| 完整分析网格 | 1980–2025 年 552 个唯一完整月份 |
| HAC 协方差 | 14 个参数，带宽 12 个月，对角元有限且为正 |
| 滞后 ENSO 关联 | +0.0884 °C/°C，95% CI [0.0656, 0.1111] |
| 校正后趋势 | +0.2101 °C/十年，95% CI [0.1871, 0.2331] |
| 解释方差增益 | R² 0.7789 → 0.8315，ΔR² = 0.0526 |
| 10 块留出验证 | RMSE 0.15972 → 0.14209 °C |
| 时间外推 | RMSE 0.52727 → 0.51678 °C |
| 全敏感性模型 | 14 个模型的校正斜率均为正，范围 0.1346–0.2481 °C/十年 |
| 数值完整性 | 严格 JSON 序列化通过，无 `NaN` / `Infinity` |

### 4.2 模型摘要

| 指标 | 季节 + 趋势基线 | 加入滞后 3 月 ONI |
|---|---:|---:|
| 升温斜率（°C/十年） | 0.2082 | **0.2101** |
| 斜率 95% HAC 区间 | [0.1804, 0.2360] | **[0.1871, 0.2331]** |
| R² | 0.7789 | **0.8315** |
| 残差 RMSE（°C） | 0.1483 | **0.1295** |

主模型中，每升高 1 °C 的滞后 3 月 ONI 与 **+0.0884 °C** 的月温度异常相关。全样本 0–12 月滞后相关在 3 个月达到峰值 `r = 0.1981`。Durbin–Watson 为 0.863，说明模型没有消除全部序列相关，因此推断采用 HAC 区间，且明确不把残差趋势解释为正式因果归因。

### 4.3 运行指纹

`results/run_manifest.json` 记录 Python 3.12.16、NumPy 2.3.5、参数、9 个门禁及输入/输出 SHA-256。选定输出长度：

- `results/summary.json`：2,615 字节
- `results/annual.csv`：2,190 字节
- `results/lag_scan.csv`：209 字节
- `results/robustness.csv`：3,575 字节
- `data/processed/enso_monthly.csv`：55,329 字节
- `docs/data/analysis.json`：210,540 字节

## 5. 自动测试

执行：

```powershell
python -m unittest discover -s tests -v
```

结果：`Ran 7 tests ... OK`。测试覆盖：

1. 原始解析后的 552 个月完整且唯一；
2. `DJF`、`JFM`、`NDJ` 正确映射到中心月；
3. 温度 `t` 与 `t − 3` 的 ONI 对齐；
4. 全样本相关峰值位于 3 个月；
5. OLS 能恢复无噪声线性系数；
6. HAC 协方差正定且区间覆盖真值；
7. 端到端工作流两次运行主结果一致、9/9 门禁通过、网页数据维度正确。

## 6. 网页交互验证

使用本地静态服务器和无头 Edge 对 `docs/` 做浏览器测试，实际结果：

- 初始主结果 `+0.210`，年度表 46 行，稳健性表 14 行，文献 5 条；
- 切换到 `2000–2025`、滞后 5 月后，趋势更新为 `+0.249`，年度表变为 26 行；
- “恢复主模型”恢复 `1980–2025`、滞后 3 月、趋势 `+0.210`；
- 指针悬停显示 2012 年观测、ENSO 贡献、校正值和滞后 ONI；
- 1440 px 桌面与 390 px 手机视口横向溢出均为 0；
- 主图、滞后柱状图、时段敏感性图和移动端布局均已截图检查。

## 7. 结论与边界

ENSO 是逐月全球温度的重要自然变率来源：滞后 3 月 ONI 每增加 1 °C，模型估计温度异常高 0.088 °C，解释方差提高 5.3 个百分点。扣除该线性 ENSO 项后，1980–2025 年的残差趋势为 +0.210 °C/十年，95% 区间完全位于零以上，并且在所有时段、滞后和 HAC 带宽检查中保持为正。

这一结果支持“ENSO 影响逐月波动，但不能解释长期升温”的观测结论；它不等同于完整的人为归因，也未显式控制火山、太阳活动、气溶胶或非线性 ENSO 遥相关。

## 8. GitHub Pages 发布记录

- **公开仓库**：https://github.com/gs0424/enso-warming-audit
- **在线报告**：https://gs0424.github.io/enso-warming-audit/
- **Pages 发布源**：GitHub Actions（`build_type: workflow`，强制 HTTPS）
- **CI 工作流**：`Validate workflow and deploy GitHub Pages`
- **已核对的 Actions 运行**：`49842543299`（第 2 次运行）
  - `build`：success（Python 测试、SKILL 实际调用、静态站点打包）
  - `deploy`：success（GitHub Pages 部署）

部署后再次用无头 Edge 访问公开网址，实测：

- 桌面端与移动端页面均返回 200，标题、主结果 `+0.210` 和 46 行年度表正常；
- 主图、滞后扫描图和敏感性图正常渲染；
- “GitHub 源码”按钮指向公开仓库；
- 在线切换到 `2000–2025`、滞后 5 月后，斜率变为 `+0.249`、年度表变为 26 行；
- 桌面与移动端横向溢出均为 0，浏览器控制台无错误。

发布验证结果：`LIVE SITE TEST PASSED`。
