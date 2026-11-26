"""GEPA adapter bridging pydantic-evals and GEPA.

Adapted from pydantic/pydantic-stack-demo/pai-gepa-prompt-optimization/adapter.py.

TWO DELIBERATE CHANGES FROM THE PUBLISHED EXAMPLE
-------------------------------------------------
1. DIAGNOSTIC FEEDBACK (the change the brief asks for, and the point of the
   experiment). The published adapter puts `json.dumps(ex.get('scores', {}))`
   into the reflection prompt, i.e. the proposer only ever learns a bare score.
   Here, `make_reflective_dataset` instead writes a deterministic sentence built
   from the case's stored explanation:

       "Predicted {predicted}, expected {expected}. Reason: {explanation}"

   No LLM writes this string. See `_feedback()` below. Correct cases get a short
   confirmation instead, and only incorrect cases carry a reason.

2. PROPOSER MODEL. The example defaults to `openai:gpt-4o`; this uses
   `anthropic:claude-opus-5-5`, because this project has an Anthropic key only.

The task model never receives the expected label or the explanation: both are
read from the report case here, after the model has already answered.
"""

from __future__ import annotations

import asyncio
import json
import os
from dataclasses import dataclass, field
from typing import Any

from pydantic_evals import Case, Dataset
from pydantic_ai import Agent
from pydantic_ai.settings import ModelSettings

from task import PROPOSER_MODEL, PROPOSER_USAGE, REQUIREMENTS

# EVAL_FEEDBACK controls what the rewriter is told about each mistake.
#   "reason" (default) - the brief's change: "Predicted X, expected Y. Reason: ..."
#   "score"            - the published example's behaviour: the scores dict only,
#                        i.e. "you got this wrong" with no why. This is the
#                        control arm for whether the *reason* is the active
#                        ingredient, rather than the optimization loop itself.
FEEDBACK_MODE = os.environ.get("EVAL_FEEDBACK", "reason")

PROPOSER_SYSTEM = """You are an expert prompt engineer.

You are given the current instruction for a classifier, and a set of examples
showing how it performed, each with deterministic feedback naming the decisive
evidence it got wrong.

Write an improved instruction. Requirements:
- Return ONLY the new instruction text, with no preamble, commentary or quotes.
- The instruction must be a general rule set, not a list of answers to the
  specific adverts shown.
- Do not restate the requirements or the label definitions: the classifier
  already receives those in full, separately.
- Keep it concise and actionable."""


@dataclass
class EvalsGEPAAdapter:
    """Implements the GEPAAdapter protocol (gepa.core.adapter)."""

    dataset: Dataset
    task: Any
    agent: Agent
    score_key: str = "accuracy"
    max_concurrency: int = 5
    proposer_model: str = PROPOSER_MODEL
    candidates: list[dict[str, Any]] = field(default_factory=list)
    _proposer_agent: Agent | None = None

    def __post_init__(self) -> None:
        self._proposer_agent = Agent(
            self.proposer_model,
            output_type=str,
            system_prompt=PROPOSER_SYSTEM,
        )
        # GEPA picks this up via duck typing to replace its default proposer.
        self.propose_new_texts = self._propose_new_texts_impl

    # --- 1. evaluate ---------------------------------------------------------

    def evaluate(self, batch: list, candidate: dict[str, str], capture_traces: bool = False):
        from gepa.core.adapter import EvaluationBatch

        instructions = json.loads(candidate["instructions"])

        # GEPA's minibatch sampler can draw the same case more than once, and
        # pydantic-evals rejects duplicate case names ("Duplicate case name:
        # 'train-25'"). Give each batch slot a unique name and map results back
        # by position, so a case sampled twice is still evaluated twice and
        # weighted twice in the score sum, as GEPA intends.
        slot_names = [f"{case.name}#{i}" for i, case in enumerate(batch)]
        batch_dataset = Dataset(
            name="gepa_batch",
            cases=[
                Case(
                    name=slot,
                    inputs=case.inputs,
                    expected_output=case.expected_output,
                    metadata=case.metadata,
                )
                for slot, case in zip(slot_names, batch)
            ],
            evaluators=self.dataset.evaluators,
        )

        async def run() -> Any:
            with self.agent.override(instructions=instructions):
                return await batch_dataset.evaluate(
                    self.task, max_concurrency=self.max_concurrency
                )

        report = asyncio.run(run())

        by_name = {rc.name: rc for rc in report.cases}
        failures = {f.name: f for f in getattr(report, "failures", [])}

        outputs: list[Any] = []
        scores: list[float] = []
        trajectories: list[Any] = []

        for slot, case in zip(slot_names, batch):
            rc = by_name.get(slot)
            if rc is not None:
                score = float(rc.scores[self.score_key].value)
                outputs.append(rc.output)
                scores.append(score)
                trajectories.append({"report_case": rc, "failed": False})
            else:
                # Never raise for a single example: score 0 and record why.
                outputs.append(None)
                scores.append(0.0)
                trajectories.append(
                    {"report_case": failures.get(slot), "failed": True,
                     "case": case}
                )

        return EvaluationBatch(
            outputs=outputs,
            scores=scores,
            trajectories=trajectories if capture_traces else None,
        )

    # --- 2. reflective dataset (the deliberate change) -----------------------

    @staticmethod
    def _feedback(
        predicted: Any, expected: Any, explanation: str | None, score: float
    ) -> str:
        """Deterministic feedback. No LLM involvement anywhere in this function."""
        if FEEDBACK_MODE == "score":
            # Byte-for-byte the shape the published example puts in the
            # reflection prompt: json.dumps of the scores dict, nothing else.
            return json.dumps({"accuracy": score})
        if predicted == expected:
            return f"Correct: {expected}."
        return (
            f"Predicted {predicted}, expected {expected}. "
            f"Reason: {explanation or 'no explanation recorded'}"
        )

    def make_reflective_dataset(
        self, candidate: dict[str, str], eval_batch: Any, components_to_update: list[str]
    ) -> dict[str, list[dict[str, Any]]]:
        examples: list[dict[str, Any]] = []

        for traj, score in zip(eval_batch.trajectories or [], eval_batch.scores):
            rc = traj.get("report_case")
            if traj.get("failed") or rc is None:
                case = traj.get("case")
                examples.append(
                    {
                        "Inputs": {"advert": getattr(case.inputs, "advert", "")
                                   if case is not None else ""},
                        "Generated Outputs": "<the run failed>",
                        "Feedback": "The classifier produced no usable label for this advert.",
                        "score": 0.0,
                    }
                )
                continue

            explanation = getattr(rc.metadata, "explanation", None)
            examples.append(
                {
                    "Inputs": {"advert": rc.inputs.advert},
                    "Generated Outputs": str(rc.output),
                    "Feedback": self._feedback(
                        rc.output, rc.expected_output, explanation, float(score)
                    ),
                    "score": float(score),
                }
            )

        # Put the mistakes first so they survive the proposer's example cap.
        examples.sort(key=lambda e: e["score"])
        return {name: examples for name in components_to_update}

    # --- 3. propose new texts ------------------------------------------------

    def _propose_new_texts_impl(
        self,
        candidate: dict[str, str],
        reflective_dataset: Any,
        components_to_update: list[str],
    ) -> dict[str, str]:
        proposals: dict[str, str] = {}

        for name in components_to_update:
            current = json.loads(candidate[name])
            examples = list(reflective_dataset[name])[:10]

            lines = [f"CURRENT INSTRUCTION:\n{current}\n", "EXAMPLES:"]
            for i, ex in enumerate(examples, 1):
                lines.append(f"\n--- example {i} ---")
                lines.append(f"  Advert: {ex['Inputs']['advert']}")
                lines.append(f"  Classifier said: {ex['Generated Outputs']}")
                lines.append(f"  Feedback: {ex['Feedback']}")
            lines.append("\nWrite the improved instruction now.")

            result = self._proposer_agent.run_sync("\n".join(lines))
            PROPOSER_USAGE.add(result.usage)

            new_text = result.output.strip()
            proposals[name] = json.dumps(new_text)
            self.candidates.append(
                {
                    "component": name,
                    "examples_shown": len(examples),
                    "incorrect_shown": sum(
                        1 for e in examples if e["score"] < 1.0
                    ),
                    "feedback_shown": [e["Feedback"] for e in examples],
                    "instruction": new_text,
                }
            )

        return proposals


def create_adapter(
    dataset: Dataset,
    task: Any,
    agent: Agent,
    score_key: str = "accuracy",
    proposer_model: str = PROPOSER_MODEL,
    max_concurrency: int = 5,
) -> EvalsGEPAAdapter:
    return EvalsGEPAAdapter(
        dataset=dataset,
        task=task,
        agent=agent,
        score_key=score_key,
        proposer_model=proposer_model,
        max_concurrency=max_concurrency,
    )
