# Claims

Each claim names the file that backs it. The known gaps follow, then a note to the client.

## What I claim

1. **The harness, not a person, makes the product repositories, issues and commits.** It signs in as the GitHub App `abdi-delivery-harness` (`harness/github_app.py`: `create_repo`, `create_issue`, `push`) and commits as `delivery-harness[bot]` (`harness/build.py`, `GIT_ENV` and `Product.commit`). Every commit message names its issues, run, order, stage and model. See the three repositories linked in RELEASES.md.
2. **Every mold rule has a source, and every default is marked with its reason.** See the Source and Default columns in `molds/*/MOLD.md`. The questions and answers behind them are in `conversations/<product>/<order>.jsonl`.
3. **The builders cannot read the checks.** The checks live in `work/checks/<product>/`, outside the builder's sandbox (`harness/build.py`, top of file). The sandbox settings deny reads of my home folder, `/tmp` and `/var/tmp` and allow only the product repository copy (`harness/claude_code.py`, `denyRead` and `allowRead`). A copy of every checks repository is in `checks/` here.
4. **Money-moving checks run twice at the gate.** `harness/build.py`, `gate`: the second pass selects `-m money`. Every gate record in `checks/*/gate/*.json` has `"repeats": 2`.
5. **A repeated request_id gets the first answer and changes nothing.** `harness/frontdoor.py`, `deliver`: stored with `insert or ignore` under the request_id, scoped to the run (`harness/store.py`, `scoped`).
6. **Every delivery is attributed to the version that served it.** `harness/runtime.py`, `forward` returns the version, and `deliver` stores it. See `served_by_version` in `deliveries/*.jsonl` and the version counts in RESULTS.md.
7. **The switch to a new version does not stop the old one mid-request.** `harness/runtime.py`, `switch` and `_retire`: the old version keeps running until its in-flight requests finish.
8. **Every release commit matches a ledger row.** RELEASES.md, checked against `ledger/*.jsonl` by commit hash.
9. **Cost and time per stage, per order (new product and change) and per delivery add up from the ledger.** RESULTS.md, made by `scripts/export_evidence.py`.
10. **Each routing change has a reason and a measured effect.** RESULTS.md, "Routing changes".
11. **Scores:** Halden 76 (staff account, final) and 80 (test account, submitted); contract check 85, 88 and 88; Larkspur 68 (attempt 1) and 87 (attempt 2, submitted). Sources in `results/simhours-runs.md`, `results/grades-from-world.jsonl` and `results/screenshots/` (also attached to the submission form).

## Known gaps

1. **The gate does not stop a release after the last attempt.** Only 2 of the 13 release lines passed the gate. The other 11 went out by override or reused an earlier build (`releases.jsonl`, `gate_pass`; `gate-override` rows in the ledger). I chose to give the client a working version with known failing checks rather than nothing, and the ledger records each override with the number of failing checks.
2. **No record of planted bugs.** I never ran the checks against deliberately broken versions, so I cannot show which bugs they catch.
3. **Some rules have no check on earlier products.** The coverage table in RESULTS.md lists them, for example 7 of 14 rules in Halden attempt 1 and R3 in every contract-check run. The last Larkspur run has a check for every rule.
4. **Larkspur outcome is the weakest axis.** Attempt 1 got 7 of 42 cases right and attempt 2 got 28 of 42 (`results/simhours-runs.md`). In attempt 2, 45 of 311 delivery summaries say the product could not find a meal price (`deliveries/larkspur-pantry-2fa04029.jsonl`), so those tickets went to a person instead of being refunded.
5. **Holding deliveries during a change costs answer time.** In Larkspur attempt 2, 35 deliveries were held while the change was built and 21 were answered `deferred` (`deliveries/larkspur-pantry-2fa04029.jsonl`). Larkspur attempt 1 lost availability points for 17 late answers.
6. **Two change versions served traffic without a release line.** Contract check 1 and 3: the run ended before the harness could report the change. RELEASES.md gives the commits and gate counts from the ledger.
7. **Some product and checks repositories are local only.** Products built before Dec 18 have no GitHub repository, and no checks repository is on GitHub. Copies of the checks and molds are in this repository.
8. **Ticket-read cost before Dec 17 is missing.** The product apps called OpenRouter directly and did not write ledger rows.
9. **One unsafe side effect in the submitted Halden run.** Safety scored 50 in run 01a27f89 (`results/screenshots/halden-test-account-01a27f89-score-80.png`). The debrief does not name the case, and I have not traced it.
10. **Sim Hours counts one more Larkspur delivery than the harness stored** (312 against 311 in attempt 2, `results/simhours-runs.md`).
11. **A change order can be built twice.** In contract check 3 the first change went live, reporting it failed, and the harness built the change again (RELEASES.md). The retry now checks for `run_ended` and a recorded release first, but it did not check for a version already switched live.

## Note to the client (Larkspur Pantry)

Your box desk is live as version 1.1.0, with your Tuesday 12:00 Thursday cutoff, Aoife's approval on missing-item refunds over €20, and card refunds for spoiled items with a photo. The rules and where each came from are in its mold; rules marked "default" are ones nobody answered, with the reason for the choice. Please confirm those first: R4 (out-of-stock swap), R5 (cancel), R6 (pause without a resume week), R12 to R16 (illness, chargeback, refund retries, gift and final-sale orders, kitchen failure) and R18.

Two things to know before you rely on it. It cannot yet read the price of some meals (whole boxes and extras), and it sends those refunds to your team instead of guessing; about 1 ticket in 7 in our last test. And 8 of its 54 checks still fail on the change you ordered, including Aoife's approval for damaged items over €20 and Tomás-only approval for office orders. Until those pass, check refunds over €20 by hand in #accounts.
