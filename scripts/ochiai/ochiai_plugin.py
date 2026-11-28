"""pytest plugin loaded inside the Docker sandbox for the Ochiai baseline.

It switches the coverage context to the pytest node id of the running test and records each test's
outcome, so that per-test coverage (the spectrum) and pass/fail labels come from one run.
Works with old pytest versions (3.x), because it uses only long-standing hooks.
"""

import json
import os

try:
    import coverage
except ImportError:  # pragma: no cover
    coverage = None

_OUT = os.environ.get("OCHIAI_OUTCOMES", "/out/outcomes.json")
_results = {}


def _cov():
    if coverage is None:
        return None
    cur = getattr(coverage.Coverage, "current", None)
    return cur() if cur else None


def pytest_runtest_setup(item):
    cov = _cov()
    if cov is not None:
        cov.switch_context(item.nodeid)


def pytest_runtest_teardown(item, nextitem):
    cov = _cov()
    if cov is not None:
        cov.switch_context("")


def pytest_runtest_logreport(report):
    nid = report.nodeid
    prev = _results.get(nid)
    if report.when == "call":
        _results[nid] = report.outcome  # passed / failed / skipped
    elif report.failed and prev is None:
        _results[nid] = "error"
    elif report.skipped and prev is None:
        _results[nid] = "skipped"


def pytest_sessionfinish(session, exitstatus):
    with open(_OUT, "w") as f:
        json.dump(_results, f)
