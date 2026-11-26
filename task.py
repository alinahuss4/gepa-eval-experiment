"""The task under optimization: classify a rental advert against fixed requirements.

Adapted from pydantic/pydantic-stack-demo/pai-gepa-prompt-optimization/task.py
(contact extraction -> advert classification).

Fixed across every run: the model, the output schema, the requirements and the
label definitions. The only thing GEPA may change is the agent's `instructions`.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal

from dotenv import load_dotenv
from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings

load_dotenv()
if not os.environ.get("ANTHROPIC_API_KEY"):
    raise SystemExit("Missing ANTHROPIC_API_KEY (expected in .env)")

TASK_MODEL = "anthropic:claude-haiku-5-5"
PROPOSER_MODEL = "anthropic:claude-opus-5-5"

# Anthropic list prices, USD per 1M tokens.
PRICES = {
    "anthropic:claude-haiku-5-5": (0.10, 0.50),
    "anthropic:claude-opus-5-5": (4.00, 20.00),
}

Label = Literal["MATCH", "NO_MATCH", "NEEDS_INFO"]


@dataclass
class UsageTotals:
    """Running token/call totals, so the brief's cost figures are measured not guessed."""

    calls: int = 0
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, usage) -> None:
        self.calls += 1
        self.input_tokens += usage.input_tokens or 0
        self.output_tokens += usage.output_tokens or 0

    def cost(self, model: str) -> float:
        price_in, price_out = PRICES[model]
        return (
            self.input_tokens / 1e6 * price_in
            + self.output_tokens / 1e6 * price_out
        )

    def summary(self, model: str) -> str:
        return (
            f"calls={self.calls} in={self.input_tokens} out={self.output_tokens} "
            f"cost=${self.cost(model):.4f}"
        )


TASK_USAGE = UsageTotals()
PROPOSER_USAGE = UsageTotals()


@dataclass
class TaskInput:
    """What the task model sees. Nothing else about the case reaches it."""

    advert: str


@dataclass
class CaseMetadata:
    """Label-side information. Used only to score and to build GEPA feedback -
    never shown to the task model."""

    explanation: str
    scenarios: list[str]
    split: str


# --- fixed context: always supplied to the task model in full -----------------

# The four bare requirements, and nothing else. Every judgement rule is
# deliberately withheld: what the three labels mean, how to convert a weekly
# rent, that bills don't count towards rent, that exactly 1700 passes, that a
# studio or a room in a share fails, what to do with a self-contradicting
# advert. Those are precisely the things evaluation feedback might teach, so
# supplying them here would leave the optimizer nothing to learn. A task model
# handed the full rubric scores ~93% on the training set straight away, with
# only two or three errors for GEPA to reflect on.
REQUIREMENTS = """You are assessing rental adverts against a fixed set of requirements.

REQUIREMENTS
1. Rent is at most GBP 1,700 per calendar month.
2. A self-contained flat with at least one separate bedroom.
3. Furnished.
4. A cat is permitted."""

# --- the component GEPA optimizes --------------------------------------------

BASELINE_INSTRUCTION = (
    "Assess this rental advert against the supplied requirements. "
    "Return MATCH, NO_MATCH or NEEDS_INFO."
)

# `thinking='low'` is the nearest available determinism lever: `temperature` is
# rejected with a 400 on claude-haiku-5-5 (non-default values) and removed
# entirely on claude-opus-5-5, so the brief's "low temperature" is not available.
advert_agent = Agent(
    TASK_MODEL,
    output_type=Label,
    system_prompt=REQUIREMENTS,
    instructions=BASELINE_INSTRUCTION,
    model_settings=ModelSettings(thinking="low"),
)


async def classify_advert(inputs: TaskInput) -> Label:
    """The task function handed to pydantic-evals."""
    result = await advert_agent.run(inputs.advert)
    TASK_USAGE.add(result.usage)
    return result.output
