"""Smoke test 2: the GEPA wiring, on a deliberately tiny budget.

Confirms, for 3 training cases only:
  - adapter.evaluate() runs the agent with an overridden instruction and scores it
  - make_reflective_dataset() builds the deterministic feedback strings
  - propose_new_texts() gets one real proposal out of the proposer model

This stands in for the brief's "run the example as published once on a tiny
budget": the published example exits on a missing OPENAI_API_KEY and defaults its
proposer to openai:gpt-4o, so it cannot run as published with an Anthropic-only
key. This exercises the same code path with the Anthropic models instead.

Run: .venv\\Scripts\\python.exe smoke_test_gepa.py
"""

import json

from adapter import create_adapter
from evals import build_cases
from task import (
    BASELINE_INSTRUCTION,
    PROPOSER_MODEL,
    PROPOSER_USAGE,
    TASK_MODEL,
    TASK_USAGE,
    advert_agent,
    classify_advert,
)
from evals import optimization_dataset

# One of each label, picked so the baseline has something to be wrong about.
WANTED = {"train-03", "train-17", "train-27"}


def main() -> None:
    batch = [c for c in build_cases("train") if c.name in WANTED]
    print(f"batch: {[c.name for c in batch]}\n")

    adapter = create_adapter(
        dataset=optimization_dataset,
        task=classify_advert,
        agent=advert_agent,
        proposer_model=PROPOSER_MODEL,
        max_concurrency=3,
    )

    candidate = {"instructions": json.dumps(BASELINE_INSTRUCTION)}

    print("--- 1. evaluate ---")
    eval_batch = adapter.evaluate(batch, candidate, capture_traces=True)
    for case, out, score in zip(batch, eval_batch.outputs, eval_batch.scores):
        print(f"  {case.name:<10} predicted={str(out):<11} "
              f"expected={case.expected_output:<11} score={score}")
    print(f"  mean score: {sum(eval_batch.scores) / len(eval_batch.scores):.3f}")

    print("\n--- 2. make_reflective_dataset (deterministic feedback) ---")
    reflective = adapter.make_reflective_dataset(
        candidate, eval_batch, ["instructions"]
    )
    for ex in reflective["instructions"]:
        print(f"  score={ex['score']}  {ex['Feedback']}")

    print("\n--- 3. propose_new_texts (one proposer call) ---")
    proposals = adapter.propose_new_texts(candidate, reflective, ["instructions"])
    proposed = json.loads(proposals["instructions"])
    print(f"  proposed instruction ({len(proposed)} chars):\n")
    for line in proposed.splitlines():
        print(f"    {line}")

    print("\n--- cost ---")
    print(f"  task model  ({TASK_MODEL}): {TASK_USAGE.summary(TASK_MODEL)}")
    print(f"  proposer    ({PROPOSER_MODEL}): {PROPOSER_USAGE.summary(PROPOSER_MODEL)}")
    total = TASK_USAGE.cost(TASK_MODEL) + PROPOSER_USAGE.cost(PROPOSER_MODEL)
    print(f"  total: ${total:.4f}")

    print("\nSMOKE TEST 2 PASSED: evaluate, reflective dataset and proposer all work.")


if __name__ == "__main__":
    main()
