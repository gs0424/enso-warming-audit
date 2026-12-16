# ENSO 调整后的全球地表升温审计

一个面向真实科研需求的 **AI for Science（AI4S）** 数据分析与可视化项目：先建立可复用自定义 SKILL，再按 SKILL 实际调用完成 NASA/NOAA 观测数据处理、ENSO 校正、统计推断、稳健性验证和交互式网页发布。

> **在线交互报告**：https://gs0424.github.io/enso-warming-audit/  
> **公开仓库**：https://github.com/gs0424/enso-warming-audit

![网页首页预览](docs/assets/preview-hero.png)

## 科研问题与文献来源

ENSO（厄尔尼诺—南方涛动）会在数月尺度显著抬高或压低全球平均温度，常被用来解释个别年份的“偏暖”或“偏冷”。本项目要回答：

> 在 1980–2025 年的逐月观测中，ENSO 对全球地表温度异常有多大解释力？线性校正 ENSO 之后，长期升温趋势是否仍然存在？

方法复现并扩展 Foster 与 Rahmstorf（2011）的研究思路。原文在 *Environmental Research Letters* 6(4), 044022 中把 ENSO 等自然变率项加入全球温度回归，以估计校正后的升温趋势。本项目的现代扩展版使用：

- **NASA GISTEMP v4**：全球陆地—海洋月温度异常，1951–1980 为基准；
- **NOAA CPC ONI**：基于 ERSSTv5 的 Niño 3.4 区三月滑动海温异常；
- **窗口**：1980–2025 年 46 个完整日历年，共 552 个月；
- **推断**：Bartlett 核 Newey–West HAC，主带宽 12 个月。

文献：

1. Foster, G., & Rahmstorf, S. (2011). Global temperature evolution 1979–2010. *Environmental Research Letters*, 6(4), 044022. https://doi.org/10.1088/1748-9326/6/4/044022
2. Lenssen, N. J. L., et al. (2019). Improvements in the GISTEMP uncertainty model. *JGR: Atmospheres*, 124, 6307–6326. https://doi.org/10.1029/2018JD029522
3. Huang, B., et al. (2017). Extended Reconstructed Sea Surface Temperature, Version 5. *Journal of Climate*, 30, 8179–8205. https://doi.org/10.1175/JCLI-D-16-0836.1

## 核心结果

| 指标 | 季节 + 趋势基线 | 加入滞后 3 月 ONI |
|---|---:|---:|
| 线性升温趋势（°C/十年） | 0.2082 | **0.2101** |
| 趋势 95% HAC 区间 | [0.1804, 0.2360] | **[0.1871, 0.2331]** |
| R² | 0.7789 | **0.8315** |
| 残差 RMSE（°C） | 0.1483 | **0.1295** |

- 滞后相关在 **3 个月** 达到峰值（`r = 0.1981`）。
- 滞后 3 月 ONI 每升高 1 °C，与控制季节和趋势后的月温度异常相关 **+0.0884 °C**（95% HAC CI [0.0656, 0.1111]）。
- 加入 ENSO 后 R² 提高 **5.26 个百分点**；10 个连续时间块留出验证的 RMSE 从 0.15972 降到 0.14209 °C。
- 14 个时段、滞后与带宽敏感性模型中，校正后斜率全部为正，范围为 **0.1346–0.2481 °C/十年**。

**科学解读**：ENSO 是逐月温度的重要“节拍器”，但把它线性扣除后，长期升温信号没有消失。该结果是观测性残差趋势，不是完整的检测—归因结论；模型未显式控制火山、太阳活动、气溶胶等强迫，残差仍存在序列相关。

![交互模型预览](docs/assets/preview-explorer.png)

## 自定义 SKILL 设计

SKILL 文件位于 [`skills/enso-warming-audit/SKILL.md`](skills/enso-warming-audit/SKILL.md)，方法方程与解释边界在 [`references/method-notes.md`](skills/enso-warming-audit/references/method-notes.md)。

| SKILL 组成 | 设计内容 |
|---|---|
| 目标 | 量化 ENSO 与全球温度异常的滞后关联，并检查校正后的长期趋势 |
| 输入规范 | NASA GISTEMP 月宽表；NOAA ONI 三月滑动表；映射到中心月；只取完整日历年 |
| 分析步骤 | 快照审计 → 0–12 月滞后扫描 → 季节 + 趋势基线 → 加入滞后 ONI → HAC 推断 |
| 验证步骤 | 9 项质量门、10 个连续时间块留出、1980–2010→2011–2025 时间外推、14 个敏感性模型 |
| 输出格式 | 月度 CSV、年度 CSV、滞后扫描 CSV、稳健性 CSV、摘要/运行清单 JSON、浏览器数据包 |
| 停止条件 | 任何完整性、数值、显著性、解释方差或样本外门禁失败即停止，不得发布 |

## SKILL 调用过程

本项目不是只保存了说明文件，而是实际按工作流完成了执行：

```powershell
# 1. 保存原始公开快照与哈希
python skills/enso-warming-audit/scripts/fetch_sources.py --output-dir data/raw

# 2. 调用自定义 SKILL 的确定性实现
python skills/enso-warming-audit/scripts/run_pipeline.py

# 3. 运行完整性、统计和端到端测试
python -m unittest discover -s tests -v
```

实际执行证据：

- `results/validation.log`：**9/9 质量门通过**；
- `results/run_manifest.json`：记录 Python/NumPy 版本、参数、输入输出 SHA-256 与每个门禁；
- `reports/WORKFLOW_RUN.md`：完整记录 SKILL 初始化、官方校验、数据抓取、模型调用、7 个自动测试和网页交互验证；
- `tests/test_pipeline.py`：**7/7 测试通过**，覆盖季节中心月、滞后方向、HAC、回归实现和端到端确定性；
- `.github/workflows/pages.yml`：每次推送都会重跑测试与实际分析，再部署 `docs/`。

## 网页与交互

报告为纯静态站点，不需要外部 CDN 或后端：

- 主图可在 **4 个时间窗 × 0–6 月滞后** 之间切换，实时更新斜率、ENSO 系数、R²、RMSE、年度曲线和 ENSO 贡献柱；
- 指针悬停可查看任一观测年份的观测值、ENSO 贡献、校正值及滞后 ONI；
- 包含滞后相关柱状图、时段敏感性森林图、年度数据表与 14 个模型的稳健性表；
- 页面提供处理后的月度 CSV 与完整 JSON 数据包下载；
- 已用无头 Edge 检查 1440 px 桌面和 390 px 手机布局，并实际测试下拉框、滑块、重置、悬停与横向溢出。

## 仓库结构

```text
.github/workflows/pages.yml          自动测试、重跑 SKILL、部署 Pages
skills/enso-warming-audit/
|-- SKILL.md                         自定义研究契约
|-- agents/openai.yaml
|-- references/method-notes.md       方程与解释边界
`-- scripts/
    |-- fetch_sources.py             官方快照下载与清单
    `-- run_pipeline.py              确定性分析与校验
data/
|-- raw/                             未修改的 NASA/NOAA 快照与来源清单
`-- processed/enso_monthly.csv       552 个月分析表
results/                             摘要、年度值、扫描、稳健性、日志、清单
reports/WORKFLOW_RUN.md              SKILL 调用与验证记录
tests/test_pipeline.py               7 项自动测试
docs/                                GitHub Pages 网站与浏览器数据
```

## 本地复现

环境：Python 3.11+、NumPy 2.x；网页无需构建步骤。

```powershell
python -m pip install -r requirements.txt
python skills/enso-warming-audit/scripts/run_pipeline.py
python -m unittest discover -s tests -v
python -m http.server 8000 --directory docs
```

浏览器打开 `http://localhost:8000`。默认使用仓库内的原始快照，因此结果不依赖实时网络；如需获取最新官方数据，先运行 `fetch_sources.py --output-dir data/raw --force`。

## 提交信息

- **GitHub 用户名**：`gs0424`
- **仓库名称**：`enso-warming-audit`
- **仓库链接**：https://github.com/gs0424/enso-warming-audit
- **公开访问链接**：https://gs0424.github.io/enso-warming-audit/
- **项目说明（约 430 字）**：

  本项目面向气候观测中的真实问题：厄尔尼诺—南方涛动（ENSO）会在数月尺度影响全球平均温度，但能否解释长期升温？方法复现 Foster 与 Rahmstorf（2011）的 ENSO 调整思路，使用 NASA GISTEMP v4 与 NOAA ONI 在 1980–2025 年的 552 个月观测。仓库自建 `enso-warming-audit` SKILL，规定原始数据规范、中心月映射、0–12 月滞后扫描、季节项与线性趋势基线、滞后 ONI 模型、Newey–West HAC 区间、9 项质量门、交叉验证和输出格式；随后按 SKILL 调用确定性脚本完成抓取、分析、测试与网页数据生成。结果显示：滞后 3 个月的 ONI 每升高 1 °C 对应 +0.0884 °C 温度异常，R² 从 0.7789 升至 0.8315；ENSO 校正后的升温趋势为 +0.2101 °C/十年（95% CI 0.1871–0.2331），并在全部 14 个敏感性模型中保持为正。网页可交互切换时段与滞后，查看曲线、贡献柱、稳健性检验，并下载数据与复现工作流。

## 许可

代码与原创文档采用 [MIT License](LICENSE)。NASA GISTEMP 与 NOAA ONI 数据归各发布机构所有，仓库保留其原始快照与来源链接。
