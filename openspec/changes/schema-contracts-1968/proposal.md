# Proposal: schema-contracts-1968

Issue: #1968

## Why
The store contract accepts malformed t/s strings and empty or duplicate supported-engine entries. Raw captures can also contain malformed t/s values that ingest must refuse; that cleanup is separate from the store-schema hardening.

## What Changes
- Constrain `tps` in `data/model_contract.json` to the same clean numeric grammar as `scripts/validate.py::_TPS_CLEAN`: a number, optional range, optional `~` or `(est)` marker, and no embedded prose.
- Make `supported_engines` entries non-empty and unique in both contracts and require non-empty model/search engine names. The stored model contract requires a non-empty list; the optional raw search key may be empty.
- Update `data/MODEL_CONTRACT.md` so the prose states these constraints.
- Add real-schema tests in `tests/test_validate.py` for valid and invalid t/s values and for empty/duplicate supported-engine entries.
- Record the existing malformed raw t/s rows as a separate finding; do not rewrite them in this change.

## Impact
No key is added, removed or renamed and no existing `required` list changes. No measurement, model JSON, ingest merge list, feed or README content is modified.

## Not covered
The latest-one-month feed refresh and generated README work remains #1969. Raw malformed t/s cleanup and fleet-profile repair remain separate.
