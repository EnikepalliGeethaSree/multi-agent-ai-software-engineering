"""Runs inside the Docker sandbox: baseline test run, then one test run per suggested fix.

/work  = isolated copy of the clean repository at its pinned commit (the original clone is untouched)
/in/fixes.json = the fixes to validate; /out = results. Each fix is applied to a fresh copy of the one
file it edits, the test suite is run, and the file is restored before the next fix.
"""

import json
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

REPO = os.environ["REPO"]
TEST_CMD = os.environ.get("TEST_CMD", "python -m pytest tests -q -p no:cacheprovider")
TIMEOUT = int(os.environ.get("TEST_TIMEOUT", "1800"))


def run_tests(tag):
    xml = f"/out/junit_{tag}.xml"
    t = time.time()
    try:
        p = subprocess.run(f"{TEST_CMD} --junitxml={xml}", shell=True, cwd="/work",
                           capture_output=True, text=True, timeout=TIMEOUT)
        code = p.returncode
        tail = (p.stdout + p.stderr)[-3000:]
    except subprocess.TimeoutExpired:
        return {"status": "timeout", "seconds": round(time.time() - t, 1)}
    res = {"exit": code, "seconds": round(time.time() - t, 1), "tail": tail}
    if not os.path.exists(xml):
        res["status"] = "no_report"
        return res
    failed, total, skipped = set(), 0, 0
    for case in ET.parse(xml).getroot().iter("testcase"):
        total += 1
        tid = f"{case.get('classname')}::{case.get('name')}"
        if case.find("failure") is not None or case.find("error") is not None:
            failed.add(tid)
        elif case.find("skipped") is not None:
            skipped += 1
    res.update(status="ran", tests=total, failed=sorted(failed), skipped=skipped)
    return res


def apply(fix):
    """Apply the fix's unified diff (every hunk must match the file exactly at its line)."""
    import re
    path = os.path.join("/work", fix["repo_path"])
    with open(path, encoding="utf-8") as f:
        lines = f.read().split("\n")
    hunks, cur = [], None
    for l in fix["diff"].split("\n"):
        m = re.match(r"@@ -(\d+)(?:,\d+)? \+\d+(?:,\d+)? @@", l)
        if m:
            cur = {"start": int(m.group(1)), "old": [], "new": []}
            hunks.append(cur)
        elif cur is not None and not l.startswith(("---", "+++")):
            if l.startswith("-"):
                cur["old"].append(l[1:])
            elif l.startswith("+"):
                cur["new"].append(l[1:])
            elif l.startswith(" ") or l == "":
                cur["old"].append(l[1:])
                cur["new"].append(l[1:])
    for h in hunks:  # trailing empty context produced by the final newline
        while h["old"] and h["new"] and h["old"][-1] == "" and h["new"][-1] == "":
            h["old"].pop(); h["new"].pop()
    if not hunks:
        return False, "no hunk in diff"
    for h in sorted(hunks, key=lambda h: -h["start"]):
        s0 = h["start"] - 1
        if lines[s0:s0 + len(h["old"])] != h["old"]:
            return False, "original lines differ from the diff"
        lines[s0:s0 + len(h["old"])] = h["new"]
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return True, ""


def main():
    fixes = json.load(open("/in/fixes.json"))
    results = {"repo": REPO, "test_cmd": TEST_CMD, "baseline": run_tests("baseline"), "fixes": []}
    json.dump(results, open("/out/results.json", "w"), indent=1)
    base_failed = set(results["baseline"].get("failed", []))
    for fx in fixes:
        path = os.path.join("/work", fx["repo_path"])
        backup = path + ".orig_fixval"
        shutil.copy2(path, backup)
        row = {k: fx[k] for k in ("id", "source", "rule_id", "verified", "repo_path")}
        ok, why = apply(fx)
        row["applied"] = ok
        if not ok:
            row["outcome"] = "not_applied"
            row["reason"] = why
        else:
            comp = subprocess.run([sys.executable, "-m", "py_compile", path], capture_output=True)
            if comp.returncode:
                row["outcome"] = "does_not_compile"
            else:
                r = run_tests(fx["id"])
                row["run"] = {k: v for k, v in r.items() if k != "tail"}
                if r["status"] != "ran":
                    row["tail"] = r.get("tail", "")[-1500:]
                    broken = r.get("exit") in (2, 3, 4) and results["baseline"].get("status") == "ran"
                    row["outcome"] = "regression_collection" if broken else "inconclusive_" + r["status"]
                else:
                    new_fail = sorted(set(r["failed"]) - base_failed)
                    fixed = sorted(base_failed - set(r["failed"]))
                    row["new_failures"] = new_fail[:20]
                    row["n_new_failures"] = len(new_fail)
                    row["n_previously_failing_now_pass"] = len(fixed)
                    if r["tests"] < results["baseline"].get("tests", 0) * 0.9:
                        row["outcome"] = "regression_collection"  # tests vanished: import/collection error
                    elif new_fail:
                        row["outcome"] = "regression_tests_fail"
                    else:
                        row["outcome"] = "no_regression_detected"
        shutil.move(backup, path)
        results["fixes"].append(row)
        json.dump(results, open("/out/results.json", "w"), indent=1)
        print(fx["id"], row["outcome"], flush=True)


main()
