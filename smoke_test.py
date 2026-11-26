"""Smoke test: confirm auth, the model string, structured output and usage reporting
all work before spending anything on the real runs.

Two cases only (one MATCH, one NEEDS_INFO), one call each.
Run: .venv\\Scripts\\python.exe smoke_test.py
"""

import json
import os
import pathlib
from typing import Literal

from dotenv import load_dotenv
from pydantic_ai import Agent

load_dotenv()
assert os.environ.get("ANTHROPIC_API_KEY"), "ANTHROPIC_API_KEY not set"

# Imported rather than copied, so this check always exercises the real prompt.
from task import BASELINE_INSTRUCTION, REQUIREMENTS, TASK_MODEL

Label = Literal["MATCH", "NO_MATCH", "NEEDS_INFO"]

# Anthropic list price per 1M tokens for claude-haiku-5-5.
PRICE_IN, PRICE_OUT = 0.10, 0.50


def main():
    cases = json.loads(
        pathlib.Path("data/cases.json").read_text(encoding="utf-8")
    )["cases"]
    picked = [c for c in cases if c["id"] in ("train-01", "train-21")]

    agent = Agent(
        TASK_MODEL,
        output_type=Label,
        system_prompt=REQUIREMENTS,
        instructions=BASELINE_INSTRUCTION,
    )

    total_in = total_out = 0
    ok = 0
    for c in picked:
        result = agent.run_sync(c["advert"])
        usage = result.usage
        total_in += usage.input_tokens or 0
        total_out += usage.output_tokens or 0
        hit = result.output == c["expected_label"]
        ok += hit
        print(f"{c['id']}: predicted={result.output:<10} expected={c['expected_label']:<10} "
              f"{'OK' if hit else 'MISS'}  "
              f"tokens in={usage.input_tokens} out={usage.output_tokens}")

    cost = total_in / 1e6 * PRICE_IN + total_out / 1e6 * PRICE_OUT
    print(f"\ncalls: {len(picked)}  correct: {ok}/{len(picked)}")
    print(f"tokens: in={total_in} out={total_out}")
    print(f"estimated cost: ${cost:.6f}")
    print("\nSMOKE TEST PASSED: auth, model string, structured output and usage all work.")


if __name__ == "__main__":
    main()
