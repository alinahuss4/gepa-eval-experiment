"""Compute the section 5 measures from the saved runs.

Reads results/{tag}baseline_runs.json and results/{tag}final_runs.json, writes
results/{tag}results_table.md and prints the same table.

With no EVAL_TAG this reports the headline run. Set EVAL_TAG=reason_s1,
score_s0 and so on to report one of the other arms.
"""

from __future__ import annotations

import json
import os
import pathlib
import statistics
from collections import Counter

RESULTS = pathlib.Path("results")
TAG = os.environ.get("EVAL_TAG", "")
PREFIX = f"{TAG}_" if TAG else ""
LABELS = ("MATCH", "NO_MATCH", "NEEDS_INFO")


def measures(cases: list[dict]) -> dict:
    n = len(cases)
    correct = sum(c["correct"] for c in cases)
    return {
        "n": n,
        "correct": correct,
        "accuracy": correct / n if n else 0.0,
        "false_match": [c for c in cases
                        if c["predicted"] == "MATCH" and c["expected"] != "MATCH"],
        "unnecessary_needs_info": [
            c for c in cases
            if c["predicted"] == "NEEDS_INFO" and c["expected"] != "NEEDS_INFO"
        ],
        "by_label": {
            lab: {
                "n": len([c for c in cases if c["expected"] == lab]),
                "correct": sum(c["correct"] for c in cases if c["expected"] == lab),
            }
            for lab in LABELS
        },
        "predicted_dist": Counter(c["predicted"] for c in cases),
    }


def pct(c: int, n: int) -> str:
    return f"{c}/{n} ({c / n * 100:.1f}%)" if n else "-"


def majority(runs: list[list[dict]]) -> dict[str, str]:
    """Modal prediction per case across repeats."""
    per_case: dict[str, list[str]] = {}
    for cases in runs:
        for c in cases:
            per_case.setdefault(c["id"], []).append(c["predicted"])
    return {cid: Counter(v).most_common(1)[0][0] for cid, v in per_case.items()}


def main() -> None:
    base = json.loads(
        (RESULTS / f"{PREFIX}baseline_runs.json").read_text(encoding="utf-8")
    )
    final = json.loads(
        (RESULTS / f"{PREFIX}final_runs.json").read_text(encoding="utf-8")
    )

    out: list[str] = []

    def w(line: str = "") -> None:
        out.append(line)
        print(line)

    base_test_runs = [v["cases"] for k, v in final["runs"].items()
                      if k.startswith("baseline_test_run")]
    opt_test_runs = [v["cases"] for k, v in final["runs"].items()
                     if k.startswith("optimized_test_run")]

    runs: dict[str, list[dict]] = {
        "baseline train": base["splits"]["train"]["cases"],
        "baseline val": base["splits"]["val"]["cases"],
        "optimized train": final["runs"]["optimized_train"]["cases"],
        "optimized val": final["runs"]["optimized_val"]["cases"],
    }
    for i, c in enumerate(base_test_runs, 1):
        runs[f"baseline test run {i}"] = c
    for i, c in enumerate(opt_test_runs, 1):
        runs[f"optimized test run {i}"] = c

    m = {k: measures(v) for k, v in runs.items()}

    w(f"# Results{' - ' + TAG if TAG else ''}")
    w()

    # --- headline: test distribution ---
    w("## B0. Test-set accuracy across repeats")
    w()
    for label, rs in (("baseline", base_test_runs), ("optimized", opt_test_runs)):
        scores = [sum(c["correct"] for c in r) for r in rs]
        n = len(rs[0])
        w(f"- **{label}**: {scores} out of {n} "
          f"-> mean {statistics.mean(scores):.1f}/{n} "
          f"({statistics.mean(scores) / n * 100:.1f}%), "
          f"range {min(scores)}-{max(scores)}")
    bs = [sum(c["correct"] for c in r) for r in base_test_runs]
    os_ = [sum(c["correct"] for c in r) for r in opt_test_runs]
    n = len(base_test_runs[0])
    w()
    w(f"- gap in means: **{statistics.mean(os_) - statistics.mean(bs):.1f} cases "
      f"({(statistics.mean(os_) - statistics.mean(bs)) / n * 100:.1f} pp)**")
    w(f"- within-prompt spread: baseline {max(bs) - min(bs)} case(s), "
      f"optimized {max(os_) - min(os_)} case(s)")
    w(f"- ranges overlap: **{'yes' if min(os_) <= max(bs) else 'no'}**")
    w()

    w("## B1. False MATCH (reported first: the costliest error)")
    w()
    w("| run | false MATCH | cases |")
    w("|---|---|---|")
    for k in runs:
        fm = m[k]["false_match"]
        ids = ", ".join(f"{c['id']} (exp {c['expected']})" for c in fm) or "-"
        w(f"| {k} | {len(fm)}/{m[k]['n']} | {ids} |")
    w()

    w("## B2. Accuracy, every run")
    w()
    w("| run | accuracy |")
    w("|---|---|")
    for k in runs:
        w(f"| {k} | {pct(m[k]['correct'], m[k]['n'])} |")
    w()

    w("## B3. Unnecessary NEEDS_INFO")
    w()
    w("| run | count | cases |")
    w("|---|---|---|")
    for k in runs:
        un = m[k]["unnecessary_needs_info"]
        ids = ", ".join(f"{c['id']} (exp {c['expected']})" for c in un) or "-"
        w(f"| {k} | {len(un)}/{m[k]['n']} | {ids} |")
    w()

    w("## B4. Accuracy by expected label")
    w()
    w("| run | MATCH | NO_MATCH | NEEDS_INFO |")
    w("|---|---|---|---|")
    for k in runs:
        bl = m[k]["by_label"]
        cells = " | ".join(pct(bl[l]["correct"], bl[l]["n"]) for l in LABELS)
        w(f"| {k} | {cells} |")
    w()

    w("## B5. Predicted label distribution (is it just saying NEEDS_INFO more?)")
    w()
    w("| run | MATCH | NO_MATCH | NEEDS_INFO |")
    w("|---|---|---|---|")
    for k in runs:
        d = m[k]["predicted_dist"]
        w(f"| {k} | {d.get('MATCH', 0)} | {d.get('NO_MATCH', 0)} "
          f"| {d.get('NEEDS_INFO', 0)} |")
    w()

    w("## B6. Changed decisions on the test set")
    w()
    w("Modal prediction across all repeats, so a single flaky run cannot "
      "manufacture a change.")
    w()
    bmaj = majority(base_test_runs)
    omaj = majority(opt_test_runs)
    expected = {c["id"]: c["expected"] for c in base_test_runs[0]}
    fixed, broken, changed_same = [], [], []
    for cid in sorted(expected):
        bp, op, exp = bmaj[cid], omaj[cid], expected[cid]
        if bp == op:
            continue
        if bp != exp and op == exp:
            fixed.append((cid, bp, op, exp))
        elif bp == exp and op != exp:
            broken.append((cid, bp, op, exp))
        else:
            changed_same.append((cid, bp, op, exp))

    w(f"- fixed by the optimized prompt: **{len(fixed)}**")
    for cid, bp, op, exp in fixed:
        w(f"  - {cid}: {bp} -> {op} (expected {exp})")
    w(f"- made worse: **{len(broken)}**")
    for cid, bp, op, exp in broken:
        w(f"  - {cid}: {bp} -> {op} (expected {exp})")
    w(f"- changed but still wrong: **{len(changed_same)}**")
    for cid, bp, op, exp in changed_same:
        w(f"  - {cid}: {bp} -> {op} (expected {exp})")
    w()

    w("## B7. Remaining errors under the optimized prompt")
    w()
    for k in runs:
        if not k.startswith("optimized"):
            continue
        bad = [c for c in runs[k] if not c["correct"]]
        ids = ", ".join(f"{c['id']} ({c['predicted']} vs {c['expected']})"
                        for c in bad) or "none"
        w(f"- {k}: {ids}")
    w()

    path = RESULTS / f"{PREFIX}results_table.md"
    path.write_text("\n".join(out), encoding="utf-8")
    print(f"\nsaved -> {path.as_posix()}")


if __name__ == "__main__":
    main()
