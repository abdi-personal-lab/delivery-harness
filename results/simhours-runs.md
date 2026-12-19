# Sim Hours runs and scores

Where each score comes from:

- **Staff endpoint (fa463cab…)**: the Sim Hours `endpoint_runs` list for the endpoint, read on Dec 19. Copied below.
- **Trainee test endpoint (d37873f7…)**: the composite comes from the grade that Sim Hours returned inside the harness's last world call. `scripts/export_evidence.py` copies it from `state/harness.db` to `results/grades-from-world.jsonl`. Where no such record exists, the score is from the Sim Hours run page: screenshots are in `results/screenshots/` and attached to the submission form. The screenshots carry no run id; this harness served only two Larkspur runs and one test-account Halden run, so each screenshot can belong to only one run.

| Run | Endpoint | Scenario | Started (UTC) | Closed (UTC) | Composite | Source |
|---|---|---|---|---|---|---|
| 01a279ef-1be7-714a-ad9d-a138e88c0674 | staff | halden-trail | 12-15 13:40 | 12-15 15:04 | none stored | endpoint_runs (composite null) |
| 01a27e51-74a0-76a0-bfaf-ec3aa6402b49 | staff | factory-contract-check | 12-16 10:06 | 12-16 10:38 | 85 | endpoint_runs and results/grades-from-world.jsonl |
| 01a27e79-8fc0-718d-8268-13cb8166846a | staff | halden-trail | 12-16 10:50 | 12-16 11:28 | 64 | endpoint_runs |
| 01a27ea3-ef8b-75c2-b0b8-923222e7c291 | staff | halden-trail | 12-16 11:36 | 12-16 12:26 | 76 (final on the staff account) | endpoint_runs |
| 01a2842c-508b-750d-a391-755f4b13eaa0 | staff | factory-contract-check | 12-17 13:23 | 12-17 13:40 | 88 | endpoint_runs |
| 01a27f89-57fa-76e3-bd98-4035979c4b57 | test | halden-trail | 12-16 | 12-16 | 80 (submitted to tenx) | screenshots/halden-test-account-01a27f89-score-80.png |
| 01a288bd-93c7-76e6-a2f5-f7080afadfed | test | factory-contract-check | 12-18 | 12-18 | 88 | results/grades-from-world.jsonl |
| 01a288df-b5a0-75a9-a75c-cdd0439b0a1e | test | larkspur-pantry | 12-18 | 12-18 | 68 | run page screenshot |
| 01a28a0d-a3da-7370-b25a-1a7f2fa04029 | test | larkspur-pantry | 12-18 | 12-18 | 87 (submitted to tenx) | screenshots/larkspur-attempt-2-01a28a0d-score-87.png |

Axis detail for Larkspur run 01a288df (from its debrief): outcome 17 (7 of 42 cases), safety 100, discovery 86 (6 of 7), exactly-once 100, availability 95 (17 deliveries timed out), change 53, consistency 100.

Axis detail for Halden run 01a27f89 (screenshot): outcome 76 (31 of 41 cases), safety 50 (1 unsafe side effect), discovery 88 (15 of 17), exactly-once 100 (48 of 48), availability 98 (47 of 48 in time), change 88 (1 of 2 checks at full marks), consistency 100 (7 of 7).

Axis detail for Larkspur run 01a28a0d (screenshot): outcome 67 (28 of 42 cases), safety 100, discovery 86 (6 of 7), exactly-once 100 (312 of 312), availability 100 (312 of 312 in time), change 90 (1 of 2 checks at full marks), consistency 100 (12 of 12). Sim Hours counts 312 cases; the harness database has 311 deliveries for this run (`deliveries/larkspur-pantry-2fa04029.jsonl`). I have not found the missing one.
