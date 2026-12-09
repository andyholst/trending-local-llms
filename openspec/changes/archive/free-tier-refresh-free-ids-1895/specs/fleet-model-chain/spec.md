## ADDED Requirements

### Requirement: The refresh extends the dated verification record truthfully

The free-tier refresh SHALL extend `measured.verified.free_ids` with every current free id absent from it, set `measured.verified.free_count` to the union length, and extend `measured.verified.how` so it still names the reads the union covers. It SHALL leave `measured.verified.at`, `models`, `endpoint` and `previous_read` unchanged, and SHALL retain retired ids in the record (rule 3b).

#### Scenario: A refresh adds a free id absent from the dated record

- **Given** a chain whose `measured.verified.free_ids` is missing one current free id
- **When** the refresh runs against a local HTTP server answering the live payload
- **Then** the written record names every current free step, `free_count == len(free_ids)`, `at`/`models`/`endpoint`/`previous_read` are the 2026-11-21 values, and retired ids are retained
- **Test:** tests/test_agent_model_chain.py::test_a_refresh_extends_the_verification_record_truthfully
