# Results

Every figure in this file is a sum or count of rows in `ledger/*.jsonl` or the harness database, made by `python scripts/export_evidence.py`. Scores and their sources are in [results/simhours-runs.md](results/simhours-runs.md).

"Billed $" is `cost_usd`, the money actually spent: on OpenRouter until Dec 16, and $0 from Dec 17 because the work ran on a Claude Code subscription. "API price $" is `api_cost_usd`, the list price Claude Code reports for each call, or the OpenRouter charge before Dec 17. "Minutes" is the sum of each call's wall time, so calls that ran in parallel count more than once.

## Summary

| Run | Scenario | Score | Billed $ | API price $ | Deliveries |
|---|---|---:|---:|---:|---:|
| Halden attempt 1 (01a279ef) | halden-trail | none stored | 2.02 | 2.02 | 47 |
| Contract check 1 (01a27e51) | factory-contract-check | 85 | 1.66 | 1.66 | 3 |
| Halden attempt 2 (01a27e79) | halden-trail | 64 | 1.89 | 1.89 | 47 |
| Halden attempt 3 (01a27ea3) | halden-trail | 76 | 2.67 | 2.67 | 47 |
| Halden, test account (01a27f89) | halden-trail | 80 | 0.00 | 0.00 | 47 |
| Contract check 2 (01a2842c) | factory-contract-check | 88 | 0.00 | 2.95 | 3 |
| Contract check 3 (01a288bd) | factory-contract-check | 88 | 0.00 | 4.17 | 3 |
| Larkspur attempt 1 (01a288df) | larkspur-pantry | 68 | 0.00 | 5.53 | 310 |
| Larkspur attempt 2 (01a28a0d) | larkspur-pantry | see results/simhours-runs.md | 0.00 | 3.90 | 311 |
| **All runs** | | | **8.25** | **24.80** | 818 |

Model and harness time over all runs: 347.8 minutes. The billed and API totals are sums of all rows, so they can differ by a cent from the sum of the rounded run totals.

## Per run and stage

| Run | Stage | Calls | Billed $ | API price $ | Minutes |
|---|---|---:|---:|---:|---:|
| Halden attempt 1 | discovery | 8 | 0.64 | 0.64 | 5.6 |
| Halden attempt 1 | examine | 2 | 0.03 | 0.03 | 2.5 |
| Halden attempt 1 | gate | 6 | 0.00 | 0.00 | 2.4 |
| Halden attempt 1 | gate-override | 2 | 0.00 | 0.00 | 0.0 |
| Halden attempt 1 | implement | 6 | 1.31 | 1.31 | 48.9 |
| Halden attempt 1 | plan | 1 | 0.05 | 0.05 | 0.4 |
| Halden attempt 1 | route | 4 | 0.00 | 0.00 | 0.0 |
| Halden attempt 1 | total | 29 | 2.02 | 2.02 | 59.8 |
| Contract check 1 | discovery | 6 | 0.25 | 0.25 | 1.7 |
| Contract check 1 | examine | 2 | 0.02 | 0.02 | 2.2 |
| Contract check 1 | gate | 5 | 0.00 | 0.00 | 0.4 |
| Contract check 1 | gate-override | 2 | 0.00 | 0.00 | 0.0 |
| Contract check 1 | implement | 5 | 1.35 | 1.35 | 31.7 |
| Contract check 1 | plan | 1 | 0.04 | 0.04 | 0.3 |
| Contract check 1 | route | 3 | 0.00 | 0.00 | 0.0 |
| Contract check 1 | total | 24 | 1.66 | 1.66 | 36.4 |
| Halden attempt 2 | base | 1 | 0.00 | 0.00 | 0.0 |
| Halden attempt 2 | discovery | 6 | 0.41 | 0.41 | 3.5 |
| Halden attempt 2 | examine | 2 | 0.03 | 0.03 | 2.7 |
| Halden attempt 2 | gate | 2 | 0.00 | 0.00 | 1.6 |
| Halden attempt 2 | implement | 3 | 1.41 | 1.41 | 8.0 |
| Halden attempt 2 | plan | 1 | 0.04 | 0.04 | 0.3 |
| Halden attempt 2 | review-checks | 1 | 0.00 | 0.00 | 0.1 |
| Halden attempt 2 | route | 1 | 0.00 | 0.00 | 0.0 |
| Halden attempt 2 | total | 17 | 1.89 | 1.89 | 16.1 |
| Halden attempt 3 | base | 1 | 0.00 | 0.00 | 0.0 |
| Halden attempt 3 | discovery | 6 | 0.47 | 0.47 | 4.0 |
| Halden attempt 3 | examine | 2 | 0.03 | 0.03 | 2.6 |
| Halden attempt 3 | gate | 6 | 0.00 | 0.00 | 6.0 |
| Halden attempt 3 | gate-override | 1 | 0.00 | 0.00 | 0.0 |
| Halden attempt 3 | implement | 4 | 2.10 | 2.10 | 11.8 |
| Halden attempt 3 | plan | 1 | 0.05 | 0.05 | 0.5 |
| Halden attempt 3 | review-checks | 3 | 0.01 | 0.01 | 1.1 |
| Halden attempt 3 | route | 2 | 0.00 | 0.00 | 0.0 |
| Halden attempt 3 | total | 26 | 2.67 | 2.67 | 26.0 |
| Halden (test account) | gate-override | 1 | 0.00 | 0.00 | 0.0 |
| Halden (test account) | repeat-change | 1 | 0.00 | 0.00 | 0.0 |
| Halden (test account) | repeat-order | 1 | 0.00 | 0.00 | 0.0 |
| Halden (test account) | total | 3 | 0.00 | 0.00 | 0.0 |
| Contract check 2 | app-read | 225 | 0.00 | 0.07 | 10.8 |
| Contract check 2 | base | 1 | 0.00 | 0.00 | 0.0 |
| Contract check 2 | discovery | 3 | 0.00 | 0.14 | 0.7 |
| Contract check 2 | examine | 2 | 0.00 | 1.47 | 9.7 |
| Contract check 2 | gate | 2 | 0.00 | 0.00 | 6.4 |
| Contract check 2 | implement | 3 | 0.00 | 1.14 | 5.3 |
| Contract check 2 | plan | 1 | 0.00 | 0.03 | 0.3 |
| Contract check 2 | repeat-order | 1 | 0.00 | 0.00 | 0.0 |
| Contract check 2 | review-checks | 1 | 0.00 | 0.10 | 0.2 |
| Contract check 2 | route | 1 | 0.00 | 0.00 | 0.0 |
| Contract check 2 | total | 240 | 0.00 | 2.95 | 33.4 |
| Contract check 3 | app-read | 925 | 0.00 | 0.15 | 50.0 |
| Contract check 3 | discovery | 4 | 0.00 | 0.13 | 1.1 |
| Contract check 3 | examine | 3 | 0.00 | 1.27 | 3.3 |
| Contract check 3 | gate | 7 | 0.00 | 0.00 | 6.4 |
| Contract check 3 | gate-override | 3 | 0.00 | 0.00 | 0.0 |
| Contract check 3 | implement | 6 | 0.00 | 1.52 | 6.3 |
| Contract check 3 | repeat-order | 1 | 0.00 | 0.00 | 0.0 |
| Contract check 3 | review-checks | 6 | 0.00 | 1.10 | 1.5 |
| Contract check 3 | route | 3 | 0.00 | 0.00 | 0.0 |
| Contract check 3 | total | 958 | 0.00 | 4.17 | 68.6 |
| Larkspur attempt 1 | app-read | 678 | 0.00 | 0.09 | 29.5 |
| Larkspur attempt 1 | discovery | 6 | 0.00 | 0.52 | 2.5 |
| Larkspur attempt 1 | examine | 2 | 0.00 | 1.42 | 6.8 |
| Larkspur attempt 1 | gate | 5 | 0.00 | 0.00 | 2.7 |
| Larkspur attempt 1 | gate-override | 2 | 0.00 | 0.00 | 0.0 |
| Larkspur attempt 1 | implement | 5 | 0.00 | 2.35 | 12.0 |
| Larkspur attempt 1 | plan | 1 | 0.00 | 0.06 | 0.3 |
| Larkspur attempt 1 | review-checks | 5 | 0.00 | 1.10 | 1.3 |
| Larkspur attempt 1 | route | 3 | 0.00 | 0.00 | 0.0 |
| Larkspur attempt 1 | total | 707 | 0.00 | 5.53 | 55.2 |
| Larkspur attempt 2 | app-read | 598 | 0.00 | 0.09 | 34.1 |
| Larkspur attempt 2 | discovery | 2 | 0.00 | 0.13 | 0.8 |
| Larkspur attempt 2 | examine | 2 | 0.00 | 1.50 | 8.4 |
| Larkspur attempt 2 | gate | 4 | 0.00 | 0.00 | 2.8 |
| Larkspur attempt 2 | gate-override | 2 | 0.00 | 0.00 | 0.0 |
| Larkspur attempt 2 | implement | 4 | 0.00 | 1.53 | 5.7 |
| Larkspur attempt 2 | repeat-order | 2 | 0.00 | 0.00 | 0.0 |
| Larkspur attempt 2 | review-checks | 4 | 0.00 | 0.65 | 0.5 |
| Larkspur attempt 2 | route | 2 | 0.00 | 0.00 | 0.0 |
| Larkspur attempt 2 | total | 620 | 0.00 | 3.90 | 52.3 |

## Per order (new product and change)

| Run | Order | Billed $ | API price $ | Model minutes |
|---|---|---:|---:|---:|
| Halden attempt 1 | halden-change-1 | 0.39 | 0.39 | 4.6 |
| Halden attempt 1 | halden-order-1 | 1.63 | 1.63 | 55.2 |
| Contract check 1 | check-change-1@ec3aa6402b49 | 0.36 | 0.36 | 7.5 |
| Contract check 1 | check-order-1@ec3aa6402b49 | 1.31 | 1.31 | 28.9 |
| Halden attempt 2 | halden-change-1@13cb8166846a | 0.38 | 0.38 | 2.9 |
| Halden attempt 2 | halden-order-1@13cb8166846a | 1.51 | 1.51 | 13.3 |
| Halden attempt 3 | halden-change-1@923222e7c291 | 0.46 | 0.46 | 3.0 |
| Halden attempt 3 | halden-order-1@923222e7c291 | 2.22 | 2.22 | 23.0 |
| Halden (test account) | halden-change-1@4035979c4b57 | 0.00 | 0.00 | 0.0 |
| Halden (test account) | halden-order-1@4035979c4b57 | 0.00 | 0.00 | 0.0 |
| Contract check 2 | check-change-1@755f4b13eaa0 | 0.00 | 0.64 | 4.6 |
| Contract check 2 | check-order-1@755f4b13eaa0 | 0.00 | 2.24 | 17.9 |
| Contract check 3 | check-change-1@f7080afadfed | 0.00 | 2.56 | 10.3 |
| Contract check 3 | check-order-1@f7080afadfed | 0.00 | 1.46 | 8.3 |
| Larkspur attempt 1 | larkspur-change-1@cdd0439b0a1e | 0.00 | 1.63 | 5.5 |
| Larkspur attempt 1 | larkspur-order-1@cdd0439b0a1e | 0.00 | 3.82 | 20.2 |
| Larkspur attempt 2 | larkspur-change-1@1a7f2fa04029 | 0.00 | 1.63 | 6.7 |
| Larkspur attempt 2 | larkspur-order-1@1a7f2fa04029 | 0.00 | 2.17 | 11.6 |

## Per delivery

| Run | Deliveries | Ticket reads | Read API price $ | API price per delivery $ | Mean answer seconds | Versions served |
|---|---:|---:|---:|---:|---:|---|
| Halden attempt 1 | 47 | 0 | 0.0000 | 0.0000 | 2.0 | 1.0.0: 27, 1.1.0: 20 |
| Contract check 1 | 3 | 0 | 0.0000 | 0.0000 | 0.0 | 1.0.0: 1, 1.1.0: 2 |
| Halden attempt 2 | 47 | 0 | 0.0000 | 0.0000 | 30.1 | 1.0.0: 47 |
| Halden attempt 3 | 47 | 0 | 0.0000 | 0.0000 | 26.7 | 1.0.0: 47 |
| Halden (test account) | 47 | 0 | 0.0000 | 0.0000 | 11.0 | 1.0.0: 24, 1.1.0: 23 |
| Contract check 2 | 3 | 225 | 0.0652 | 0.0217 | 2.2 | 1.0.0: 3 |
| Contract check 3 | 3 | 925 | 0.1487 | 0.0496 | 3.7 | 1.0.0: 1, 1.1.0: 2 |
| Larkspur attempt 1 | 310 | 678 | 0.0906 | 0.0003 | 9.0 | 1.0.0: 141, 1.1.0: 166, none: 3 |
| Larkspur attempt 2 | 311 | 598 | 0.0918 | 0.0003 | 14.0 | 1.0.0: 141, 1.1.0: 154, none: 16 |

## Routing decisions

| Time | Product | Decision | Reason |
|---|---|---|---|
| 2026-12-15T14:11:11Z | halden-trail-halden-o | gate failed 19/26; next builder openrouter/deepseek/deepseek-v4.1-flash-1017 | retry on the same tier with the failing rules |
| 2026-12-15T14:28:46Z | halden-trail-halden-o | gate failed 23/26; next builder openrouter/anthropic/claude-sonnet-5.5 | step up after repeated gate failure |
| 2026-12-15T14:42:09Z | halden-trail-halden-o | gate failed 7/9; next builder openrouter/deepseek/deepseek-v4.1-flash-1017 | retry on the same tier with the failing rules |
| 2026-12-15T14:42:36Z | halden-trail-halden-o | gate failed 7/9; next builder openrouter/anthropic/claude-sonnet-5.5 | step up after repeated gate failure |
| 2026-12-16T10:24:15Z | contract-check-shop-a6402b49 | gate failed 10/29; next builder openrouter/anthropic/claude-haiku-5.5 | retry on the same tier with the failing rules |
| 2026-12-16T10:30:26Z | contract-check-shop-a6402b49 | gate failed 10/29; next builder openrouter/anthropic/claude-haiku-5.5 | retry on the same tier with the failing rules |
| 2026-12-16T10:43:50Z | contract-check-shop-a6402b49 | gate failed 13/33; next builder openrouter/anthropic/claude-haiku-5.5 | retry on the same tier with the failing rules |
| 2026-12-16T11:04:58Z | halden-trail-8166846a | gate failed 27/28; next builder openrouter/anthropic/claude-sonnet-5.5 | retry on the same tier with the failing rules |
| 2026-12-16T11:57:03Z | halden-trail-22e7c291 | gate failed 26/29; next builder openrouter/anthropic/claude-sonnet-5.5 | retry on the same tier with the failing rules |
| 2026-12-16T12:01:01Z | halden-trail-22e7c291 | gate failed 28/29; next builder openrouter/anthropic/claude-sonnet-5.5 | retry on the same tier with the failing rules |
| 2026-12-17T13:35:52Z | contract-check-shop-4b13eaa0 | gate failed 32/35; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T10:46:32Z | contract-check-shop-0afadfed | gate failed 71/74; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T10:53:29Z | contract-check-shop-0afadfed | gate failed 78/88; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T10:57:46Z | contract-check-shop-0afadfed | gate failed 89/94; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T11:30:41Z | larkspur-pantry-439b0a1e | gate failed 22/36; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T11:33:00Z | larkspur-pantry-439b0a1e | gate failed 27/36; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T11:58:25Z | larkspur-pantry-439b0a1e | gate failed 36/56; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T16:57:47Z | larkspur-pantry-2fa04029 | gate failed 33/39; next builder claude-code/sonnet | retry on the same tier with the failing rules |
| 2026-12-18T17:26:25Z | larkspur-pantry-2fa04029 | gate failed 46/54; next builder claude-code/sonnet | retry on the same tier with the failing rules |

## Rule coverage (test names that name a rule, plus COVERAGE.json)

| Product | Rules | Checks | Money-marked checks | Rules with no check |
|---|---:|---:|---:|---|
| contract-check-shop-0afadfed | 10 | 88 | 82 | R3 |
| contract-check-shop-4b13eaa0 | 9 | 54 | 49 | R3 |
| contract-check-shop-a6402b49 | 12 | 33 | 22 | R3, R5, R6, R7, R8 |
| halden-trail-22e7c291 | 11 | 36 | 20 | none |
| halden-trail-8166846a | 15 | 28 | 14 | none |
| halden-trail-halden-o | 14 | 9 | 8 | R3, R4, R7, R8, R9, R11, R12 |
| larkspur-pantry-2fa04029 | 18 | 52 | 35 | none |
| larkspur-pantry-439b0a1e | 17 | 56 | 36 | R3, R4, R6, R12, R13, R14, R15, R16 |

## Routing changes, with reason and effect

**1. Cheap builder first, then step up (Dec 15, Halden attempt 1).** Reason: try the cheap model first and pay for the strong one only when the gate keeps failing. The ledger shows the effect in `halden-order-1`:

| Attempt | Builder | Billed $ | Minutes | Gate after |
|---|---|---:|---:|---|
| 1 | deepseek-v4.1-flash | 0.06 | 25.0 (timed out at 1500 s) | 19/26 |
| 2 | deepseek-v4.1-flash | 0.05 | 17.5 | 23/26 |
| 3 | claude-sonnet-5.5 | 0.99 | 5.3 | 25/26 (released by override) |

The cheap builder cost $0.11 for two attempts and 42.5 minutes and still failed 3 checks. One strong attempt cost $0.99 and took 5.3 minutes.

**2. Strong builder from the first attempt (from Dec 16).** Reason: change 1 showed that the cheap tier cost almost no money but took most of the time, and a change order has a 15-minute limit. Effect: in Halden attempt 2 the first build took 8.0 minutes of implement time and passed 27/28, and the version released at 28/28. Halden attempt 1 had spent 48.9 implement minutes.

**3. All stages from OpenRouter to a Claude Code subscription (Dec 17).** Reason: the OpenRouter credit ran out during Halden attempt 1's change order (the ledger row at 14:42:39 on Dec 15 shows a 402 error from the builder), and the subscription costs nothing extra per call. Effect: billed cost went from $1.66 to $2.67 per run (4 runs, $8.25) to $0.00 per run (4 runs). At list price the later runs cost $2.95 to $5.53, because they also used a stronger examiner (change 4) and the product read each ticket with a model.

**4. Examiner from gpt-6-luna-pro to Claude Opus (Dec 17).** Reason: with every stage on the subscription, the builder is Sonnet, and the examiner must be a different model from the builder. Opus is the other strong model on the subscription. Effect: examine cost went from $0.02 to $0.03 per run to $1.27 to $1.50 per run (API price). Checks per product went from 9 to 36 to 52 to 88 (the coverage table above), and the rules with no check went to none on the last Larkspur run.

## Gaps in these figures

- Before Dec 17 the product apps read tickets through OpenRouter directly, and those calls are not in the ledger. So the Halden and Contract check 1 runs show no ticket-read cost per delivery.
- Halden attempt 1 has no stored score; Sim Hours did not store it.
- The no-cost run (Halden, test account) reused attempt 3's build; its $0.00 does not include what that build cost.
