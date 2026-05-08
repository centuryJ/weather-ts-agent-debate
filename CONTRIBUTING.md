# Contributing / 贡献指南

Thank you for your interest in contributing.

## Development setup

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

## Pull request checklist

- Do not commit `.env`, API keys, private datasets, generated outputs, logs, or IDE metadata.
- Add or update tests for behavior changes when possible.
- Keep sample data small and non-sensitive.
- Document new configuration options in `README.md` and `config/config.yaml`.

---

感谢你的贡献。

## 开发环境

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

## 提交前检查

- 不要提交 `.env`、API Key、私有数据、运行输出、日志或 IDE 配置。
- 修改行为时尽量补充或更新测试。
- 示例数据应保持小型且无敏感内容。
- 新增配置项请同步更新 `README.md` 和 `config/config.yaml`。
