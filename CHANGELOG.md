# Changelog

## 0.1.2 - Data preprocessing rename

- Renamed `data_fix/` to `data_preprocessing/` to better describe its role in preparing raw CSV files for the weather time-series pipeline.
- Renamed preprocessing scripts according to their actual functions, including coordinate-only CSV auditing/pruning, caption encoding repair, Chinese segment detection/translation, caption compaction, and mapping-based caption replacement.
- Added `data_preprocessing/README.md` and expanded the bilingual README with preprocessing workflow documentation.
- Added `requirements-preprocessing.txt` for optional translation-related utilities.

## 0.1.1 - Repository cleanup

- Renamed the original live concurrent validation script to `scripts/run_concurrent_benchmark.py` to describe its real purpose.
- Removed redundant root-level manual test scripts from the public release.
- Added explanatory comments/docstrings to executable scripts.
- Renamed live validation configuration from `test` to `benchmark`.

## 0.1.0 - 2026-05-07

- Initial open-source cleanup.
- Added safe `.env.example`, `.gitignore`, MIT license, bilingual README, contribution and security docs.
- Added offline tests and GitHub Actions CI.
- Sanitized local IDE, cache, output, and secret files from the release package.
- Fixed checkpoint retention so completed batches can be skipped and reported after reruns.
