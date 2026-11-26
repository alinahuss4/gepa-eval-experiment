"""Datasets and the evaluator.

Adapted from pydantic/pydantic-stack-demo/pai-gepa-prompt-optimization/evals.py.
Cases are loaded from the frozen data/cases.json rather than written inline, and
the field-accuracy evaluator is replaced by exact label match.
"""

from __future__ import annotations

import json
import pathlib
from dataclasses import dataclass
from typing import Any

from pydantic_evals import Case, Dataset
from pydantic_evals.evaluators import Evaluator, EvaluatorContext

from task import CaseMetadata, Label, TaskInput

# Training and validation cases live in one file; the held-out test cases live
# in a separate file, so there is no path by which the test split can be pulled
# into the optimization set by accident.
CASES_PATH = pathlib.Path("data/cases.json")
TEST_CASES_PATH = pathlib.Path("data/test_cases.json")


@dataclass
class ExactLabelMatch(Evaluator[TaskInput, Label, CaseMetadata]):
    """Exact match against the expected label, as the brief specifies."""

    def evaluate(
        self, ctx: EvaluatorContext[TaskInput, Label, CaseMetadata]
    ) -> dict[str, Any]:
        if ctx.expected_output is None:
            return {"accuracy": 1.0}
        return {"accuracy": 1.0 if ctx.output == ctx.expected_output else 0.0}


def _load(split: str) -> list[dict[str, Any]]:
    path = TEST_CASES_PATH if split == "test" else CASES_PATH
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def build_cases(split: str) -> list[Case[TaskInput, Label, CaseMetadata]]:
    return [
        Case(
            name=c["id"],
            inputs=TaskInput(advert=c["advert"]),
            expected_output=c["expected_label"],
            metadata=CaseMetadata(
                explanation=c["explanation"],
                scenarios=c.get("scenarios", []),
                split=c["split"],
            ),
        )
        for c in _load(split)
        if c["split"] == split
    ]


def build_dataset(split: str) -> Dataset[TaskInput, Label, CaseMetadata]:
    return Dataset(
        name=f"adverts_{split}",
        cases=build_cases(split),
        evaluators=[ExactLabelMatch()],
    )


train_dataset = build_dataset("train")
val_dataset = build_dataset("val")
test_dataset = build_dataset("test")

# GEPA sees train and val only. The test split is never constructed into the
# optimization loop; it is loaded separately for the final runs.
optimization_dataset: Dataset[TaskInput, Label, CaseMetadata] = Dataset(
    name="adverts_train_val",
    cases=build_cases("train") + build_cases("val"),
    evaluators=[ExactLabelMatch()],
)

DATASETS = {
    "train": train_dataset,
    "val": val_dataset,
    "test": test_dataset,
}
