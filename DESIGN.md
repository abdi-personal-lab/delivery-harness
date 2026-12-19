# Design

One Python process (`harness/main.py`) runs everything: the front door that Sim Hours talks to, the pipeline that turns an order into a release, and the runtime that keeps each released version running. State is in SQLite (`state/harness.db`), cost and time are in the ledger (`ledger/*.jsonl`), and every release is a line in `releases.jsonl`.

```
Sim Hours relay ──> front door ──> pipeline: discovery → mold → repo + issues → build ⇄ gate ← checks (examiner)
                       │                                                           │
                       └── deliveries ──> runtime: live version per product <──────┘ deploy, switch
```

## Front door (`harness/frontdoor.py`)

The harness has no public address. It long-polls the Sim Hours relay (`endpoint_inbox_next`) with three pollers, each on its own connection, and answers with `endpoint_reply`. It handles an item before it acknowledges it, so a slow acknowledgement never delays an answer (`_ack_and_handle`).

Tools it serves: `describe`, `submit_order`, `order_status` and `deliver`. Webhooks (`approval.decided`, `refund.settled`) arrive as relay items and go to the live version of their product.

**Repeated request_id.** `deliver` stores each request under its request_id, scoped to the Sim Hours run (`store.scoped`), with `insert or ignore`. A repeat returns the first stored answer and changes nothing. The scope matters because Sim Hours reuses request ids from one run to the next; without it, a new run would get an old run's answers.

**Deadline.** A delivery is graded against 60 s. If the product has not answered after 0.7 × 60 s, the front door answers `deferred` and finishes the work in the background (`_finish`). The final answer is stored under the same request_id.

## Discovery and molds (`harness/discovery.py`)

1. Read the order, the client's people and the world's tools (`gather_context`).
2. Three rounds of questions to the people (`ask_person`, at most 60 per order). Each question has a reason. Round 3 confirms what earlier answers left open.
3. Call the world's read tools once to record real data shapes (`discovery:samples`).
4. Write the mold (`write_mold`): purpose, success, and numbered rules. Each rule has a source (the order, a named person with a quote, or `default: harness`). A default is marked `yes` with the reason it was chosen.

Every question and answer is logged to `conversations/<product>/<order>.jsonl`. The mold goes into the product repository under `mold/` (`MOLD.md` for people, `mold.json` for the builders). A copy of each mold is in `molds/<product>/` here.

A change order does not start over. `patch_mold` changes only the rules the change touches, asks the people about new gaps, and keeps the rest.

## Product repository, issues and commits (`harness/build.py`, `harness/github_app.py`)

The harness acts as the GitHub App `abdi-delivery-harness`. For each new product it:

- creates the repository in the organization (`create_repo`, private by default);
- opens one issue per piece of work from the plan (`plan_issues`, `Product.issue`);
- commits as `delivery-harness[bot]`; every commit message names its issues, run, order, stage and model, for example `Implement #2 (run 01a28a0d-…, order larkspur-change-1@…, stage implement, sonnet)`;
- pushes after each commit (`github_app.push`).

No person creates a repository, opens an issue or writes a commit in a product repository.

## Build (`build.implement`, `harness/claude_code.py`)

A builder is a coding agent (Claude Code with `claude -p`). It runs in Claude Code's sandbox with the only readable folder being a copy of the product repository: `denyRead` covers my home folder, `/tmp` and `/var/tmp`. It cannot read the checks, the ledger or the conversations. It reaches the world only through a file mailbox in its repository (`.world/*.req` and `*.res`), which the harness answers with read-only calls.

The product app is a small template (`templates/app/`) with a contract (`APP_CONTRACT.md`) the builder must keep: the HTTP routes the runtime calls, how to call world tools, and how to use the model gateway.

## Checks and the gate

**Where the checks live.** In `work/checks/<product>/`, a separate git repository per product, outside every builder's sandbox. It is never pushed to a product repository. A copy of each is in `checks/<product>/` here, with its gate records (`gate/<version>-<time>.json`), its rule map (`COVERAGE.json`) and the examiner's reviews (`REVIEWS.jsonl`).

**Examiner** (`build.examine`). A different model from the builders (Opus on Claude Code; gpt-6-luna-pro on OpenRouter) reads the mold and the recorded data shapes and writes pytest checks against a fake world (`runtime/fakeworld.py`). Each check names the rule it covers. Checks that move money are marked `@pytest.mark.money`. Checks that a later change makes wrong go into `OBSOLETE.json`.

**Gate** (`build.gate`). The harness exports the released commit and runs every check in a bubblewrap sandbox, 12 in parallel. Then it runs the money checks a second time (`repeats: 2` in each gate record), so a money check that passes once by luck does not pass the gate.

**Review** (`build.review_checks`). When checks fail, the examiner reviews each failure against the mold. A check that contradicts the mold is fixed in the checks repository. A real failure goes back to the builder with the rule it breaks (`failure_feedback`).

**Override.** After the last build attempt, if checks still fail, the harness releases the best version so the client is not left with nothing. The ledger records this as `gate-override` with the count of failing checks. RELEASES.md shows which releases went out this way.

## Deployment, traffic and the change-over (`harness/runtime.py`, `pipeline.change`)

Each version runs as its own process on a loopback port, from an exported copy of its commit. The runtime starts it, waits for `/health`, then calls `switch`.

**Routing by version.** The runtime keeps one live version per product. `forward` sends each delivery to the live version and returns the version that served it, which the front door stores as `served_by_version`.

**Switch.** `switch` moves the live pointer to the new version in one step. The old version keeps running until its in-flight requests finish (`_retire` waits up to 600 s, then 5 s more for webhooks), then stops. A delivery that arrives during the switch goes to whichever version is live at that moment and is attributed to it.

**Hold during a change order.** While a change order is being built (at most `CHANGE_LIMIT_S`, 900 s), new deliveries for that product are answered `deferred` with "held while a policy change goes live", and are kept in arrival order. When the change goes live, or the limit passes, `release_held` gives them to the live version. So a ticket that arrives after the change is announced is decided under the new rules. The cost: those deliveries are answered later.

**Restart.** After a restart, `restore_live` starts each product's last live version again.

## Routing and cost

**Per stage.** The model for each stage is fixed in `harness/llm.py` (`MODELS`), and the README lists it. The examiner is always a different model from the builder.

**Builder tiers.** The pipeline routes each build attempt (`pipeline._build_and_gate`). On the OpenRouter backend it starts with a cheap builder (deepseek-v4.1-flash), retries once on the same tier with the failing rules, then steps up to claude-sonnet-5.5. Each decision is a `route` row in the ledger with its reason.

**Backend.** On Dec 17 I moved every stage from OpenRouter to a Claude Code subscription (`BACKEND=claude-code`). RESULTS.md shows the reason and the effect.

**Budget.** Before each new build attempt, the pipeline sums the order's ledger rows (`pipeline.spent`, list price). At `ORDER_BUDGET_USD` ($8 on Claude Code, $2.50 on OpenRouter) it makes no further attempt and records why.

**Repeat orders.** If an order has the same client and request text as an earlier one, the harness asks the people the same questions again (`_repeat_order`). If every number in the answers is unchanged, it starts from the earlier mold, code and checks and applies only the lessons learned since. In no-cost mode it releases the earlier build without calling a model. If the recorded data shapes changed, it writes new checks for the new shapes and gates the earlier build on them.

## Ledger (`harness/ledger.py`)

One JSON line per model call or harness step: time, product, run, order, stage, harness, model, tokens, `cost_usd` (billed), `api_cost_usd` (list price), seconds, outcome and commit. `scripts/export_evidence.py` and `scripts/cost_report.py` compute every figure in RESULTS.md from these rows.
