# Security Policy / 安全策略

## Supported versions

This project is currently in early development. Security fixes should target the latest `main` branch.

## Reporting a vulnerability

Please do not open a public issue containing secrets, private data, or exploit details. Contact the project maintainer privately, or open a minimal issue that does not disclose sensitive details.

## Secret handling

- Store API keys only in `.env` or your deployment secret manager.
- Commit `.env.example`, not `.env`.
- Rotate any key that has been committed, uploaded, or shared by mistake.
- Review generated reports and transcripts before publishing them.

---

## 中文说明

当前项目处于早期开发阶段，安全修复应优先面向最新 `main` 分支。

请不要在公开 issue 中粘贴密钥、私有数据或可被利用的细节。可以私下联系维护者，或只提交不包含敏感信息的最小问题描述。

密钥处理建议：

- API Key 只放在 `.env` 或部署平台的密钥管理中。
- 提交 `.env.example`，不要提交 `.env`。
- 曾经误提交、上传或分享过的 Key 应立即轮换。
- 发布生成的报告和转录文本前，请先检查是否包含敏感信息。
