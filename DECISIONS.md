# Important notes and decisions

Running log of choices that aren't obvious from the code, and would be easy to
get wrong or undo by accident. Newest last. All entries 2026-11-22 unless noted.

---

## 1. Custom evaluator instead of the built-in `EqualsExpected`

**Decision.** `evals.py` defines its own `ExactLabelMatch` rather than using
Pydantic Evals' built-in `EqualsExpected`, even though both compute the same
comparison.

**Why.** It's about the return type, not the logic. In Pydantic Evals a
**bool** return becomes an *assertion* and lands in `report_case.assertions`;
a **float** return becomes a *score* and lands in `report_case.scores`.

The built-in returns a bool:

```python
# pydantic_evals/evaluators/common.py
class EqualsExpected(Evaluator[object, object, object]):
    def evaluate(self, ctx) -> bool | dict[str, bool]:
        if ctx.expected_output is None:
            return {}
        return ctx.output == ctx.expected_output
```

Ours returns a float under a named key:

```python
class ExactLabelMatch(Evaluator[TaskInput, Label, CaseMetadata]):
    def evaluate(self, ctx):
        if ctx.expected_output is None:
            return {"accuracy": 1.0}
        return {"accuracy": 1.0 if ctx.output == ctx.expected_output else 0.0}
```

The GEPA adapter reads a numeric score by key:

```python
score = float(rc.scores[self.score_key].value)   # score_key = "accuracy"
```

GEPA needs a number it can **sum** over a minibatch (to decide whether a
candidate beat its parent) and **average** over the validation set (for Pareto
tracking). With `EqualsExpected` the result would be a boolean sitting in
`assertions`, where the adapter does not look, and `rc.scores["accuracy"]`
would raise `KeyError`.

**Alternative considered.** Use `EqualsExpected` for the reporting runs and the
custom one only inside the optimisation loop. Rejected: having one evaluator
throughout means the baseline numbers, GEPA's internal acceptance decisions and
the final reported figures all come from a single line of code, so they cannot
silently disagree.

**If you change it.** Anything that replaces this evaluator must still emit a
float under the key `"accuracy"`, or `adapter.evaluate` breaks. The key is
configurable via `create_adapter(score_key=...)` if you rename it.

---

## 2. Exact match, no LLM judge

**Decision.** Scoring is string equality. `LLMJudge` and `GEval` are available
and were not used.

**Why.** The worker's reply is constrained by an output schema to one of three
fixed strings, so there is nothing to interpret. More importantly, the
experiment measures run-to-run variation in the *model*; a model in the scoring
path would add its own variation and the two could not be separated. The brief
also ruled out LLM judges.

**Consequence.** No partial credit. Answering `NO_MATCH` when the truth is
`NEEDS_INFO` scores 0, identically to any other wrong answer.

---

## 3. `thinking="low"` stands in for low temperature

**Decision.** `ModelSettings(thinking="low")` on the worker; no `temperature`
anywhere.

**Why.** `temperature` is rejected with a 400 on `claude-haiku-5-5`
(non-default values) and removed entirely on `claude-opus-5-5`. The brief asked
for "low temperature where supported" — it is not supported.

**Consequence.** Output is not deterministic, which is why every prompt is run
on the test set five times and results are reported as ranges, not single
numbers. Thinking is also on by default on Haiku 5.5, so output token counts
vary widely per advert (13 to 131 observed).

---

## 4. Small worker, large rewriter

**Decision.** Worker `claude-haiku-5-5`; rewriter `claude-opus-5-5`.

**Why.** A capable task model scores near-perfect from the start and leaves the
optimiser nothing to learn from. Reflection is the hard part of the loop, so
capability is worth paying for there; it is only a handful of calls per run.

**Note.** The published example defaults its proposer to `openai:gpt-4o`. This
project has an Anthropic key only, so that was changed. Recorded as a deviation
in `REPORT.md` section D.

---

## 5. The judgement rules are withheld from the worker

**Decision.** `REQUIREMENTS` in `task.py` holds the four bare requirements and
nothing else — no label definitions, no edge-case rules (weekly conversion,
bills excluded, exactly 1700 passes, studio fails, part-furnished is
unresolved).

**Why.** Those rules are precisely what evaluation feedback might teach. A task
model handed the full rubric scores ~93% on the training set immediately, which
leaves two or three errors out of 30 for GEPA to reflect on — not enough signal
for the optimiser to act on at all.

**Consequence, and the main caveat on the whole result.** The experiment shows
feedback can *recover rules the model was never given*. It does **not** show
feedback improves an already fully-specified prompt. Do not present it as the
latter.

---

## 6. GEPA config: minibatch 12, budget 300

**Decision.** `reflection_minibatch_size=12` (GEPA default is 3) and
`max_metric_calls=300`.

**Why.** At minibatch 3 against a baseline with 2-3 errors in 30 training
cases, the chance a sampled minibatch contains an error is only 19-28%. GEPA's
`skip_perfect_score=True` then skips reflection, so run after run proposes
**nothing at all** — observed across seven consecutive iterations at the
default. At 12 the chance is ~80%.

```
P(at least one error) = 1 - C(27,k)/C(30,k)    # 3 errors in 30
  k=3 -> 28%    k=10 -> 56%    k=12 -> 80%
```

**Do not** set `skip_perfect_score=False` to work around this. The smoke test
showed that with only `"Correct: X."` feedback the proposer invents
requirements that do not exist and writes rules contradicting the labelling
rules.

**Also note.** Most of the budget is wasted. Once a candidate reaches 30/30 on
train, no further minibatch contains an error and the run skips the rest.
Roughly 24 of ~308 calls in a run did any optimisation work.

---

## 7. Deterministic feedback, plus a score-only control

**Decision.** Two feedback modes, switched by `EVAL_FEEDBACK`:

- `reason` — `"Predicted {predicted}, expected {expected}. Reason: {explanation}"`,
  assembled by code from the stored explanation. No model writes it.
- `score` — `json.dumps({"accuracy": 0.0})`, which is what the published
  example sends.

**Why.** `reason` is the brief's one deliberate change to the example. `score`
was added later as the control for whether the reason is the active ingredient,
rather than the optimisation loop itself.

**Result.** No detectable difference. reason averaged 37.87/40 across three
seeds, score averaged 38.67/40, and the spread *between seeds within* each mode
(2.4 and 3.2 cases) was larger than the 0.8-case gap between modes.

---

## 8. The test set lives in its own file and stays unobserved

**Decision.** `data/test_cases.json` holds the 40 test cases, written before any
result on them was seen, and kept in a separate file from the training and
validation cases in `data/cases.json`.

**Why.** Two separate files means there is no code path by which the test split
can be pulled into the optimisation set by accident — `evals.py` builds the
optimisation dataset from training plus validation only. Keeping the test cases
unobserved while the design is still being changed is what makes the final
number mean anything.

**Standing rule.** The three remaining test failures (test-30
part-furnished, test-35 marketing-implied furnishing, test-38 contradictory
rent) must **not** be targeted by adding training cases of those kinds. Train
is at 100%, so there is no signal left for them, and those failures have now
been observed on the test set. Fixing them deliberately requires another fresh
test split first.

---

## 9. Three seeds per condition, means reported with spread

**Decision.** Every condition run at seeds 0, 1, 2; results reported as a mean
across seeds with the range stated.

**Why.** Seed variance turned out to be the largest effect in the experiment.
Within the reason arm alone, per-seed means ranged 37.0 to 39.4 out of 40.
Picking different single seeds could have "proved" either feedback mode better
by 2.6-3.0 cases.

**Standing rule.** No conclusion from a single optimisation run. If one number
must carry a result, it is a mean across seeds with the spread shown.

---

## 10. Unique batch slot names in the adapter

**Decision.** `adapter.evaluate` renames each batch slot
`f"{case.name}#{i}"` and maps results back by position.

**Why.** GEPA's minibatch sampler draws **with replacement**; Pydantic Evals
rejects duplicate case names. Without this, a run dies mid-flight with
`Duplicate case name: 'train-25'` and loses every candidate found so far
(`raise_on_exception=True` is GEPA's default).

**Why renaming rather than de-duplicating.** A case sampled twice should be
evaluated twice and weighted twice in the minibatch sum, which is what GEPA
intends. De-duplicating would silently change the scoring.

---

## 11. The rewriter is never told the four requirements (unintentional)

**Decision as it stands.** `adapter.py` imports `REQUIREMENTS` from `task.py`
and never uses it — a dead import. The proposer's system message additionally
tells it not to restate requirements it has not been shown.

**Why it was left alone.** Discovered after all six runs were complete. It is
identical across every run, so it does not confound the comparison between
arms. Changing it mid-experiment would have.

**What it means.** The rewriter knew only: there is a classifier, it has unseen
requirements, here are adverts, here are the labels it produced, here is which
were wrong. The generated prompts confirm this — neither ever names the GBP
1,700 threshold, saying "the budget" and "the limit" instead, and one derived
`£395 pw ≈ £1,712 pcm` from the training data unaided.

**Next step if resumed.** Pass `REQUIREMENTS` into the proposer prompt and
re-run. One-line change, and the obvious next question.

---

## 12. No Logfire

**Decision.** The `logfire.configure` / `instrument_pydantic_ai` calls in the
published example were removed.

**Why.** The brief ruled out Logfire. Pydantic AI prints a startup banner
advertising it; `PYDANTIC_AI_NO_BANNER=1` suppresses that.

---

## Undeclared dependency

`tqdm` is required by `display_progress_bar=True` but is not a dependency of
`gepa 0.1.4`. Installed separately. A fresh environment needs it or the first
`optimize` call fails with `ImportError: tqdm must be installed`.
