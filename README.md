# Delivery harness

This harness takes a client's order over the Sim Hours factory contract and delivers a running product. It asks the client's people what they need and writes the rules down as a mold. Coding agents build the product in its own GitHub repository. The harness tests each version against checks the builders cannot read, deploys it, and serves the client's traffic. Change orders go through the same path, and the new version takes over while the old one keeps serving.

Read [DESIGN.md](DESIGN.md) for how it works, [RELEASES.md](RELEASES.md) for every version it released, [RESULTS.md](RESULTS.md) for cost, time and scores, and [CLAIMS.md](CLAIMS.md) for what I claim and the gaps I know about.

## Start it

Requirements: Linux with systemd, Python 3.12, [uv](https://docs.astral.sh/uv/), the Claude Code CLI signed in, and `bwrap` and `socat` in `tools/bin/`.

1. `uv sync`
2. Put your settings in `.env` (never committed): `SIMHOURS_RELAY_URL`, `SIMHOURS_RELAY_KEY` and `SIMHOURS_ENDPOINT_ID` for the relay endpoint; `GITHUB_APP_ID` and `GITHUB_APP_ORG`, with the App's private key in `secrets/github-app.pem`; `OPENROUTER_API_KEY` only if you run with `BACKEND=openrouter`.
3. `./run.sh` starts the harness as a user service that restarts itself. `./run.sh status` and `./run.sh stop` do what they say.
4. `NO_LLM=1 ./run.sh` starts it in no-cost mode: it serves a repeated order from an earlier release and calls no model.

Other settings: `BACKEND` (`claude-code`, the default, or `openrouter`), `BUILDER_MODEL`, `CHANGE_LIMIT_S` (900), `ORDER_BUDGET_USD`, `GITHUB_REPOS_PRIVATE` (1).

Tests of the harness itself: `uv run pytest tests`.

To rebuild the evidence: `python scripts/export_evidence.py` writes `deliveries/` and prints the tables in RESULTS.md. `python scripts/cost_report.py <run id>` prints the cost of one run by stage and by model.

## Harnesses and models

| Stage | Harness | Model from Dec 17 (`BACKEND=claude-code`) | Model Dec 15 to 16 (`BACKEND=openrouter`) |
|---|---|---|---|
| Discovery questions and the mold | direct model call | Claude Sonnet | anthropic/claude-sonnet-5.5 |
| Issue plan | direct model call | Claude Sonnet | anthropic/claude-sonnet-5.5 |
| Build (implement issues) | Claude Code (`claude -p`, in its sandbox) | Claude Sonnet | pi coding agent: deepseek-v4.1-flash first, then claude-sonnet-5.5 |
| Holdout checks (examiner) | direct model call | Claude Opus | openai/gpt-6-luna-pro |
| Review of failing checks | direct model call | Claude Opus | openai/gpt-6-luna-pro |
| Gate | pytest in a bubblewrap sandbox | none | none |
| Reading customer text inside the product | loopback gateway to Claude Code | Claude Haiku | anthropic/claude-haiku-5.5 |

From Dec 17 every model call ran on a Claude Code subscription. For each call the ledger records the list price that Claude Code reports, as `api_cost_usd`, so RESULTS.md can say what the same work would cost on the API. `cost_usd` is what was billed.

## Repositories

- This repository: the harness, its evidence, and copies of the checks (`checks/`) and molds (`molds/`).
- Product repositories: one per product, made by the GitHub App `abdi-delivery-harness` in the organization `abdi-personal-lab`. Each holds the product code, its mold under `mold/`, one issue per piece of work, and one commit per build step.

## Credits

- Sim Hours and the factory contract: 10 Academy.
- Claude Code and the Claude models: Anthropic. The pi coding agent: Mario Zechner. Models on OpenRouter: their providers.
- Python libraries: httpx, mcp, PyJWT, cryptography, pytest, pytest-xdist, pytest-asyncio, PyYAML.
- Sandboxing: bubblewrap and socat.
