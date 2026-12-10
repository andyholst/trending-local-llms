#!/usr/bin/env python3
"""A refused Firecrawl scrape must be LOUD — never a "quiet search".

Measured on every PR's `live-smoke` job (2026-10-16, runs 38843768204 /
38854399980): `make validate-fetch` printed

    [error] Firecrawl->lightbrd search returned 0 model hits

after SIX seconds, with NO `[warn]` line for any of the four backends' queries.
A real scrape of ~24 queries cannot finish in six seconds, and `gather_x` warns
per query it could not fetch — so the fetches were not failing, they were
"SUCCEEDING": Firecrawl answers a refusal with HTTP 200 and
`{"success": false, "error": …}` (no credits, an invalid key, a banned target),
and the old client returned that JSON *as if it were a page*. Every query then
parsed to zero known models, printed nothing at all, and the check reported a
QUIET SEARCH for what was really a REFUSED FETCH — a diagnosis that points at
the mirror instead of at the credential/quota, on every PR, forever.

This drives the REAL client against a REAL local server (AGENTS.md rule 6m):
the function under test is never stubbed, the request it builds is asserted on,
and so is the loud failure.

Run:  python3 tests/test_firecrawl_fetch.py   or   make test
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import update_trending as UT  # noqa: E402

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


# ------------------------------------------------------------ the local API ---

class _Firecrawl(BaseHTTPRequestHandler):
    """A local stand-in for Firecrawl's scrape endpoint."""

    status = 200
    body = b"{}"
    seen: list[tuple[str, str, dict]] = []   # (path, Authorization, request JSON)

    def do_POST(self):  # noqa: N802 (BaseHTTPRequestHandler's name)
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n).decode("utf-8", "replace")
        try:
            sent = json.loads(raw or "{}")
        except json.JSONDecodeError:
            sent = {"__unparsed__": raw}
        type(self).seen.append((self.path, self.headers.get("Authorization", ""), sent))
        self.send_response(type(self).status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(type(self).body)))
        self.end_headers()
        self.wfile.write(type(self).body)

    def log_message(self, *a):  # keep the test output clean
        pass


def _serve(body, status: int = 200):
    _Firecrawl.status = status
    _Firecrawl.seen = []
    _Firecrawl.body = body if isinstance(body, bytes) else json.dumps(body).encode()
    httpd = HTTPServer(("127.0.0.1", 0), _Firecrawl)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/v1/scrape"


@contextlib.contextmanager
def _endpoint(url: str, key: str = "fc-test-key"):
    """Point the REAL client at the local server for the duration of the block.

    `FIRECRAWL_API_KEY` is set as well: `fetch_lightbrd` only takes the Firecrawl
    path when a key is present — without it the test would silently exercise the
    plain-urllib fallback (lightbrd answers 403) and prove nothing about the
    scrape client.
    """
    saved = {name: os.environ.get(name) for name in ("FIRECRAWL_SCRAPE_URL", "FIRECRAWL_API_KEY")}
    os.environ["FIRECRAWL_SCRAPE_URL"] = url
    if key:
        os.environ["FIRECRAWL_API_KEY"] = key
    try:
        yield
    finally:
        for name, value in saved.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def _raises(fn, *a, **k) -> str:
    """Run fn and return its error text, or '' when it did NOT raise."""
    try:
        fn(*a, **k)
    except Exception as e:  # noqa: BLE001 — the point of the test
        return f"{type(e).__name__}: {e}"
    return ""


# ------------------------------------------------------------------ the tests -

def test_a_successful_scrape_returns_the_page_and_builds_the_right_request():
    """The happy path, asserted on the request we actually send."""
    httpd, url = _serve({"success": True, "data": {"markdown": "# lightbrd\nQwen3.8 60 t/s\n"}})

    with _endpoint(url):
        page = UT.fetch_via_firecrawl("https://lightbrd.com/search?f=tweets&q=x", "fc-key-123")

    check("scrape ok: the markdown is returned", page.startswith("# lightbrd"), page[:40])
    check("scrape ok: exactly one request", len(_Firecrawl.seen) == 1, len(_Firecrawl.seen))
    path, auth, sent = _Firecrawl.seen[0]
    check("scrape ok: POSTed to the scrape path", path == "/v1/scrape", path)
    check("scrape ok: the key travels in the Authorization header",
          auth == "Bearer fc-key-123", auth)
    check("scrape ok: it asks for markdown (what the parser reads)",
          sent.get("formats") == ["markdown"], sent)
    check("scrape ok: it scrapes the lightbrd URL it was given",
          str(sent.get("url", "")).startswith("https://lightbrd.com/search"), sent.get("url"))
    httpd.shutdown()


def test_a_refused_scrape_raises_and_quotes_firecrawl():
    """HTTP 200 + success:false is a REFUSAL, not an empty page."""
    httpd, url = _serve({"success": False,
                         "error": "Payment Required: no credits remaining"})

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?q=x", "fc-key-123")

    check("refusal: it RAISES instead of returning a page", bool(err), err or "(returned)")
    check("refusal: it quotes Firecrawl's own reason",
          "no credits remaining" in err, err)
    check("refusal: the message says it was refused, not that the search was empty",
          "refused" in err.lower(), err)
    httpd.shutdown()


def test_a_200_without_a_page_raises():
    """A 'success' carrying no markdown and no html is still not a page."""
    httpd, url = _serve({"success": True, "data": {}})

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?q=x", "k")

    check("no page: it raises", bool(err), err or "(returned)")
    httpd.shutdown()


def test_a_non_json_body_raises():
    """An HTML error page behind a 200 must not be parsed as a scrape result."""
    httpd, url = _serve(b"<html>502 Bad Gateway</html>")

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?q=x", "k")

    check("non-json: it raises", bool(err), err or "(returned)")
    check("non-json: it says what came back", "non-JSON" in err, err)
    httpd.shutdown()


def test_a_refused_scrape_warns_per_query_instead_of_reporting_a_quiet_search():
    """The regression, end to end: the OLD client made a refused fetch look like
    a search that ran and found nothing (no warning at all)."""
    httpd, url = _serve({"success": False, "error": "Payment Required: no credits remaining"})
    store = {"models": [{"name": "Qwen3.8-27B"}, {"name": "Bonsai 2 27B"}]}
    captured = io.StringIO()

    with _endpoint(url), contextlib.redirect_stdout(captured):
        per_backend = UT.gather_x(store)

    out = captured.getvalue()
    hits = [t for group in per_backend.values() for t in group]
    check("refused fetch: the Firecrawl path was actually taken (not the urllib fallback)",
          len(_Firecrawl.seen) > 0, len(_Firecrawl.seen))
    check("refused fetch: no model hits were invented", hits == [], hits)
    check("refused fetch: every backend's queries warned LOUDLY", out.count("[warn]") >= len(per_backend),
          out[:200])
    check("refused fetch: the warning carries Firecrawl's reason",
          "no credits remaining" in out, out[:200])
    check("refused fetch: it is not reported as a quiet search",
          "0 model hits" not in out or "[warn]" in out, out[:200])
    httpd.shutdown()


def test_a_mirror_error_page_is_an_upstream_outage_not_a_page():
    """THE MEASURED FAILURE (2026-10-16): lightbrd.com's origin answered 502, so
    Cloudflare served `Error code 502`, and Firecrawl reported `success: true`
    with that page in `data.markdown` plus the real status in
    `data.metadata.statusCode`. Every query then "succeeded" with zero models and
    the live check blamed the query set."""
    httpd, url = _serve({"success": True, "data": {
        "markdown": "# Bad gatewayError code 502\n\nVisit [cloudflare.com](https://www.cloudflare.com/5xx-error-landing?utm_source=errorcode_502) for more information.",
        "metadata": {"statusCode": 502, "title": "lightbrd.com | 502: Bad gateway"},
    }})

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?f=tweets&q=x", "k")

    check("outage: it RAISES instead of returning the error page as a page", bool(err), err or "(returned)")
    check("outage: it is classified as an UPSTREAM outage, not a refusal",
          "UpstreamOutage" in err, err)
    check("outage: it names the status the TARGET answered", "502" in err, err)
    httpd.shutdown()


def test_an_error_page_without_a_reported_status_is_still_an_outage():
    """Cloudflare's landing link + "Error code 5NN" is proof enough on its own:
    a response that reports no upstream status must still not be parsed as a
    page of posts."""
    httpd, url = _serve({"success": True, "data": {
        "markdown": "# Bad gatewayError code 504\n",
    }})

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?q=x", "k")

    check("outage (no status): it raises", bool(err), err or "(returned)")
    check("outage (no status): classified as an outage", "UpstreamOutage" in err, err)
    httpd.shutdown()


def test_firecrawl_410_gone_is_an_excused_outage_not_a_neutral_failure():
    """issue #1919: Firecrawl's OWN endpoint answered HTTP 410 Gone for every
    scrape (measured 2026-12-10, all 35 queries `HTTP Error 410: Gone`, runs
    48574254474 / 48584132418 / 48589456737). A non-2xx from Firecrawl raises at
    `urlopen` and was NOT classified in `fetch_via_firecrawl`, so it fell through
    `gather_x`'s generic handler as a NEUTRAL `failed` (`failed=35 outage=0
    refused=0 timeouts=0`) and `zero_hit_verdict` fell through every excusing
    prong to the misleading QUIET verdict — red on every open PR. A 410 (or 5xx)
    from Firecrawl's own endpoint is an EXTERNAL scrape-infrastructure failure:
    excuse it loudly like a mirror outage (#291), never a neutral failure."""
    httpd, url = _serve(b"", status=410)

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?f=tweets&q=x", "k")

    check("410: it RAISES instead of returning a page", bool(err), err or "(returned)")
    check("410: classified as an UPSTREAM OUTAGE (excused, loud), not a neutral failure",
          "UpstreamOutage" in err, err)
    check("410: it names the status Firecrawl's endpoint answered", "410" in err, err)
    httpd.shutdown()


def test_a_full_run_of_firecrawl_410s_is_a_non_blocking_outage():
    """End to end (issue #1919): every query's scrape answers HTTP 410 from
    Firecrawl's own endpoint, so `gather_x` must count them as OUTAGES and the
    verdict must not block. Before the fix they were neutral `failed` and the
    verdict fell to QUIET (exit 1), reding every open PR's auto-merge."""
    httpd, url = _serve(b"", status=410)
    stats: dict = {}
    captured = io.StringIO()

    with _endpoint(url), contextlib.redirect_stdout(captured):
        UT.gather_x({"models": [{"name": "Qwen3.8-27B"}]}, stats)

    httpd.shutdown()
    out = captured.getvalue()
    kind, code, _ = UT.zero_hit_verdict(stats)
    check("410 run: every query is counted as an OUTAGE, none as a neutral failure",
          stats["outage"] == stats["queries"] and stats["failed"] == 0, stats)
    check("410 run: the verdict is a non-blocking OUTAGE, not a quiet search",
          kind == "outage" and code == 0, (kind, code))
    check("410 run: it warns loudly per query and names the 410",
          out.count("[warn]") >= stats["queries"] and "410" in out, out[:300])


def test_firecrawl_5xx_is_an_excused_outage_too():
    """issue #1919: the SAME external-infrastructure classification covers
    Firecrawl's own 5xx. A `500` was previously a NEUTRAL `failed` —
    `is_upstream_timeout` only recognises 502/503/504/522 — so it too fell
    through `zero_hit_verdict` to the quiet verdict and red every PR. The fix
    classifies any 5xx from Firecrawl's own endpoint as an excused outage."""
    httpd, url = _serve(b"", status=500)

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?f=tweets&q=x", "k")

    check("5xx: classified as an UPSTREAM OUTAGE, not a neutral failure",
          "UpstreamOutage" in err, err)
    check("5xx: it names the status Firecrawl's endpoint answered", "500" in err, err)
    httpd.shutdown()


def test_a_bot_wall_is_a_refusal_not_an_outage():
    """A 403 challenge must stay OUR problem (still red): it is the scrape that
    failed, not the mirror that is down."""
    httpd, url = _serve({"success": True, "data": {
        "markdown": "# Just a moment...",
        "metadata": {"statusCode": 403, "title": "Just a moment..."},
    }})

    with _endpoint(url):
        err = _raises(UT.fetch_via_firecrawl, "https://lightbrd.com/search?q=x", "k")

    check("bot wall: it raises", bool(err), err or "(returned)")
    check("bot wall: classified as a REFUSAL, so it keeps failing the check",
          "FirecrawlRefusal" in err, err)
    httpd.shutdown()


def test_a_healthy_page_is_never_read_as_an_outage():
    """The guard must not eat a real page: a post page that happens to be served
    with a 200 and no upstream error is returned as before."""
    page = "# lightbrd\nQwen3.8 60 t/s on an RTX 4090\n"
    httpd, url = _serve({"success": True, "data": {
        "markdown": page, "metadata": {"statusCode": 200, "title": "lightbrd"}}})

    with _endpoint(url):
        out = UT.fetch_via_firecrawl("https://lightbrd.com/search?q=x", "k")

    check("healthy: the page is returned verbatim", out == page, out[:40])
    httpd.shutdown()


def test_the_verdict_tells_an_outage_from_a_refusal_and_a_quiet_search():
    """The three failures that all read as `0 model hits` must be told apart —
    an outage is infrastructure (loud, not blocking), a refusal and a quiet
    search are ours (loud, blocking)."""
    stats: dict = {}
    httpd, url = _serve({"success": True, "data": {
        "markdown": "# Bad gatewayError code 502\n",
        "metadata": {"statusCode": 502}}})
    with _endpoint(url), contextlib.redirect_stdout(io.StringIO()):
        UT.gather_x({"models": [{"name": "Qwen3.8-27B"}]}, stats)
    httpd.shutdown()
    kind, code, lines = UT.zero_hit_verdict(stats)
    check("verdict: a full outage classifies as 'outage'", kind == "outage", stats)
    check("verdict: an outage does NOT block (exit 0)", code == 0, code)
    check("verdict: the outage lines say the mirror is DOWN, loudly",
          all("[outage]" in ln for ln in lines) and "DOWN" in lines[0], lines[0])
    check("verdict: every query is counted as an outage, none as a quiet search",
          stats["outage"] == stats["queries"] and stats["refused"] == 0 == stats["with_hits"],
          stats)

    refused: dict = {}
    httpd, url = _serve({"success": False, "error": "Payment Required: no credits remaining"})
    with _endpoint(url), contextlib.redirect_stdout(io.StringIO()):
        UT.gather_x({"models": [{"name": "Qwen3.8-27B"}]}, refused)
    httpd.shutdown()
    kind, code, lines = UT.zero_hit_verdict(refused)
    check("verdict: a refusal classifies as 'refused'", kind == "refused", refused)
    check("verdict: a refusal BLOCKS (exit 1)", code == 1, code)
    check("verdict: it says the mirror was never reached",
          any("never reached" in ln for ln in lines), lines)

    quiet = {"queries": 4, "with_hits": 0, "outage": 0, "refused": 0, "failed": 0}
    kind, code, lines = UT.zero_hit_verdict(quiet)
    check("verdict: a reachable mirror with no hits is a QUIET SEARCH",
          kind == "quiet" and code == 1, (kind, code))
    check("verdict: the quiet-search line names the query set to look at",
          any("QUIET SEARCH" in ln and "query set" in ln for ln in lines), lines)

    partial = {"queries": 4, "with_hits": 0, "outage": 2, "refused": 0, "failed": 0}
    kind, code, lines = UT.zero_hit_verdict(partial)
    check("verdict: a PARTIAL outage stays blocking (an outage is only excused when every query is one)",
          kind == "quiet" and code == 1, (kind, code))
    check("verdict: the partial-outage line explains the strictness",
          any("EVERY query" in ln for ln in lines), lines)


def test_a_transport_failed_query_does_not_unmask_a_proven_outage():
    """ONE unclassifiable query must not flip a proven mirror outage to `quiet`.

    THE REGRESSION (issue #296), measured on run 38862487215 after #292 landed:
    `queries=24 with-hits=0 outage=23 refused=0 failed=1` — 23 queries proved the
    target's own `502` error page, one hit a connection-level error, and the verdict
    came back `quiet` (exit 1) blaming the query set. `live-smoke` gates
    `auto-merge`, so every open PR was blocked again by a query that proves nothing
    about the mirror either way.
    """

    # Given  the exact outcome of that run: 23 classified outages and 1 transport failure
    real = {"queries": 24, "with_hits": 0, "outage": 23, "refused": 0, "failed": 1,
            "outage_status": ["the target answered HTTP 502 (lightbrd.com | 502: Bad gateway)"],
            "reasons": ["<urlopen error [Errno 111] Connection refused>"]}

    # When   the verdict is taken
    kind, code, lines = UT.zero_hit_verdict(real)

    # Then   it is the mirror's outage, it does NOT block, and it does not blame the query set
    check("verdict(#296): 23 outages + 1 transport failure is an OUTAGE", kind == "outage", (kind, code))
    check("verdict(#296): it does NOT block (exit 0) — a down mirror must not stop every PR",
          code == 0, code)
    check("verdict(#296): the lines name the DOWN mirror and never say QUIET SEARCH",
          "DOWN" in lines[0] and not any("QUIET SEARCH" in ln for ln in lines), lines[0])
    check("verdict(#296): the unclassifiable query is REPORTED, not hidden",
          any("1 further querie" in ln for ln in lines), lines)

    # And    a wholesale transport failure proves no outage, so it is never excused
    none_proven = {"queries": 24, "with_hits": 0, "outage": 0, "refused": 0, "failed": 24}
    kind, code, _ = UT.zero_hit_verdict(none_proven)
    check("verdict(#296): 0 outages PROVEN is never excused as an outage",
          kind == "quiet" and code == 1, (kind, code))

    # And    a mirror that ANSWERED real pages still blocks, even with a failure beside it
    answered = {"queries": 24, "with_hits": 0, "outage": 10, "refused": 0, "failed": 1}
    kind, code, _ = UT.zero_hit_verdict(answered)
    check("verdict(#296): a mirror that answered 13 real pages stays red",
          kind == "quiet" and code == 1, (kind, code))

    # And    a refusal still wins over an outage: that one is OUR configuration
    both = {"queries": 24, "with_hits": 0, "outage": 20, "refused": 1, "failed": 0,
            "reasons": ["Payment Required: no credits remaining"]}
    kind, code, _ = UT.zero_hit_verdict(both)
    check("verdict(#296): a refusal wins over an outage (ours, blocking)",
          kind == "refused" and code == 1, (kind, code))


def test_the_live_check_exits_zero_on_an_outage_and_non_zero_otherwise():
    """THE REGRESSION, at the level it actually hurt: the exit code of
    `make validate-fetch` (`python3 scripts/update_trending.py --fetch
    --require-hits --dry-run`), because that job gates qa-validate's
    `auto-merge` — so a red one stopped EVERY open PR at once (issue #291) while
    a quiet search must still be caught."""
    root = Path(__file__).resolve().parent.parent
    cli = [sys.executable, str(root / "scripts" / "update_trending.py"),
           "--fetch", "--require-hits", "--dry-run"]

    def run_against(payload):
        httpd, url = _serve(payload)
        env = dict(os.environ, FIRECRAWL_SCRAPE_URL=url, FIRECRAWL_API_KEY="fc-test-key")
        try:
            p = subprocess.run(cli, cwd=str(root), env=env, capture_output=True,
                               text=True, timeout=300)
        finally:
            httpd.shutdown()
        return p.returncode, p.stdout + p.stderr

    code, out = run_against({"success": True, "data": {
        "markdown": "# Bad gatewayError code 502\n\nVisit [cloudflare.com](https://www.cloudflare.com/5xx-error-landing?utm_source=errorcode_502)",
        "metadata": {"statusCode": 502, "title": "lightbrd.com | 502: Bad gateway"}}})
    check("live check on a DOWN mirror: exit 0 (not blocking a PR)", code == 0, f"exit={code}\n{out[-800:]}")
    check("live check on a DOWN mirror: it SAYS the mirror is down",
          "[outage]" in out and "DOWN" in out, out[-800:])
    check("live check on a DOWN mirror: it no longer claims a quiet search",
          "returned 0 model hits" not in out, out[-800:])
    check("live check: the outcome counts are printed (issue #293)",
          "fetch outcomes:" in out and "outage=" in out, out[-800:])

    code, out = run_against({"success": False, "error": "Payment Required: no credits remaining"})
    check("live check on a REFUSED scrape: still exit non-zero", code != 0, f"exit={code}\n{out[-500:]}")
    check("live check on a REFUSED scrape: it names the refusal",
          "REFUSED" in out and "no credits remaining" in out, out[-500:])

    code, out = run_against({"success": True, "data": {
        "markdown": "# lightbrd\nnothing to see here\n", "metadata": {"statusCode": 200}}})
    check("live check on a healthy mirror with no hits: still exit non-zero",
          code != 0, f"exit={code}\n{out[-500:]}")
    check("live check on a healthy mirror with no hits: it says QUIET SEARCH",
          "QUIET SEARCH" in out, out[-500:])


def test_the_endpoint_seam_defaults_to_firecrawl():
    """The seam exists for tests only: with no override the client targets the
    real Firecrawl API."""
    saved = os.environ.pop("FIRECRAWL_SCRAPE_URL", None)
    try:
        check("seam: the default is Firecrawl's real v1 scrape endpoint",
              UT.DEFAULT_FIRECRAWL_SCRAPE_URL == "https://api.firecrawl.dev/v1/scrape",
              UT.DEFAULT_FIRECRAWL_SCRAPE_URL)
        check("seam: with no override the client does NOT point somewhere else",
              UT.firecrawl_scrape_url() == UT.DEFAULT_FIRECRAWL_SCRAPE_URL,
              UT.firecrawl_scrape_url())
        check("seam: an empty override does not blank the endpoint",
              _endpoint_defaults_to_firecrawl_with_empty_env())
    finally:
        if saved is not None:
            os.environ["FIRECRAWL_SCRAPE_URL"] = saved


def _endpoint_defaults_to_firecrawl_with_empty_env() -> bool:
    os.environ["FIRECRAWL_SCRAPE_URL"] = "  "
    try:
        return UT.firecrawl_scrape_url() == UT.DEFAULT_FIRECRAWL_SCRAPE_URL
    finally:
        os.environ.pop("FIRECRAWL_SCRAPE_URL", None)


def test_a_total_transport_timeout_is_a_non_blocking_outage():
    stats = {"queries": 12, "with_hits": 0, "outage": 0, "refused": 0,
             "failed": 12, "timeouts": 12, "reasons": ["The read operation timed out"]}
    kind, code, lines = UT.zero_hit_verdict(stats)
    check("all queries timing out is an outage", kind == "outage" and code == 0, kind)
    check("the verdict names the unreachable mirror", any("UNREACHABLE" in line for line in lines), lines[:1])


def test_a_partial_timeout_stays_red():
    stats = {"queries": 12, "with_hits": 0, "outage": 0, "refused": 0,
             "failed": 1, "timeouts": 1, "reasons": ["The read operation timed out"]}
    kind, code, lines = UT.zero_hit_verdict(stats)
    check("a partial timeout is not excused", kind == "quiet" and code == 1, kind)


def test_a_timeout_mixed_with_a_neutral_failed_query_is_an_outage():
    """issue #1707: the timeout prong used a STRICTER discriminator than the
    error-page prong. 34 read timeouts + ONE `Connection refused` (35 queries,
    all failed, 34 recognised) was reported as QUIET SEARCH (exit 1) and red
    `live-smoke` on every open PR, while the identical shape expressed as error
    pages was a non-blocking OUTAGE (exit 0). A `failed` query proves nothing
    about the mirror either way (issue #296)."""
    reasons = ["The read operation timed out"] * 34 + ["<urlopen error [Errno 111] Connection refused>"]
    stats = {"queries": len(reasons), "with_hits": 0, "outage": 0, "refused": 0,
             "failed": len(reasons),
             "timeouts": sum(1 for r in reasons if UT.is_upstream_timeout(RuntimeError(r))),
             "reasons": reasons}
    check("the unclassifiable failure is NOT counted as a recognised timeout",
          stats["timeouts"] == 34 and stats["failed"] == 35, stats["timeouts"])
    kind, code, lines = UT.zero_hit_verdict(stats)
    check("34 timeouts + 1 neutral failure is an OUTAGE, not a quiet search",
          kind == "outage" and code == 0, (kind, code))
    check("the lines still name the unreachable mirror",
          any("UNREACHABLE" in ln for ln in lines), lines[:1])
    check("the neutral failure is REPORTED, not hidden",
          any("1 further querie" in ln and "another reason" in ln for ln in lines), lines)


def test_the_timeout_and_error_page_prongs_share_a_discriminator():
    """Both prongs must classify the same unreachable-mirror shape the same way.
    The #1699 timeout prong carried an extra `timeouts + outage == queries` sum
    equality the error-page prong lacked; #1707 removes it. Keep the two prongs
    on ONE discriminator so a future edit cannot silently re-introduce the
    stricter one."""
    import inspect
    src = inspect.getsource(UT.zero_hit_verdict)
    check("neither prong carries a sum-equality discriminator",
          "outage == queries" not in src and "timeouts + outage" not in src, src)
    check("both prongs require not-answered and not-with-hits",
          src.count("not with_hits") >= 2 and src.count("not answered") >= 2,
          (src.count("not with_hits"), src.count("not answered")))
    # The neutral-failure shape and its error-page twin must agree.
    transport = {"queries": 24, "with_hits": 0, "outage": 0, "refused": 0,
                 "failed": 24, "timeouts": 23, "reasons": ["The read operation timed out"]}
    pages = {"queries": 24, "with_hits": 0, "outage": 23, "refused": 0,
             "failed": 1, "timeouts": 0,
             "outage_status": ["the target answered HTTP 502 (lightbrd.com | 502: Bad gateway)"],
             "reasons": ["<urlopen error [Errno 111] Connection refused>"]}
    for label, stats in (("transport", transport), ("error-page", pages)):
        kind, code, _ = UT.zero_hit_verdict(stats)
        check(f"the {label} shape is a non-blocking outage", kind == "outage" and code == 0,
              (label, kind, code))


def test_timeout_family_recognises_gateway_and_read_timeouts():
    check("read timeout recognised", UT.is_upstream_timeout(RuntimeError("The read operation timed out")))
    check("HTTP 522 recognised", UT.is_upstream_timeout(RuntimeError("target answered HTTP 522")))
    # issue #1699: the gateway-error family is the same unreachable mirror as a read
    # timeout, so it must count — one of these among otherwise-timed-out queries used
    # to flip a real outage to a false `quiet` (run 45526182085).
    check("HTTP 502 Bad Gateway recognised",
          UT.is_upstream_timeout(RuntimeError("HTTP Error 502: Bad Gateway")))
    check("bare 502 recognised", UT.is_upstream_timeout(RuntimeError("502 Server Error for url")))
    check("HTTP 503 Service Unavailable recognised",
          UT.is_upstream_timeout(RuntimeError("503 Server Error: Service Unavailable for url")))
    check("gateway error wording recognised",
          UT.is_upstream_timeout(RuntimeError("upstream returned a gateway error")))
    check("ordinary error is not a timeout", not UT.is_upstream_timeout(RuntimeError("connection refused")))


def test_a_gateway_code_needs_an_http_status_shape():
    """issue #1714: bare digits in a reason string are NOT a gateway failure.

    Since #1707 the timeout prong's `timeouts > 0` is the sole discriminator of
    the non-blocking outage verdict. A reason that merely CONTAINS a gateway
    status number used to flip a genuine blocking quiet search to outage/0,
    removing the `live-smoke` gate on auto-merge. The real HTTP status SHAPES
    must still count (measured run 45526182085)."""
    incidental = "parsed 502 bytes from the page"
    check("an incidental 502 is NOT a gateway timeout",
          not UT.is_upstream_timeout(RuntimeError(incidental)))
    for code in (503, 504, 522):
        text = f"parsed {code} bytes from the page"
        check(f"an incidental {code} is NOT a gateway timeout",
              not UT.is_upstream_timeout(RuntimeError(text)))

    check("the measured HTTP Error 502 shape is still recognised",
          UT.is_upstream_timeout(RuntimeError("HTTP Error 502: Bad Gateway")))
    check("an HTTP 522 status shape is recognised",
          UT.is_upstream_timeout(RuntimeError("target answered HTTP 522")))
    check("a statusCode: 502 shape is recognised",
          UT.is_upstream_timeout(RuntimeError("metadata statusCode: 502")))
    check("a 502 Bad Gateway shape is recognised",
          UT.is_upstream_timeout(RuntimeError("upstream returned 502 Bad Gateway")))

    reasons = [incidental] * 35
    stats = {"queries": len(reasons), "with_hits": 0, "outage": 0, "refused": 0,
             "failed": len(reasons),
             "timeouts": sum(1 for r in reasons if UT.is_upstream_timeout(RuntimeError(r))),
             "reasons": reasons}
    check("no incidental digit is counted as a timeout", stats["timeouts"] == 0, stats["timeouts"])
    kind, code, _ = UT.zero_hit_verdict(stats)
    check("a run with only incidental gateway digits stays quiet/exit 1",
          kind == "quiet" and code == 1, (kind, code))


def test_a_single_gateway_error_among_timeouts_is_an_outage():
    """THE MEASURED FAILURE (issue #1699): run 45526182085 had 34 read timeouts and ONE
    `HTTP Error 502: Bad Gateway`. `is_upstream_timeout` missed the 502, so
    `timeouts=34 != 35`, the total-outage prong never fired, and `live-smoke` reported a
    QUIET SEARCH on a reachable mirror — red, blocking every open PR's auto-merge. Six
    minutes later 35/35 plain timeouts under the SAME code printed `[outage]` and stayed
    green. Identical shape, opposite verdicts."""
    reasons = ["The read operation timed out"] * 34 + ["HTTP Error 502: Bad Gateway"]
    # Derive the counter EXACTLY as gather_x does (`failed` for every exception,
    # `timeouts` only when is_upstream_timeout recognises it) so the guard fails on
    # the classification rather than on a hand-typed number.
    stats = {"queries": len(reasons), "with_hits": 0, "outage": 0, "refused": 0,
             "failed": len(reasons),
             "timeouts": sum(1 for r in reasons if UT.is_upstream_timeout(RuntimeError(r))),
             "reasons": reasons}
    check("the gateway error is counted as a transport failure, like the timeouts",
          stats["timeouts"] == stats["queries"], stats["timeouts"])
    kind, code, lines = UT.zero_hit_verdict(stats)
    check("one gateway error among timeouts is an OUTAGE, not a quiet search",
          kind == "outage" and code == 0, (kind, code))
    check("the outage line still names the unreachable mirror",
          any("UNREACHABLE" in line for line in lines), lines[:1])

    # A half-answering mirror is never excused: one genuinely answered query keeps red.
    answered = dict(stats, failed=34, timeouts=34, reasons=reasons[:-1])
    kind, code, lines = UT.zero_hit_verdict(answered)
    check("one answered query keeps the quiet (blocking) verdict",
          kind == "quiet" and code == 1, (kind, code))

    # Wiring pin: the counter above is derived the way `gather_x` derives it, so a
    # guard that only reads this function cannot notice the call being deleted.
    import inspect
    check("gather_x consults is_upstream_timeout when an exception escapes",
          "is_upstream_timeout(e)" in inspect.getsource(UT.gather_x))


def test_fetch_timeout_seam_is_wired_to_urlopen():
    import inspect
    src = inspect.getsource(UT.fetch_lightbrd)
    check("direct fetch uses the bounded timeout seam", "timeout=FETCH_TIMEOUT" in src)
    fc_src = inspect.getsource(UT.fetch_via_firecrawl)
    check("Firecrawl fetch uses the bounded timeout seam", "FETCH_TIMEOUT" in fc_src)
    check("CLI exposes --fetch-timeout", "--fetch-timeout" in (ROOT / "scripts/update_trending.py").read_text(encoding="utf-8"))



def main() -> int:
    print("firecrawl fetch client: a refusal is loud, never a quiet search")
    test_a_successful_scrape_returns_the_page_and_builds_the_right_request()
    test_a_refused_scrape_raises_and_quotes_firecrawl()
    test_a_200_without_a_page_raises()
    test_a_non_json_body_raises()
    test_a_refused_scrape_warns_per_query_instead_of_reporting_a_quiet_search()
    test_a_mirror_error_page_is_an_upstream_outage_not_a_page()
    test_an_error_page_without_a_reported_status_is_still_an_outage()
    test_firecrawl_410_gone_is_an_excused_outage_not_a_neutral_failure()
    test_a_full_run_of_firecrawl_410s_is_a_non_blocking_outage()
    test_firecrawl_5xx_is_an_excused_outage_too()
    test_a_bot_wall_is_a_refusal_not_an_outage()
    test_a_healthy_page_is_never_read_as_an_outage()
    test_the_verdict_tells_an_outage_from_a_refusal_and_a_quiet_search()
    test_a_transport_failed_query_does_not_unmask_a_proven_outage()
    test_the_live_check_exits_zero_on_an_outage_and_non_zero_otherwise()
    test_the_endpoint_seam_defaults_to_firecrawl()
    test_a_total_transport_timeout_is_a_non_blocking_outage()
    test_a_partial_timeout_stays_red()
    test_a_timeout_mixed_with_a_neutral_failed_query_is_an_outage()
    test_the_timeout_and_error_page_prongs_share_a_discriminator()
    test_timeout_family_recognises_gateway_and_read_timeouts()
    test_a_gateway_code_needs_an_http_status_shape()
    test_a_single_gateway_error_among_timeouts_is_an_outage()
    test_fetch_timeout_seam_is_wired_to_urlopen()
    print(f"\nPASSED {_PASS} | FAILED {_FAIL}")
    return 1 if _FAIL else 0


if __name__ == "__main__":
    raise SystemExit(main())
