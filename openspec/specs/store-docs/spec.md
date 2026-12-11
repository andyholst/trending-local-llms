# store-docs Specification

## Purpose
`AGENTS.md` §4's first bullet still teaches the pre-#689 physical store:

## Requirements

### Requirement: The rulebook's store bullet names the shipped three-file shape

`AGENTS.md` §4's first bullet SHALL describe the shipped #689 store as three
files — `data/models.json` (catalog), `data/measurements.json` (per-engine rows
keyed by `model_id`) and `data/posts.json` (engagement per source post) — and
SHALL name the `load_store()` / `flatten_store()` seam every reader uses. The
stale "canonical store" and "per-engine t/s measurements" wording SHALL occur
zero times in that bullet. Names are counted only inside the §4 bullet bounded
by the `- scripts/update_trending.py` bullet, never whole-file.

#### Scenario: A reader consults §4 on the shipped store

- **Given** the shipped three-file store at the fetched base and the uncorrected rulebook
- **When** the §4 first-bullet guard reads the REAL `AGENTS.md`
- **Then** it fails on the missing three-file names and the stale wording (RED on base), and after the byte-exact replacement it finds each of the three files and both seam names exactly once and neither stale phrase (GREEN on head)
- **Test:** tests/test_split_store.py::test_rulebook_section4_names_the_split_store

### Requirement: The measurement footprint pin survives the store-shape correction

The §4 footprint sentence SHALL still name every optional per-measurement
dimension the store can hold, so correcting the store shape cannot silently
drop the footprint contract documentation.

#### Scenario: The footprint pin reads the corrected §4

- **Given** the corrected §4 first bullet
- **When** the footprint pin reads the `footprint of THAT run` region
- **Then** it yields exactly `[weight_gb, context_tokens, system_ram_min, storage_offload, engine_min_version]`, green before and after the store-shape replacement
- **Test:** tests/test_measurement_footprint.py::test_the_rulebook_names_every_measurement_dimension
