# GitHub Release Guide / GitHub 发布指南

Recommended repository name: `weather-ts-agent-debate`

## Before pushing

1. Rotate any API key that was ever stored in `.env`, uploaded, or shared.
2. Confirm `.env` is not present in this folder.
3. Confirm private datasets and generated outputs are not present.
4. Run tests:

```bash
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
```

## Create and push with GitHub CLI

```bash
cd weather-ts-agent-debate

git init
git add .
git commit -m "Initial open-source release"

gh repo create weather-ts-agent-debate --public --source=. --remote=origin --push
```

## Create and push without GitHub CLI

Create an empty public repository named `weather-ts-agent-debate` on GitHub, then run:

```bash
cd weather-ts-agent-debate

git init
git add .
git commit -m "Initial open-source release"

git branch -M main
git remote add origin https://github.com/<your-username>/weather-ts-agent-debate.git
git push -u origin main
```

## After pushing

- Check the Actions tab and confirm CI passes.
- Add repository topics such as `weather`, `time-series`, `multi-agent`, `llm`, `meteorology`.
- Add a short GitHub description: `Multi-agent debate framework for faithful weather time-series descriptions.`
- Optional: create a first release tag.

```bash
git tag v0.1.0
git push origin v0.1.0
```
