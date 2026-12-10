# Proposal: gh-identity-owed-rows-1667

Issue: #1667 · #1671 · #1685 · #1721 · #1701 · #1687
PR: #1911

## Why

Six landed guards ship registered in `make test` but invisible from the rulebook: the failure-output and proven-identity pins of the rebase seam (#1646/#1667), the `gh api --jq` surface scan of the field contract (#1671/#1685/#1721), and the two credential guards of the merged-PR closure proof (#1687/#1701). Every one of them landed by a headless leg, which cannot write the protected rulebook (rule 3c), so their rows became owed-row ledger items #1667/#1671/#1685/#1721/#1701/#1687 — all OUTSTANDING in `make owed-rows-check` today. The owner directive of 2026-12-10 granted full permissions to complete the repository's PRs and issues; this attended run is the rule-3c sign-off.

## What Changes

- `AGENTS.md` §6s: the push-identity sentence corrected — the `push identity:` line a rebase prints is LOCAL intent, NOT evidence; the seam asserts the PROVEN identity (`push_identity_proved=`) read from GitHub's own run record; the credential scope stays the owner's ruling (rule 6v).
- `AGENTS.md` §8's EXISTING rows extended IN PLACE: the `tests/test_auto_merge_rebase.py` row gains #1667's four guards; the `tests/test_gh_json_fields.py` row gains BOTH read surfaces and the four `--jq`-surface guards (#1671/#1685/#1721), dropping the stale "stay exempt" wording.
- `AGENTS.md` §8's NEW row for `tests/test_verify_closure.py` (#1687/#1701) — none existed on the base — naming both credential guards and the credential class they lock.
- `tests/test_agents_rows.py`: one pin function so a dropped row reddens `make test` instead of rotting back to prose.
- Six `findings/<issue>.md` records carry the registered owed-row markers (per-issue seam, #1493).

## Impact

- Additive-only (rule 3b): table-row extensions, one new row, one §6s sentence correction; no behaviour, script, contract, workflow or schedule change.
- `make owed-rows-check` reports the six rows LANDED (verified on this branch: `landed=7 outstanding=20`, the six plus pre-landed #1633).

## What is NOT covered

- Issue #1772 (the four REST-label guard rows) and the fleet-family owed rows (#1354/#1370/#1400/#1483/#1486/#1575/#1577/#1595/#1661/#1666) — later batches.
- Issue #1581's malformed owed marker (section 6r does not exist) — its own attended landing.
- The five ledger-blocked issues (#827/#828/#1507/#1517/#1518) — they stay open until an honest fix lands.

