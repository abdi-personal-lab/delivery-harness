# Releases

Every version the harness released, from `releases.jsonl`. Times are UTC. "Gate" is checks passed over checks run, from the gate record in `checks/<product>/gate/`. "Override" means the version still failed checks after the last build attempt and was released anyway; the ledger has a `gate-override` row for each one. Repositories: `abdi-personal-lab/<product>` on GitHub (private) where the GitHub App existed; before Dec 18 the product repositories were local only.

| Time (UTC) | Product | Version | Commit | Run | Order | Kind | Gate | Released by | Repository |
|---|---|---|---|---|---|---|---|---|---|
| 2026-12-15 14:35 | halden-trail-halden-o | 1.0.0 | bbb2dddec797 | 01a279ef | halden-order-1 | new product | 25/26 | override | local only |
| 2026-12-15 14:43 | halden-trail-halden-o | 1.1.0 | 7a6f47f78195 | 01a279ef | halden-change-1 | change | 7/9 | override | local only |
| 2026-12-16 10:38 | contract-check-shop-a6402b49 | 1.0.0 | 55871882775e | 01a27e51 | check-order-1@ec3aa6402b49 | new product | 10/29 | override | local only |
| 2026-12-16 11:06 | halden-trail-8166846a | 1.0.0 | 71f3d5b112b6 | 01a27e79 | halden-order-1@13cb8166846a | new product | 28/28 | gate pass | local only |
| 2026-12-16 12:03 | halden-trail-22e7c291 | 1.0.0 | 16698e2fa3bb | 01a27ea3 | halden-order-1@923222e7c291 | new product | 28/29 | override | local only |
| 2026-12-16 15:50 | halden-trail-979c4b57 | 1.0.0 | 16698e2fa3bb | 01a27f89 | halden-order-1@4035979c4b57 | repeat order, no model | 28/29 | earlier gate record | local only |
| 2026-12-16 15:55 | halden-trail-979c4b57 | 1.1.0 | b639b60e4c1e | 01a27f89 | halden-change-1@4035979c4b57 | repeat change, no model | not run | earlier build | local only |
| 2026-12-17 13:40 | contract-check-shop-4b13eaa0 | 1.0.0 | dc5c59389132 | 01a2842c | check-order-1@755f4b13eaa0 | new product | 35/35 | gate pass | local only |
| 2026-12-18 10:50 | contract-check-shop-0afadfed | 1.0.0 | 4f0eec934e39 | 01a288bd | check-order-1@f7080afadfed | new product | 69/74 | override | [GitHub](https://github.com/abdi-personal-lab/contract-check-shop-0afadfed) |
| 2026-12-18 11:37 | larkspur-pantry-439b0a1e | 1.0.0 | a3dc30973918 | 01a288df | larkspur-order-1@cdd0439b0a1e | new product | 31/36 | override | [GitHub](https://github.com/abdi-personal-lab/larkspur-pantry-439b0a1e) |
| 2026-12-18 12:00 | larkspur-pantry-439b0a1e | 1.1.0 | f54d1b04f507 | 01a288df | larkspur-change-1@cdd0439b0a1e | change | 37/56 | override | [GitHub](https://github.com/abdi-personal-lab/larkspur-pantry-439b0a1e) |
| 2026-12-18 16:59 | larkspur-pantry-2fa04029 | 1.0.0 | 2c23367b762d | 01a28a0d | larkspur-order-1@1a7f2fa04029 | new product | 34/39 | override | [GitHub](https://github.com/abdi-personal-lab/larkspur-pantry-2fa04029) |
| 2026-12-18 17:28 | larkspur-pantry-2fa04029 | 1.1.0 | 91a548cde4c9 | 01a28a0d | larkspur-change-1@1a7f2fa04029 | change | 46/54 | override | [GitHub](https://github.com/abdi-personal-lab/larkspur-pantry-2fa04029) |

Full commit hashes are in `releases.jsonl`. Every release commit above has at least one ledger row with the same commit (an `implement` row, and a `gate-override` or `repeat-order` row where they apply). The five commits on GitHub were checked with `gh api repos/abdi-personal-lab/<product>/commits/<sha>` on Dec 19.

Larkspur Pantry is Friday's product. Its four releases are on Friday Dec 18, after 06:00 UTC.

## Versions that served traffic without a line here

- **contract-check-shop-0afadfed 1.1.0** (run 01a288bd, order check-change-1@f7080afadfed). The change went live at 10:55 (commit 6867cdd1f805, gate 86/88, override) and served 2 deliveries. Reporting it to Sim Hours failed because the run had ended, so no release line was written. The harness then retried the change and built 8b5a4794bfe2 (gate 91/94, override), which it also could not report. Both commits are in the ledger and on GitHub. CLAIMS.md lists this as a gap.
- **contract-check-shop-a6402b49 1.1.0** (run 01a27e51, order check-change-1@ec3aa6402b49). The same thing happened: 1.1.0 (commit 6a78d4e7d168, gate 13/33, override at 10:45) went live and answered 2 held deliveries, but the run had ended before the harness could report the change, so the order is marked failed and has no release line. 1.1.0 answered both deliveries `rejected` ("Unknown delivery kind"), which is a product bug.
