"""Experiment runner.

Adapted from pydantic/pydantic-stack-demo/pai-gepa-prompt-optimization/run_optimization.py.
Differences: no Logfire (the brief forbids it), Anthropic models, three fixed
splits instead of one case list, and GEPA is given train+val only.

Commands
  baseline            procedure step 1: baseline instruction on all three splits
  optimize            procedure step 2+3: GEPA on train+val, saves candidates
  final               procedure step 4: test twice per prompt, train/val once
"""

from __future__ import annotations

import argparse
import asyncio
import json
import pathlib
import sys
from typing import Any

from adapter import create_adapter
from evals import DATASETS, optimization_dataset
from task import (
    BASELINE_INSTRUCTION,
    PROPOSER_MODEL,
    PROPOSER_USAGE,
    TASK_MODEL,
    TASK_USAGE,
    advert_agent,
    classify_advert,
)

RESULTS = pathlib.Path("results")
RESULTS.mkdir(exist_ok=True)

# EVAL_TAG prefixes output filenames so each arm (reason_s1, score_s0, ...)
# is kept side by side instead of overwriting. No tag = the headline run.
import os

TAG = os.environ.get("EVAL_TAG", "")
PREFIX = f"{TAG}_" if TAG else ""


def run_split(split: str, instruction: str) -> dict[str, Any]:
    """Run one split under one instruction; return per-case predictions."""
    dataset = DATASETS[split]

    async def go():
        with advert_agent.override(instructions=instruction):
            return await dataset.evaluate(classify_advert, max_concurrency=5)

    report = asyncio.run(go())

    cases = []
    for rc in report.cases:
        cases.append(
            {
                "id": rc.name,
                "predicted": rc.output,
                "expected": rc.expected_output,
                "correct": rc.output == rc.expected_output,
                "scenarios": getattr(rc.metadata, "scenarios", []),
            }
        )
    for f in getattr(report, "failures", []):
        cases.append(
            {
                "id": f.name,
                "predicted": None,
                "expected": f.expected_output,
                "correct": False,
                "error": str(getattr(f, "error", "unknown")),
                "scenarios": [],
            }
        )
    cases.sort(key=lambda c: c["id"])

    n = len(cases)
    correct = sum(c["correct"] for c in cases)
    return {
        "split": split,
        "n": n,
        "correct": correct,
        "accuracy": correct / n if n else 0.0,
        "cases": cases,
    }


def report_line(res: dict[str, Any]) -> str:
    return (
        f"  {res['split']:<6} {res['correct']:>2}/{res['n']:<3} "
        f"= {res['accuracy'] * 100:5.1f}%"
    )


def cmd_baseline() -> None:
    print("=" * 70)
    print("STEP 1: BASELINE INSTRUCTION ON ALL THREE SPLITS")
    print("=" * 70)
    print(f"task model: {TASK_MODEL}")
    print(f"instruction: {BASELINE_INSTRUCTION!r}\n")

    out = {"instruction": BASELINE_INSTRUCTION, "model": TASK_MODEL, "splits": {}}
    for split in ("train", "val", "test"):
        res = run_split(split, BASELINE_INSTRUCTION)
        out["splits"][split] = res
        print(report_line(res))

    out["usage"] = {
        "task_model": TASK_USAGE.__dict__ | {"cost_usd": TASK_USAGE.cost(TASK_MODEL)},
    }
    (RESULTS / f"{PREFIX}baseline_runs.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8"
    )
    print(f"\ntask model usage: {TASK_USAGE.summary(TASK_MODEL)}")
    print(f"saved -> results/{PREFIX}baseline_runs.json")

    train_acc = out["splits"]["train"]["accuracy"]
    if train_acc >= 0.95:
        print("\n" + "!" * 70)
        print(f"CHECKPOINT (brief 4.5): baseline training accuracy is "
              f"{train_acc * 100:.1f}% (>= 95%).")
        print("Stop and report to the user before optimizing.")
        print("!" * 70)


def cmd_optimize(max_calls: int, minibatch: int, seed: int = 0) -> None:
    from gepa.api import optimize

    print("=" * 70)
    print(f"STEP 2: GEPA ON TRAIN+VAL (max_metric_calls={max_calls}, "
          f"reflection_minibatch_size={minibatch})")
    print("=" * 70)
    print(f"task model: {TASK_MODEL}\nproposer:   {PROPOSER_MODEL}")
    print(f"cases in optimization set: {len(optimization_dataset.cases)} "
          f"(train 30 + val 10; test excluded)\n")

    adapter = create_adapter(
        dataset=optimization_dataset,
        task=classify_advert,
        agent=advert_agent,
        proposer_model=PROPOSER_MODEL,
        max_concurrency=5,
    )

    train_cases = [c for c in optimization_dataset.cases if c.metadata.split == "train"]
    val_cases = [c for c in optimization_dataset.cases if c.metadata.split == "val"]

    seed_candidate = {"instructions": json.dumps(BASELINE_INSTRUCTION)}

    result = optimize(
        seed_candidate=seed_candidate,
        trainset=train_cases,
        valset=val_cases,
        adapter=adapter,
        max_metric_calls=max_calls,
        # Raised from GEPA's default of 3. At 3, a minibatch almost never
        # contained one of the baseline's 2 training errors, so every iteration
        # hit "All subsample scores perfect ... Skipping" and GEPA proposed
        # nothing. 10 gives roughly a 56% chance of including an error.
        reflection_minibatch_size=minibatch,
        display_progress_bar=True,
        seed=seed,
    )

    best = json.loads(result.best_candidate["instructions"])

    payload = {
        "max_metric_calls": max_calls,
        "reflection_minibatch_size": minibatch,
        "seed": seed,
        "task_model": TASK_MODEL,
        "proposer_model": PROPOSER_MODEL,
        "feedback_mode": os.environ.get("EVAL_FEEDBACK", "reason"),
        "baseline_instruction": BASELINE_INSTRUCTION,
        "best_instruction": best,
        "best_score": getattr(result, "best_score", None),
        "candidates_proposed": adapter.candidates,
        "usage": {
            "task_model": TASK_USAGE.__dict__
            | {"cost_usd": TASK_USAGE.cost(TASK_MODEL)},
            "proposer_model": PROPOSER_USAGE.__dict__
            | {"cost_usd": PROPOSER_USAGE.cost(PROPOSER_MODEL)},
        },
    }
    (RESULTS / f"{PREFIX}optimization.json").write_text(
        json.dumps(payload, indent=2, default=str), encoding="utf-8"
    )
    (RESULTS / f"{PREFIX}optimized_prompt.txt").write_text(best, encoding="utf-8")

    print(f"\nproposals made: {len(adapter.candidates)}")
    print(f"task model usage:  {TASK_USAGE.summary(TASK_MODEL)}")
    print(f"proposer usage:    {PROPOSER_USAGE.summary(PROPOSER_MODEL)}")
    print(f"saved -> results/{PREFIX}optimization.json + "
          f"results/{PREFIX}optimized_prompt.txt")


def cmd_final(repeats: int = 2, skip_baseline: bool = False) -> None:
    optimized = (RESULTS / f"{PREFIX}optimized_prompt.txt").read_text(encoding="utf-8")

    print("=" * 70)
    print(f"STEP 4: FINAL RUNS (test x{repeats} per prompt, "
          f"train/val once optimized)")
    print("=" * 70)

    out: dict[str, Any] = {
        "baseline_instruction": BASELINE_INSTRUCTION,
        "optimized_instruction": optimized,
        "runs": {},
    }

    prompts = [("optimized", optimized)]
    if not skip_baseline:
        prompts.insert(0, ("baseline", BASELINE_INSTRUCTION))

    for label, instruction in prompts:
        for run_i in range(1, repeats + 1):
            res = run_split("test", instruction)
            out["runs"][f"{label}_test_run{run_i}"] = res
            print(f"  {label:<10} test run {run_i}: "
                  f"{res['correct']}/{res['n']} = {res['accuracy'] * 100:5.1f}%")

    for split in ("train", "val"):
        res = run_split(split, optimized)
        out["runs"][f"optimized_{split}"] = res
        print(f"  optimized  {split:<9}: "
              f"{res['correct']}/{res['n']} = {res['accuracy'] * 100:5.1f}%")

    out["usage"] = {
        "task_model": TASK_USAGE.__dict__ | {"cost_usd": TASK_USAGE.cost(TASK_MODEL)},
    }
    (RESULTS / f"{PREFIX}final_runs.json").write_text(
        json.dumps(out, indent=2), encoding="utf-8"
    )
    print(f"\ntask model usage: {TASK_USAGE.summary(TASK_MODEL)}")
    print(f"saved -> results/{PREFIX}final_runs.json")


def main() -> int:
    parser = argparse.ArgumentParser(description="GEPA rental-advert experiment")
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("baseline", help="step 1: baseline on all three splits")
    opt = sub.add_parser("optimize", help="step 2+3: GEPA on train+val")
    opt.add_argument("--max-calls", type=int, default=80)
    opt.add_argument("--minibatch", type=int, default=10)
    opt.add_argument("--seed", type=int, default=0,
                     help="GEPA seed; vary it to measure optimizer-run variance")
    fin = sub.add_parser("final", help="step 4: final runs")
    fin.add_argument("--repeats", type=int, default=2,
                     help="test-set runs per prompt, to show run-to-run variation")
    fin.add_argument("--skip-baseline", action="store_true",
                     help="only run the optimized prompt (baseline already measured)")

    args = parser.parse_args()
    if args.command == "baseline":
        cmd_baseline()
    elif args.command == "optimize":
        cmd_optimize(args.max_calls, args.minibatch, args.seed)
    elif args.command == "final":
        cmd_final(args.repeats, args.skip_baseline)
    else:
        parser.print_help()
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

