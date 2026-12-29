# Tasks: schema-contracts-1968

- [x] Create proposal, capability spec and checklist — VERIFIED: `make openspec-validate NAME=schema-contracts-1968` (valid)
- [x] Harden t/s and supported-engine constraints in both contracts and the prose — VERIFIED: `python3 tests/test_validate.py` (230/230) and `python3 tests/test_contract_prose.py` (23/23)
- [x] Add real-schema regression tests — VERIFIED: GREEN on the new contracts; RED on `origin/master` (16 failures)
- [x] Record and file the malformed raw t/s finding separately — VERIFIED: `make findings-check ISSUE=1968`; filed issue #1970
- [x] Regenerate OpenSpec index and run targeted offline gates — VERIFIED: `make openspec-index`; `make validate-data`, `make validate-schema`, `make validate-search`
- [x] Prepare one reviewable PR body for #1968 — VERIFIED: `python3 scripts/pr_body.py --check-body-file` and `python3 scripts/pr_closure.py` (branch `ci/schema-contracts-contract-constraints-1968`)
