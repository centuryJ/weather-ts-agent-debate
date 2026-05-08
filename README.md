# Weather Time-Series Multi-Agent Debate / 天气时间序列多智能体辩论描述生成

[English](#english) | [中文](#中文)

---

## English

Weather Time-Series Multi-Agent Debate is a Python framework for generating faithful natural-language descriptions from weather time-series data. Multiple LLM agents act as domain experts, analyze the same observation sequence through a two-round debate, and two judge agents score the candidate conclusions to select the description that is most faithful to the original data. The project also includes raw CSV preprocessing utilities and a live concurrent validation and benchmarking workflow for checking API connectivity, running multiple debate batches in parallel, and reporting latency, speedup, token usage, winners, transcripts, and generated result files.

### Features

- **Multi-agent expert discussion**: meteorology, time-series analysis, and atmospheric physics perspectives.
- **Two-round debate workflow**: independent first-round analysis followed by refined second-round conclusions.
- **Dual-judge evaluation**: two judge agents score candidates using configurable dimensions.
- **OpenAI-compatible API client**: works with Zhipu/BigModel-style OpenAI-compatible chat endpoints and can be adapted to other compatible providers.
- **Batch CSV processing**: reads weather observation CSV files, processes them in batches, and writes result CSV and Excel reports.
- **Raw CSV preprocessing utilities**: optional scripts repair caption encoding issues, translate or log Chinese caption fragments, prune coordinate-only files, and prepare cleaner inputs for time-series description generation.
- **Concurrent validation and benchmarking**: verifies live API connectivity, runs configurable numbers of debate batches concurrently, and summarizes throughput, latency, speedup, token consumption, failures, winners, and generated reports.
- **Checkpoint support**: completed batches are saved so reruns can skip already processed work.
- **Offline tests plus live validation scripts**: GitHub Actions runs offline tests without real API keys, while local scripts can check API connectivity and benchmark live concurrent debate behavior.

### Project structure

```text
.
├── agents/                 # Expert debate agents
├── core/                   # API client, data loader, debate engine, orchestration
├── judges/                 # Judge agents and scoring parser
├── prompts/                # Expert and judge prompt templates
├── utils/                  # Report generation utilities
├── data/input/             # Sample and local input CSV files
├── data/output/            # Generated Excel reports, ignored by git
├── data/results/           # Generated result CSV files, ignored by git
├── data_preprocessing/     # Optional raw CSV preprocessing utilities
├── scripts/check_api.py                    # Live API connectivity check
├── scripts/run_concurrent_benchmark.py     # Live concurrent debate validation and benchmark
└── tests/                                  # Offline tests for CI
```

### Requirements

- Python 3.9+
- A compatible LLM API key for live inference

Install dependencies:

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

For development/testing:

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

### Configuration

Create a local environment file:

```bash
cp .env.example .env
```

Edit `.env` and add your API keys:

```env
ZHIPU_API_KEY_1=your_real_key
ZHIPU_API_KEY_2=your_real_key_or_another_key
ZHIPU_API_KEY_3=your_real_key_or_another_key
```

Never commit `.env` to GitHub.

Main runtime settings are in `config/config.yaml`, including providers, model names, concurrency limits, debate roles, scoring weights, and data paths.

### Input data

Put CSV files under `data/input/`. A small example is included at:

```text
data/input/sample_weather_timeseries.csv
```

Common columns used by the default prompts include:

- `date`
- `LONGITUDE`
- `LATITUDE`
- `Dew_Point_C`
- `WND_Direction_deg`
- `WND_Speed_mps`
- `REM_Decoded_SLP_hPa`
- `OT`

Additional columns can also be included. By default, all columns are passed to the agents. To restrict columns, edit `data.context_columns` in `config/config.yaml`.

### Raw CSV preprocessing

Optional preprocessing scripts live in `data_preprocessing/`. They are designed for preparing local raw CSV/caption datasets before running the main debate pipeline. They are not executed automatically.

| Script | Function |
| --- | --- |
| `audit_coordinate_only_csvs_and_date_counts.py` | Dry-run audit for CSV files that contain only `DATE`, `LONGITUDE`, and `LATITUDE`; also summarizes non-empty `DATE` counts by folder. |
| `prune_coordinate_only_csvs_and_summarize_dates.py` | Deletes coordinate-only CSV files and writes date-count summaries, deletion logs, and error logs. |
| `step01_repair_caption_encoding_and_translate.py` | Repairs caption mojibake/encoding artifacts and translates common weather/ocean Chinese terms to English. |
| `step02_translate_captions_and_remove_prefixes.py` | Translates remaining Chinese caption fragments and removes generic instruction prefixes. |
| `step03_detect_chinese_caption_segments.py` | Finds captions that still contain Chinese text and writes review logs. |
| `step04_translate_short_chinese_segments.py` | Translates rows with fewer than seven Chinese segments into a new column for review. |
| `step05_compact_caption_column.py` | Moves non-empty caption values to the top of a target column while preserving order. |
| `step06_replace_captions_from_mapping.py` | Replaces source captions using a row-level mapping CSV. |

Before running these helpers, review the path constants at the top of each file and keep a backup of your raw data. Translation helpers require the optional tool dependency:

```bash
pip install -e ".[tools]"
# or
pip install -r requirements-preprocessing.txt
```

### Usage

Dry run to count batches:

```bash
python main.py --dry-run
```

Process all CSV files in `data/input/`:

```bash
python main.py
```

Process one CSV file:

```bash
python main.py --file data/input/sample_weather_timeseries.csv
```

Check live API connectivity:

```bash
python scripts/check_api.py
```

Run the live concurrent debate validation/benchmark workflow:

```bash
python scripts/run_concurrent_benchmark.py
```

This workflow first validates that at least one configured API key can complete a chat request. It then loads the benchmark settings from `config/config.yaml` under `benchmark`, runs the selected CSV batches concurrently through the full debate engine, prints success/failure progress, optional debate excerpts with `--verbose`, latency and speedup statistics, per-provider token usage, and writes the same style of reports/transcripts as the main pipeline.

```bash
python scripts/run_concurrent_benchmark.py --verbose
```

Useful `config/config.yaml` fields for this workflow:

- `benchmark.enabled`: enables or disables the live validation script.
- `benchmark.concurrent_batches`: number of batches to run; `0` means all available batches.
- `benchmark.batch_size`: rows per debate batch during validation.
- `benchmark.csv_file`: optional path to a single CSV file for focused validation.

### Outputs

Runtime outputs are ignored by git:

- Excel reports: `data/output/`
- Result CSV files: `data/results/`
- Checkpoints: `data/checkpoints/`
- Logs: `logs/`

### Security notes

- Do not commit `.env`, API keys, private datasets, generated outputs, logs, or IDE folders.
- Use `.env.example` to document required environment variables.
- Rotate any API key that has ever been committed, uploaded, or shared unintentionally.
- For public releases, review all sample data to ensure it does not contain private, proprietary, or personally identifiable information.

### License

This project is released under the MIT License. See [LICENSE](LICENSE).

---

## 中文

天气时间序列多智能体辩论描述生成项目是一个 Python 框架，用于根据输入的气象时间序列生成忠于事实的自然语言描述。系统让多个 LLM 智能体分别扮演不同领域专家，对同一段观测序列进行两轮讨论，再由两位裁判智能体打分，最终选择最贴近数据事实的描述文本。项目同时包含原始 CSV 数据预处理工具，以及真实 API 场景下的并发验证与性能评估流程；可先检查 API 连通性，再并行运行多个辩论批次，并输出延迟、加速比、Token 消耗、失败批次、胜出专家、转录文本和报告文件等信息。

### 主要功能

- **多专家智能体讨论**：分别从气象学、时间序列分析、大气物理等角度解读数据。
- **两轮辩论流程**：第一轮独立分析，第二轮参考其他专家观点后生成最终结论。
- **双裁判评分机制**：两位裁判根据可配置评分维度对候选描述打分。
- **兼容 OpenAI 风格接口**：默认适配智谱 BigModel/OpenAI-compatible chat completions 接口，也可扩展到其他兼容服务。
- **批量 CSV 处理**：读取气象观测 CSV，按批次生成描述，并输出结果 CSV 与 Excel 报告。
- **原始 CSV 数据预处理工具**：提供可选脚本，用于修复 caption 编码问题、翻译或记录中文片段、清理仅含坐标/日期的无效文件，并让原始数据更适合时间序列描述生成。
- **并发验证与性能评估**：在真实 API 环境下先验证 Key 连通性，再按配置并发运行多个辩论批次，统计成功/失败、延迟、并发加速比、Token 消耗、获胜专家和生成报告。
- **断点续跑**：已完成批次会保存检查点，再次运行时可跳过。
- **离线测试 + 真实 API 验证脚本**：GitHub Actions 默认运行无需 Key 的离线测试，本地可按需运行真实 API 验证流程。

### 项目结构

```text
.
├── agents/                 # 专家智能体
├── core/                   # API 客户端、数据加载、辩论引擎、调度器
├── judges/                 # 裁判智能体与评分解析
├── prompts/                # 专家和裁判提示词模板
├── utils/                  # 报告生成工具
├── data/input/             # 示例和本地输入 CSV
├── data/output/            # 生成的 Excel 报告，默认不提交
├── data/results/           # 生成的结果 CSV，默认不提交
├── data_preprocessing/     # 可选原始 CSV 数据预处理工具
├── scripts/check_api.py                    # API 连通性检查脚本
├── scripts/run_concurrent_benchmark.py     # 真实 API 并发辩论验证与性能评估
└── tests/                                  # CI 使用的离线测试
```

### 环境要求

- Python 3.9+
- 真实运行时需要兼容的 LLM API Key

安装依赖：

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

开发与测试：

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

### 配置方式

创建本地环境变量文件：

```bash
cp .env.example .env
```

编辑 `.env` 并填入你的 API Key：

```env
ZHIPU_API_KEY_1=your_real_key
ZHIPU_API_KEY_2=your_real_key_or_another_key
ZHIPU_API_KEY_3=your_real_key_or_another_key
```

不要把 `.env` 提交到 GitHub。

主配置文件是 `config/config.yaml`，其中包含接口服务、模型名称、并发参数、专家角色、裁判评分权重和数据目录等配置。

### 输入数据

将 CSV 文件放到 `data/input/`。项目已包含一个小型示例文件：

```text
data/input/sample_weather_timeseries.csv
```

默认提示词常用字段包括：

- `date`
- `LONGITUDE`
- `LATITUDE`
- `Dew_Point_C`
- `WND_Direction_deg`
- `WND_Speed_mps`
- `REM_Decoded_SLP_hPa`
- `OT`

默认会把 CSV 中所有列传给智能体。如果只想传部分列，请修改 `config/config.yaml` 中的 `data.context_columns`。

### 原始 CSV 数据预处理

可选预处理脚本位于 `data_preprocessing/`。这些脚本用于在运行主辩论流程前整理本地原始 CSV/caption 数据，不会被主程序自动执行。

| 脚本 | 功能 |
| --- | --- |
| `audit_coordinate_only_csvs_and_date_counts.py` | 预演扫描仅包含 `DATE`、`LONGITUDE`、`LATITUDE` 的 CSV，并按文件夹统计非空 `DATE` 数量。 |
| `prune_coordinate_only_csvs_and_summarize_dates.py` | 删除仅含坐标/日期的 CSV，并输出日期统计、删除清单和错误日志。 |
| `step01_repair_caption_encoding_and_translate.py` | 修复 caption 乱码/编码问题，并将常见气象、海洋中文术语翻译为英文。 |
| `step02_translate_captions_and_remove_prefixes.py` | 翻译剩余中文 caption 片段，并移除通用指令式前缀。 |
| `step03_detect_chinese_caption_segments.py` | 检测仍包含中文的 caption，并导出人工复查日志。 |
| `step04_translate_short_chinese_segments.py` | 对中文片段数少于 7 个的行进行翻译，并写入新列以便复查。 |
| `step05_compact_caption_column.py` | 将目标 caption 列中的非空值按原顺序压缩到列顶部。 |
| `step06_replace_captions_from_mapping.py` | 根据预处理阶段生成的行级映射 CSV 替换源文件中的 caption。 |

运行这些脚本前，请先检查每个文件顶部的路径常量，并备份原始数据。涉及翻译的脚本需要安装可选工具依赖：

```bash
pip install -e ".[tools]"
# 或
pip install -r requirements-preprocessing.txt
```

### 使用方法

只统计待处理批次数：

```bash
python main.py --dry-run
```

处理 `data/input/` 下全部 CSV：

```bash
python main.py
```

处理单个 CSV 文件：

```bash
python main.py --file data/input/sample_weather_timeseries.csv
```

检查 API 是否可用：

```bash
python scripts/check_api.py
```

运行真实 API 并发辩论验证与性能评估流程：

```bash
python scripts/run_concurrent_benchmark.py
```

该流程会先验证至少一个配置的 API Key 能否正常完成聊天请求；随后读取 `config/config.yaml` 中的 `benchmark` 配置，选择指定 CSV 或 `data/input/` 下的批次，并通过完整辩论引擎并发执行。运行结束后会打印成功/失败数量、总耗时、平均批次耗时、最快/最慢批次、串行耗时预估、并发加速比、各 provider 的调用次数、Token 消耗和平均延迟，并生成报告与转录文本。

如需查看每个批次的两轮专家观点、裁判评分和最终结论摘要：

```bash
python scripts/run_concurrent_benchmark.py --verbose
```

相关配置项：

- `benchmark.enabled`：是否启用该真实 API 验证脚本。
- `benchmark.concurrent_batches`：并发验证的批次数；`0` 表示使用全部可用批次。
- `benchmark.batch_size`：验证时每个辩论批次包含的行数。
- `benchmark.csv_file`：可选，指定单个 CSV 文件进行聚焦验证。

### 输出结果

以下运行产物默认不会提交到 Git：

- Excel 报告：`data/output/`
- 结果 CSV：`data/results/`
- 检查点：`data/checkpoints/`
- 日志：`logs/`

### 安全说明

- 不要提交 `.env`、API Key、私有数据集、生成结果、日志或 IDE 配置文件。
- 使用 `.env.example` 记录需要哪些环境变量。
- 任何曾经提交、上传或意外分享过的 API Key，都建议立即吊销并重新生成。
- 发布公开仓库前，请确认示例数据不包含隐私、公司内部信息或个人身份信息。

### 许可证

本项目采用 MIT License。详见 [LICENSE](LICENSE)。

## Live Validation Script / 真实 API 验证脚本

Only one original live validation workflow is retained and renamed for clarity:

- `scripts/run_concurrent_benchmark.py`: verifies API connectivity, runs configurable CSV batches in parallel through the full debate engine, reports latency/speedup/token/failure statistics, and writes reports/transcripts. It requires valid API keys and input CSV files.

Offline CI coverage lives under `tests/`, while live API behavior is validated through the benchmark script above. Raw CSV preparation utilities are organized under `data_preprocessing/` and documented in `data_preprocessing/README.md`.

本项目只保留一个原始真实 API 验证流程，并将其重命名为更清晰的脚本名：

- `scripts/run_concurrent_benchmark.py`：先验证 API 连通性，再将可配置 CSV 批次并行送入完整辩论引擎，统计延迟、加速比、Token 消耗、失败情况，并生成报告/转录文本。运行它需要有效 API Key 和输入 CSV。

离线 CI 测试保留在 `tests/` 目录，真实 API 行为统一通过上述 benchmark 脚本验证。原始 CSV 数据预处理工具统一放在 `data_preprocessing/`，并在 `data_preprocessing/README.md` 中单独说明。

