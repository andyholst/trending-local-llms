#!/usr/bin/env python3
"""The §8 rows a change owed are WRITTEN, not promised (issues #310/#391/#400/#369).

Rule 6c requires a change's guard row in the §8 table in the same change. Four changes could
not write theirs: AGENTS.md writes were gated behind an approval prompt in a headless bot run
("Silence is not consent", #310), so the guards shipped registered in `make test` and
undiscoverable from the rulebook. These tests pin the rows that were owed, so the gap cannot
reopen quietly.

#369 is the `storage_offload` pair: its own body lost the guard's name to a truncated finding
(issue.md lines 5-7 end mid-clause), so the row it owes is derived from the change that added
the guards — `openspec/changes/data-gap-storage-offload` (#364, PR #366), whose tasks 4/5 name
them — and pinned here like the rest.

Run:  python3 tests/test_agents_rows.py   or   make test
"""
from __future__ import annotations

import re
import sys
from pathlib import Path
from rulebook_retirement import retire_rulebook_module

ROOT = Path(__file__).resolve().parent.parent
AGENTS = ROOT / "AGENTS.md"

_PASS = 0
_FAIL = 0


def check(name, cond, detail: object = ""):
    global _PASS, _FAIL
    if cond:
        _PASS += 1
        print(f"  ok  {name}")
    else:
        _FAIL += 1
        print(f"  FAIL {name}" + (f"  [{detail}]" if detail else ""))


def section8() -> str:
    text = AGENTS.read_text(encoding="utf-8")
    return text[text.index("## 8. Regression guards"):]


#: The next rule or section heading at column 0 — the end of the rule being read. Rules are
#: written two ways in the rulebook: `## 6b. <title>` for a section, and a bare `6e. **…**`
#: item, so the slicer accepts both.
_NEXT_RULE = re.compile(r"(?m)^(## |\d+[a-z]?\. )")


def rule_section(rule: str) -> str:
    """The text of ONE rulebook rule (`rule="6j"`), from its heading to the next one."""
    text = AGENTS.read_text(encoding="utf-8")
    # §6b is BOTH a `## 6b.` section and a bare `6b.` rule, so the section form is tried
    # first: a bare match would slice the wrong text entirely.
    m = None
    for pat in (rf"(?m)^## {re.escape(rule)}\.", rf"(?m)^{re.escape(rule)}\. "):
        m = re.search(pat, text)
        if m:
            break
    if not m:
        return ""
    nxt = _NEXT_RULE.search(text, m.end())
    return text[m.start():] if not nxt else text[m.start():nxt.start()]


def test_the_rows_for_the_two_label_queue_and_the_sweep_alarm_are_written():
    """#494 / #497: the rulebook rows those two changes shipped WITHOUT, pinned so the ledger
    cannot rot back to prose.

    #494 put `tech-debt` into `issue_queue.QUEUE_LABELS` (one oldest-first queue) and made
    `scripts/issue_verdict.py` REFUSE an `EVIDENCE:` block that names nothing in the tree;
    #497 added `issue-bot.yml`'s backup slot and the delivery alarm a DROPPED cron needs.
    All of that is in the tree and green, and §6b/§6e/§6j/§8 described the OLD behaviour —
    which an agent reads as authority.
    """
    sec = section8()
    rows = [
        ("#494 the two-label queue",
         "test_the_queue_reads_both_labels_as_one_oldest_first_list",
         "tests/test_issue_review.py", "48 `tech-debt` issues"),
        ("#494 the tree-evidence verdict",
         "test_three_mock_issues_decide_implement_refine_or_close_against_the_tree",
         "tests/test_issue_triage.py", "`EVIDENCE:`"),
        ("#497 the sweep delivery alarm",
         "tests/test_sweep_alarm.py",
         "make sweep-alarm", "24 slots a day"),
    ]
    for label, guard, module, measured in rows:
        row = next((l for l in sec.splitlines() if guard in l), "")
        check(f"rows: {label} has a §8 row", bool(row), f"no row naming {guard}")
        check(f"rows: … naming {module}", module in row, row[:120])
        check(f"rows: … and the measured failure", measured in row, row[:120])

    # The three rule paragraphs the rows describe (§6b slots, §6e verdict, §6j label set).
    b = rule_section("6b")
    check("6b: both Wednesday cron slots are named",
          "'19 * * * 3'" in b and "'49 * * * 3'" in b)
    check("6b: … with the dropped-cron reason", "DROPS on-the-hour crons" in b)
    check("6b: … and the serialising concurrency",
          "concurrency: issue-bot-<issue|sweep>" in b)

    e = rule_section("6e")
    check("6e: the verdict file is named", "`triage.md`" in e)
    check("6e: … its three verdicts", all(v in e for v in ("`implement`", "`refine`", "`close`")))
    check("6e: … the target that applies it", "`make issue-verdict`" in e)
    check("6e: … and the EVIDENCE refusal", "REFUSES one that names nothing in the tree" in e)

    j = rule_section("6j")
    check("6j: both actionable labels", '`("data-gap-analysis", "tech-debt")`' in j)
    check("6j: … read as ONE oldest-first queue", "ONE oldest-first queue" in j)
    check("6j: … and the reviewer's narrower default",
          "keeps its own `data-gap-analysis` default" in j)
def section6b() -> str:
    """The §6b pipelines section, up to the next `## ` heading."""
    text = AGENTS.read_text(encoding="utf-8")
    start = text.index("## 6b.")
    nxt = text.find("\n## ", start + 1)
    return text[start:] if nxt == -1 else text[start:nxt]


def test_the_conflict_repair_path_is_named_in_6b():
    """#476: §6b must name what happens to a bot PR whose base moved.

    The repair shipped in #478 as a dispatched `fix-bot` repairer; issue #814 (owner
    directive) RETIRED that pipeline. §6b now names the retirement and points at the
    §6s sweep, and §6s names the repair itself (test_the_repair_contract_is_named_in_6s).
    Rule 6b: when a requirement changes, the owed-row test moves with it — this pins the
    RETIRED contract, so a reader can still tell a conflicting bot PR is resolved by
    automation and which rule owns the repair.
    """
    sec = section6b()
    for phrase, why in (
        ("dispatches no repairer", "the retirement is named — no pipeline dispatches a repairer"),
        ("the §6s sweep", "the sweep that repairs is named"),
    ):
        check(f"6b: {why}", phrase in sec, phrase)


def test_the_repair_contract_is_named_in_6s():
    """#814: §6s is the rule that repairs a bot PR whose base moved — it must state
    the shape of the repair, the base rule it runs under, and the human carve-out
    (the same obligations #478 pinned in the dispatched-repairer wording)."""
    s6s = rule_section("6s")
    for phrase, why in (
        ("The repair is a REBASE onto the fetched base", "the repair shape is not stated"),
        ("make base-rebase", "the rebase seam is not named"),
        ("merges the FETCHED base before its first round", "the base merge is not stated"),
        ("an unmerged index stays", "the unmerged-index red rule is not stated"),
        ("A bot PR is repaired by the sweep — rebase and push (issue #818)",
         "the bot half of the partition is not stated (issue #818 rewrote it)"),
        ("human's branch is only reported", "the human carve-out is not stated"),
        ("make pr-health REBASE=1", "pr-health's rebaser half is not stated"),
    ):
        check(f"6s: {why}", phrase in s6s, phrase)


def test_the_owed_rows_are_present():
    sec = section8()
    # #400: the CI entry point that never ran.
    check("rows: §8 names tests/test_ci_wiring.py", "`tests/test_ci_wiring.py`" in sec)
    check("rows: … and the dead pytest branch it catches",
          "2>/dev/null" in sec and "pytest is absent" in sec)
    # #310: the code-review secret contract.
    check("rows: §8 names tests/test_code_review.py", "`tests/test_code_review.py`" in sec)
    check("rows: … and the four checks it catches",
          "GITHUB_TOKEN" in sec and "COMMENTED reference" in sec)
    # #391: the loop's scratch file.
    check("rows: §8 names the scratch-notes guard",
          "test_scratch_notes_stay_out_of_the_tree" in sec)
    check("rows: … and the measured 0-byte file it catches",
          "qa-report.txt.notes" in sec and "PR #387" in sec)


def test_the_rows_this_session_owed_are_written():
    """The §8 rows that could not be written when their guards shipped (issues #543, #474, #362,
    #580/#583, #592, #522, #547/#548/#539/#578, #544, #563, #363).

    Each of those changes recorded its row as OWED in `findings.md` because `AGENTS.md` is a
    protected file and the approval did not return. They are applied together here, and pinned so
    the ledger cannot rot back to prose.
    """
    sec = section8()
    wanted = {
        "#543": "the bot's working files (",
        "#474": "a marker WRITTEN outside the registry",
        "#362": "a search leg told to make its Firecrawl call",
        "#580/#583": "a re-run's work lost",
        "#592": "resuming a branch that is NOT this run's work",
        "#522": "reading the picked issue's state ONLY in the fail-loud step",
        "#547/#548/#539/#578": "a recipe whose stdout a workflow CAPTURES",
        "#544": "the inventory claiming a target the pipeline never runs",
        "#563": "the fix loop describing a failed base merge",
        "#363": "a refresh search leg given no `HF_TOKEN`",
        "#476": "a bot PR that cannot merge because its base moved",
    }
    for issue, phrase in wanted.items():
        row = next((l for l in sec.splitlines() if issue in l and phrase in l), "")
        check(f"rows: the {issue} row is present and describes the guard", bool(row),
              f"no row naming {issue} + {phrase!r}")

    # And the marker the reverse guard found is REGISTERED (issue #474), not merely allowed
    sys.path.insert(0, str(ROOT / "scripts"))
    import bot_markers as bm  # noqa: E402 — the real registry
    check("rows: issue-bot-already-fixed is registered, not owed",
          "issue-bot-already-fixed" in [n for k in bm.REGISTRY.values() for n in k.values()],
          sorted(bm.REGISTRY))
    check("rows: and nothing is left in the owed list", not bm.UNREGISTERED_OWED, bm.UNREGISTERED_OWED)
def test_the_storage_offload_row_is_written():
    """#369: the row #364's change owed, derived from its own tasks 4/5 rather than guessed.

    A ranked dimension was closed by evidence (#364) and its guards shipped in `make test` with
    no §8 row, so the rulebook could not tell a reader the traceability guard exists."""
    sec = section8()
    check("rows: §8 names the storage_offload traceability guard",
          "test_storage_offload_backfill_traces_to_the_captured_source_text" in sec)
    check("rows: §8 names the storage_offload coverage floor",
          "test_storage_offload_coverage_can_never_shrink" in sec)
    row = next((l for l in sec.splitlines()
                if "test_storage_offload_backfill_traces_to_the_captured_source_text" in l), "")
    check("rows: the row names the module it lives in",
          "`tests/test_data_gap_analysis.py" in row, row[:120])
    check("rows: the row states the invented value it catches",
          "invented" in row or "no captured" in row, row[:120])
    check("rows: the row states the coverage floor it catches",
          "coverage" in row or "reopen" in row, row[:120])
    check("rows: the row cites the change that added the guards",
          "#364" in row and "#366" in row, row[:120])
    check("rows: it sits beside the existing test_data_gap_analysis.py rows",
          "issue #163" in sec.split("test_storage_offload_backfill", 1)[0][-4000:], "not near #163")


def test_the_invalid_change_repair_rows_are_written():
    """#1087: the two rows #962 owed (its §6q keeper-registry text and its §8 guard row).

    The code shipped (scripts/openspec_invalid_change_repair.py, the qa-validate
    `invalid-change-repair` job) in a headless leg that could not write the protected rulebook,
    so `make owed-rows-check` measured them OUTSTANDING. They are landed here from the ledger and
    pinned, so the registry cannot lose the third repairer shape again.
    """
    rule = rule_section("6q")
    check("rows: §6q names the invalid-active-change shape",
          "an ACTIVE change that shipped" in rule and "INCOMPLETE" in rule, rule[:120])
    check("rows: §6q names the repairer job and its target",
          "invalid-change-repair" in rule and "openspec-invalid-change-repair" in rule, rule[:160])
    check("rows: §6q names the three-state verdict the repair owns",
          "DRIFT=none|index-drift|invalid-change" in rule, rule[:200])
    check("rows: §6q states the registry names all three repairers",
          "the registry names all three" in rule, rule[:240])
    sec = section8()
    row = next((l for l in sec.splitlines()
                if "tests/test_openspec_invalid_change_repair.py" in l), "")
    check("rows: §8 names the invalid-change guard module", bool(row), "no §8 row names it")
    check("rows: §8 names the repair seam and its Makefile targets",
          "scripts/openspec_invalid_change_repair.py" in row
          and "openspec-invalid-change-check" in row
          and "openspec-invalid-change-repair" in row, row[:160])
    check("rows: §8 states outranking + no-fabrication (rule 2)",
          "OUTRANKS the index drift" in row and "NO spec or task text is fabricated" in row,
          row[:200])
    check("rows: the modules the row names exist",
          (ROOT / "tests/test_openspec_invalid_change_repair.py").exists()
          and (ROOT / "scripts/openspec_invalid_change_repair.py").exists())
def test_the_auto_merge_rebase_row_is_written():
    """#1088: the §2 row #1049 owed (rule 6e names auto-merge's pre-squash gate; §6s names the
    sweep rebaser's index regeneration).

    The gate shipped in PR #1085 (qa-validate's `Rebase a behind-and-clean bot branch` step before
    its squash, plus `scripts/pr_health.py` regenerating OPENSPEC.md before the leased push), but
    a headless leg cannot write the protected rulebook (rule 3c), so the row was DECLARED owed on
    #1088 and `make owed-rows-check` measured it OUTSTANDING. Landed here from the ledger, pinned
    so the merge path's rulebook cannot drift from the workflow again.
    """
    sec2 = rule_section("6e")
    check("rows: §2 names make auto-merge-rebase as auto-merge's pre-squash gate",
          "auto-merge-rebase" in sec2 and "pre-squash gate" in sec2, sec2[:160])
    check("rows: §2 names the seam script it binds",
          "scripts/auto_merge_rebase.py" in sec2, sec2[:200])
    check("rows: §2 states rebased=true skips the squash and the report-only partition",
          "rebased=true" in sec2 and "report-only" in sec2, sec2[:240])
    sec6s = rule_section("6s")
    flat6s = " ".join(sec6s.split())
    check("rows: §6s names the sweep rebaser's OPENSPEC.md regeneration on the rebased tree",
          "regenerating `OPENSPEC.md` on the rebased tree" in flat6s, sec6s[:200])
    row = next((r for r in section8().splitlines() if "test_auto_merge_rebase.py" in r), None)
    check("rows: §8 carries the guard row for tests/test_auto_merge_rebase.py", row is not None)
    if row:
        for want in ("make auto-merge-rebase", "Rebase a behind-and-clean bot branch",
                     "stale `OPENSPEC.md`", "refuses the squash when `rebased=true`",
                     "the merge lands only at the head CI validated", "exit 3, no push",
                     "human-owned branch stays byte-identical"):
            check(f"rows: §8 row carries {want!r}", want in row, row[:120])
    check("rows: the modules the row names exist",
          (ROOT / "scripts/auto_merge_rebase.py").exists()
          and (ROOT / "tests/test_auto_merge_rebase.py").exists())


def test_the_human_owned_index_ruling_is_recorded():
    """#1089: §6s records the RULED DECISION that a human-owned branch stays report-only.

    `classify` returning `human-owned` was an accident of the verdict order, and #1049's
    Done-when named the open question as "a human decision" with no issue tracking the
    ruling. The ruling now lives in the rulebook beside the partition it governs, and this
    pins its exact phrases so a later edit cannot drop it silently.
    """
    s6s = rule_section("6s")
    flat = " ".join(s6s.split())
    check("rows: §6s records the #1089 ruling on the human-owned partition",
          "issue #1089" in flat and "RULED DECISION" in flat, s6s[:200])
    check("rows: §6s states a human-owned branch is never rewritten",
          "never a rebase of a branch only its author can resolve conflicts in" in flat, s6s[:200])
    check("rows: §6s names the index keeper as the declared repair",
          "index keeper of §6q" in flat, s6s[:200])


def test_the_rows_name_modules_that_exist():
    sec = section8()
    for mod in ("tests/test_ci_wiring.py", "tests/test_code_review.py", "tests/test_fix_loop.py",
                "tests/test_data_gap_analysis.py", "tests/test_issue_review.py",
                "tests/test_issue_triage.py", "tests/test_sweep_alarm.py"):
        check(f"rows: {mod} is a real module", (ROOT / mod).is_file(), mod)
    # #494: the §8 row says the verdict evidence gate exists, so the gate it cites must be REAL
    # in `scripts/issue_verdict.py` — a refusal some other module implements would leave the row
    # describing nothing (the shape #369's pin already uses).
    verdict = (ROOT / "scripts" / "issue_verdict.py").read_text()
    check("rows: the EVIDENCE shape gate the #494 row cites lives in scripts/issue_verdict.py",
          "_EVIDENCE_SHAPES" in verdict and "points at nothing in the tree" in verdict)
    # …and the two guards themselves live in the modules the §8 rows name.
    for mod, guard in (("tests/test_issue_review.py",
                        "def test_the_queue_reads_both_labels_as_one_oldest_first_list("),
                       ("tests/test_issue_triage.py",
                        "def test_three_mock_issues_decide_implement_refine_or_close_against_the_tree(")):
        check(f"rows: {guard.split('(')[0].removeprefix('def ')} lives in the module the row names",
              guard in (ROOT / mod).read_text(), guard)
    check("rows: the guards the rows name live in those modules",
          "test_scratch_notes_stay_out_of_the_tree" in
          (ROOT / "tests" / "test_fix_loop.py").read_text())
    # #369: the row's two guards are FUNCTIONS of the module it names, so renaming or deleting
    # one turns this pin RED instead of leaving a row that describes nothing.
    gap = (ROOT / "tests" / "test_data_gap_analysis.py").read_text()
    for guard in ("def test_storage_offload_backfill_traces_to_the_captured_source_text(",
                  "def test_storage_offload_coverage_can_never_shrink("):
        check(f"rows: {guard.split('(')[0].removeprefix('def ')} lives in the module the row names",
              guard in gap, guard)


def test_the_section_still_parses_as_a_table():
    sec = section8()
    rows = [l for l in sec.splitlines() if l.startswith("|")]
    check("rows: the section is a table with a header", rows and rows[0].startswith("| Guard"), rows[:1])
    bad = [r for r in rows if r.count("|") < 3]
    check("rows: every row has at least a guard and a description", not bad, bad[:2])


def test_the_engine_meta_row_is_written():
    """#745: the §8 row the #505 capture (PR #744) owed to its commit-step guard.

    The refresh commit step keeps `tests/fixtures/github_meta.json` in BOTH its lists (the
    `git diff --quiet` change check and the `git add` list); the guard for that lives in
    `tests/test_engine_registry.py` and shipped registered in `make test` with no §8 row."""
    sec = section8()
    row = next((l for l in sec.splitlines()
                if "test_capture_meta_keeps_the_fixture_covering_the_registry" in l), "")
    check("rows: §8 names the engine-metadata commit-step guard", bool(row), "row absent")
    check("rows: the row names the module it lives in",
          "`tests/test_engine_registry.py" in row, row[:120])
    check("rows: the row states the BOTH-lists failure it catches",
          "git diff --quiet" in row and "git add" in row, row[:120])
    check("rows: the row cites the issue and the change that owed it",
          "#745" in row and "#505" in row, row[:120])
    check("rows: it sits beside the existing test_engine_registry.py rows",
          "test_app_bundled_inference_server" in sec.split(
              "test_capture_meta_keeps_the_fixture_covering_the_registry", 1)[0][-2000:],
          "not beside its siblings")
    # the guard the row names is a REAL function of the module it names, and the two lists
    # the row claims the workflow carries are really there (a row describing a moved guard
    # is the #369 defect shape).
    check("rows: the guard lives in the module the row names",
          "def test_capture_meta_keeps_the_fixture_covering_the_registry(" in
          (ROOT / "tests" / "test_engine_registry.py").read_text())
    workflow = (ROOT / ".github" / "workflows" / "refresh-bot.yml").read_text().splitlines()
    diff_lines = [l for l in workflow if "git diff --quiet" in l and "data/posts.json" in l]
    add_lines = [l for l in workflow if l.strip().startswith("git add") and "data/posts.json" in l]
    check("rows: the refresh commit step still names the fixture in BOTH lists",
          diff_lines and add_lines
          and all("tests/fixtures/github_meta.json" in l for l in diff_lines + add_lines),
          (diff_lines[:1], add_lines[:1]))


def test_the_per_entry_dedup_row_is_written():
    """#1001: the §8 row the #996 per-entry gap-filing dedup (PR #996, commit 090b735) owed.

    The guard test landed but the rulebook row did not, so the §8 table described the old
    whole-SET signature behaviour while the filer had already moved on — the owed-row ledger
    (#523) tracks exactly this gap; this pins the row so it cannot rot back to prose.
    """
    sec = section8()
    row = next((l for l in sec.splitlines()
                if "test_a_fluctuating_starved_leg_refiles_only_the_new_entry" in l), "")
    check("rows: the per-entry dedup guard has a §8 row", bool(row), "no row naming the guard")
    check("rows: … naming the landed per-entry guards",
          "test_a_gap_set_is_filed_once" in row and "test_one_issue_per_changed_gap_set" in row,
          row[:120])
    check("rows: … naming the issues that measured it",
          "#996" in row and "#1001" in row, row[:120])


def test_the_gap_body_newline_row_is_written():
    """#1005: the §8 row the newline-contract guard (issue #1002, PR #1003) owed.

    The shared assertion landed but the rulebook row did not — the owed-row ledger (#523)
    tracks exactly this gap; this pins the row, needle-contiguous, so it cannot rot back
    to prose and `make owed-rows-check` can prove it LANDED.
    """
    sec = section8()
    row = next((l for l in sec.splitlines()
                if "tests/test_data_gap_analysis.py::test_the_gap_issue_body_ends_with_a_newline"
                in l), "")
    check("rows: the gap-body newline guard has a §8 row", bool(row), "no needle-contiguous row")
    check("rows: … naming the issues that measured it",
          "#1002" in row and "#1005" in row, row[:120])


def test_the_ledger_evidence_close_row_is_written():
    """#998: the §8 row the ledger-evidence close gate (issue #993, PR #995) owed.

    Same shape as #1005: the gate landed in code, its row stayed owed; this pins the row,
    needle-contiguous, so the ledger can report it LANDED.
    """
    sec = section8()
    row = next((l for l in sec.splitlines()
                if "tests/test_issue_triage.py::test_a_pipeline_failure_close_is_accepted_only_with_a_merged_ledger_row"
                in l), "")
    check("rows: the ledger-evidence close gate has a §8 row", bool(row), "no needle-contiguous row")
    check("rows: … naming the issues that measured it",
          "#993" in row and "#998" in row, row[:120])

def test_the_implement_stream_row_is_written():
    """#1062: the §8 owed-row ledger row for the agent-leg test-image guard.

    PR #1057 (issue #833) moved the hermes agent legs into the test-capable
    image; #1062 declared the §8 row (#1062's needle `test_implement_stream`)
    the headless leg could not write. The row must sit in §8 contiguous, with
    the measured defect and its landing PR named.
    """
    sec = section8()
    rows = [l for l in sec.splitlines() if "test_implement_stream" in l]
    check("§8: one needle-contiguous row for test_implement_stream",
          len(rows) == 1, f"found {len(rows)}")
    line = rows[0] if rows else ""
    check("§8: … naming the measured defect and its landing PR",
          "#833" in line and "#1057" in line and "#1062" in line, line[:120])

def test_the_docstring_staleness_row_is_written():
    """#947: the §2 owed-row sentence for the docstring-staleness trap.

    A docstring-only edit under scripts/ rewrites one ARCHITECTURE.md §10
    inventory line, so architecture-check's staleness gate reds a no-op change
    (measured on run_tests.sh's docstring). The ledger needle is the phrase
    itself — it must sit contiguous in the §2 span (no backticks inside), with
    the measured defect and the architecture_bot pin named beside it.
    """
    text = AGENTS.read_text(encoding="utf-8")
    start = text.index("## 2. Hard rules")
    end = text.index("## 3.", start)
    span = text[start:end]
    needle = ("a docstring-only edit under scripts/ is enough to stale "
              "the inventory block")
    check("§2: rule 6h carries the contiguous ledger needle",
          needle in span, "needle absent from §2 span")
    i = span.index(needle)
    window = span[max(0, i - 200):i + 500]
    check("§2: … naming the measured defect and its pin",
          "#947" in window and "tests/test_architecture_bot.py" in window,
          window[:120])


def test_the_section2_row_names_the_gap_filer_guard():
    """#1014: the §2 owed-row ledger row for the gap-filer dedup guard (#1002/#1003).

    The needle `tests/test_data_gap_analysis.py` must sit INSIDE the §2 span
    (owed-rows-check matches the needle within the declared section — a row filed
    in §8 does not land a §2 debt), contiguous, and name what it measured.
    """
    text = AGENTS.read_text(encoding="utf-8")
    start = text.index("## 2. Hard rules")
    end = text.index("## 3.", start)
    span = text[start:end]
    check("§2: hard rule 2 names the gap-filer guard (contiguous needle)",
          "tests/test_data_gap_analysis.py" in span, "needle absent from §2 span")
    i = span.index("tests/test_data_gap_analysis.py")
    window = span[i:i + 600]  # the guard sentence runs a few lines past the needle
    check("§2: … in a guard sentence naming the measured defect and its PR",
          "#1002" in window and "#1003" in window, window[:120])

def test_the_engine_min_version_bare_engine_name_row_is_written():
    """#1128: the §8 row #1020 (PR #1127) owed.

    #1020 measured that `engine_min_version` was mined from sentences naming an ENGINE beside a
    THROUGHPUT figure (`"same post: llama.cpp 306.9 tokens/s"`, `"345.9 vs llama.cpp's 306.9
    tokens/s"`, `"SonicBoom 0.0.3 (C++/CUDA"`, `"TensorFold vs vLLM"`), and PR #1127 shipped the
    refusal as three guards green in `make test` — while `grep -n "test_bare_engine_names"
    AGENTS.md` named nothing, so the rulebook could not tell a reader the drift class is guarded
    at all. The row is pinned like #369's, and the three guards must remain real functions of the
    modules the row names."""
    sec = section8()
    check("rows: §8 names the #1020 throughput-adjacency refusal",
          "test_bare_engine_names_beside_throughput_figures_never_claim" in sec)
    check("rows: §8 names the explicit-build-phrase half that must STILL claim",
          "test_explicit_build_phrases_still_claim" in sec)
    check("rows: §8 names the gap-scan candidate half",
          "test_engine_min_version_candidates_are_engine_names_not_build_claims" in sec)
    row = next((l for l in sec.splitlines()
                if "test_bare_engine_names_beside_throughput_figures_never_claim" in l), "")
    check("rows: the row names both modules its guards live in",
          "`tests/test_engine_min_version_ingest.py`" in row
          and "`tests/test_data_gap_analysis.py`" in row, row[:140])
    check("rows: the row cites the issue and the merged PR that measured it",
          "#1020" in row and "#1127" in row, row[:140])
    check("rows: the row states the drift class (an engine name beside a throughput figure)",
          "throughput" in row and "engine NAME" in row, row[:140])
    check("rows: the row states the rule fabrication it refuses", "rule 2" in row, row[:140])
    check("rows: it sits beside the existing engine_min_version rows (#163/#214/#1017)",
          "test_engine_min_version_detector_sees_the_build_phrases_posts_use"
          in sec.split("test_bare_engine_names_beside_throughput_figures_never_claim", 1)[0][-6000:],
          "not near the #214 row")
    # The guards the row cites are FUNCTIONS of the modules it names: rename or delete one and
    # this pin goes RED instead of leaving a rulebook row that describes nothing.
    for mod, guard in (
        ("tests/test_engine_min_version_ingest.py",
         "def test_bare_engine_names_beside_throughput_figures_never_claim("),
        ("tests/test_engine_min_version_ingest.py",
         "def test_explicit_build_phrases_still_claim("),
        ("tests/test_data_gap_analysis.py",
         "def test_engine_min_version_candidates_are_engine_names_not_build_claims("),
    ):
        check(f"rows: {guard.removeprefix('def ').split('(')[0]} lives in the module the row names",
              guard in (ROOT / mod).read_text(), guard)


def test_the_filer_read_cap_and_error_class_rows_are_written():
    """#1444/#1611/#1637/#1674: the four owed §8 row extensions on the ONE
    `tests/test_pipeline_failure_issue.py` row, pinned so the ledger cannot rot
    back to prose (rule 6c: every needle below occurs 0 times in `AGENTS.md` at
    the base revision, so each check is RED before the landing change).
    """
    sec = section8()
    row = next((l for l in sec.splitlines()
                if l.startswith("| `tests/test_pipeline_failure_issue.py` + `make pipeline-failure-issue`")), "")
    check("rows: the #1444/#1611/#1637/#1674 row exists", bool(row),
          "no §8 row for the filer module")
    needles = [
        ("#1444 the read cap", "test_the_read_cap_is_spent_after_the_red_open_pr_filter"),
        ("#1444 the branch set", "test_the_open_pr_branch_set_is_read_once_and_passed_down"),
        ("#1611 the error class", "test_the_master_schedule_half_files_one_issue_per_error_class"),
        ("#1611 the dry-run preview", "test_the_error_class_dry_run_previews_without_writing"),
        ("#1637 the cancelled blockage", "test_cancelled_and_empty_signature_runs_never_form_a_pr_blockage"),
        ("#1637 the end-to-end blockage", "test_two_cancelled_open_pr_runs_file_no_pr_blockage_end_to_end"),
        ("#1674 the cancelled push", "test_a_cancelled_push_run_is_not_filed"),
        ("#1674 the announced skip", "test_the_superseded_skip_is_announced_in_dry_output"),
        ("#1674 the readable diagnosis", "test_a_cancelled_push_run_with_a_readable_diagnosis_still_files"),
    ]
    for label, needle in needles:
        check(f"rows: {label} names {needle}", needle in row, row[:120])


def test_the_filer_owed_rows_refusal_pins_are_written():
    """#1388/#1655: the two owed §8 row extensions on the ONE
    `tests/test_filer_owed_rows.py` row — the derived-needle refusal (#1367,
    the #1357 false-`LANDED` class) and the non-heading-section refusal.
    RED on the base revision where both needles occur 0 times (rule 6c).
    """
    sec = section8()
    row = next((l for l in sec.splitlines() if "`tests/test_filer_owed_rows.py`" in l), "")
    check("rows: the #1388/#1655 row exists", bool(row),
          "no §8 row for test_filer_owed_rows")
    check("rows: #1388 the derived-needle refusal",
          "test_a_derived_needle_already_in_the_section_is_refused" in row, row[:120])
    check("rows: #1655 the non-heading section refusal",
          "test_an_explicit_owed_row_section_that_is_not_a_heading_is_refused" in row, row[:120])


def test_the_gh_identity_owed_rows_are_written():
    """The six gh-identity/field-contract owed rows are WRITTEN, not promised (issues
    #1667/#1671/#1685/#1721/#1701/#1687, landed by gh-identity-owed-rows-1667): the
    rebase seam's proven-identity guards, the field contract's `gh api --jq` surface
    guards, and the closure proof's two credential guards — plus the §6s correction
    that the printed identity line is LOCAL intent, not evidence."""
    s8 = section8()
    for needle in (
        "test_the_seam_proves_the_pushed_identity_from_githubs_own_run",
        "test_a_failing_rebase_seam_shows_its_own_output_in_the_job_log",
        "test_the_recorded_actor_selects_the_push_identity_label",
        "test_the_identity_read_uses_githubs_own_record_and_never_guesses",
        "test_a_planted_jq_path_is_refused",
        "test_a_planted_json_projection_path_is_refused",
        "test_identity_jq_pick_rename_is_caught",
        "test_the_api_read_surface_is_recorded",
        "test_the_merge_job_proves_closure_with_a_credential_that_can_read_issues",
        "test_a_gh_failure_names_the_credential_variable_in_use",
    ):
        check(f"§8 names {needle}", needle in s8, "the owed row is absent or was dropped")
    check("§8 carries the verify-closure row",
          "tests/test_verify_closure.py` (rules 6e/3d, issues #1687/#1701)" in s8,
          "the new closure-proof row is missing")
    check("§6s states the printed identity line is LOCAL intent, not evidence",
          "LOCAL intent, NOT the" in AGENTS.read_text(encoding="utf-8"),
          "the §6s correction is absent")


def main() -> int:
    if retire_rulebook_module(__file__):
        return 0
    print("the owed §8 rows (issues #310/#391/#400/#369)")
    test_the_owed_rows_are_present()
    test_the_rows_for_the_two_label_queue_and_the_sweep_alarm_are_written()
    test_the_conflict_repair_path_is_named_in_6b()
    test_the_repair_contract_is_named_in_6s()
    test_the_rows_this_session_owed_are_written()
    test_the_gh_identity_owed_rows_are_written()
    test_the_storage_offload_row_is_written()
    test_the_engine_meta_row_is_written()
    test_the_per_entry_dedup_row_is_written()
    test_the_gap_body_newline_row_is_written()
    test_the_ledger_evidence_close_row_is_written()
    test_the_filer_read_cap_and_error_class_rows_are_written()
    test_the_filer_owed_rows_refusal_pins_are_written()
    test_the_implement_stream_row_is_written()
    test_the_docstring_staleness_row_is_written()
    test_the_invalid_change_repair_rows_are_written()
    test_the_auto_merge_rebase_row_is_written()
    test_the_human_owned_index_ruling_is_recorded()
    test_the_engine_min_version_bare_engine_name_row_is_written()
    test_the_section2_row_names_the_gap_filer_guard()
    test_the_rows_name_modules_that_exist()
    test_the_section_still_parses_as_a_table()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
