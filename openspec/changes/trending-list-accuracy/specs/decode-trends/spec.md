## ADDED Requirements
### Requirement: Snapshot-correct trending ranking
The README trending bands and ranking shall be computed as of the newest stored measurement or post date. A later render time with no new data shall not demote models or empty the trending tables. The actual generation timestamp shall remain separately labelled.
- **Test:** `tests/test_trending_accuracy.py::main` — snapshot dating and ranking checks.

### Requirement: Decode-only local leaders
Trending speed bonuses, Most loved best cells and six-month family/engine leaders shall use only measurements with explicit decode evidence on in-scope consumer/workstation hardware. Prefill, prompt processing, aggregate/concurrent and vendor-ceiling figures shall be excluded from decode ranking. Each leader shall name the model, inference engine, hardware, quant and date.
- **Test:** `tests/test_trending_accuracy.py::main` — decode classification, datacenter exclusion and engine naming checks.

### Requirement: Raw evidence remains labelled
Non-decode and datacenter measurements may remain in backend tables with their source labels, but shall not be presented as decode t/s or used as decode trend tie-breakers.
- **Test:** `tests/test_readme_render.py::main` — raw backend-table and decode-cell checks.
