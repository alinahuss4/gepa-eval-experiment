# Technical walkthrough: what actually went where

Internal notes. Not the write-up - this is the behind-the-scenes companion to
`REPORT.md`, covering exactly what was constructed and sent at each layer, with
real payloads taken from the saved run records rather than reconstructed.

Stack as installed: `pydantic-ai-slim 2.71.0`, `pydantic-evals 2.71.0`,
`gepa 0.1.4`, `anthropic 2.12.0`, Python 3.12.6.

---

## 0. The three layers

```
GEPA                      decides WHAT TEXT to try next
  └─ adapter.py           translates between GEPA and Pydantic Evals
       └─ Pydantic Evals   runs the text over N cases and scores each one
            └─ Pydantic AI  makes the actual Anthropic API call per case
```

GEPA has no knowledge of Pydantic AI or Pydantic Evals. Pydantic Evals has no
knowledge of GEPA. `adapter.py` is the only thing that knows about both.

Configuration is by environment variable, read at import time, so the same code
produced every arm:

| variable | values | effect |
|---|---|---|
| `EVAL_FEEDBACK` | `reason` / `score` | what the proposer model is told about a mistake (`adapter.py`) |
| `EVAL_TAG` | string | prefixes output filenames so arms don't overwrite; no tag = the headline run |

---

## 1. Layer 4: the actual API call per advert

The agent is declared once:

```python
advert_agent = Agent(
    "anthropic:claude-haiku-5-5",
    output_type=Literal["MATCH", "NO_MATCH", "NEEDS_INFO"],
    system_prompt=REQUIREMENTS,          # frozen
    instructions=BASELINE_INSTRUCTION,   # the only optimizable text
    model_settings=ModelSettings(thinking="low"),
)
```

`system_prompt` and `instructions` are both rendered into the system role, so
the model receives one system message of the two concatenated, then the advert
as the user message. That system message is:

```
You are assessing rental adverts against a fixed set of requirements.

REQUIREMENTS
1. Rent is at most GBP 1,700 per calendar month.
2. A self-contained flat with at least one separate bedroom.
3. Furnished.
4. A cat is permitted.

Assess this rental advert against the supplied requirements.
Return MATCH, NO_MATCH or NEEDS_INFO.
```

Then, as the user message, the raw advert text and nothing else. No label, no
explanation, no case id, no scenario tags.

Two details that matter:

- **`output_type` is a `Literal`, not a string.** Pydantic AI turns that into a
  structured-output constraint on the API call, so the reply is guaranteed to be
  one of the three strings. There is no parsing step and no "the model replied
  with prose" failure mode. This is why `accuracy` is a clean 1.0/0.0.
- **`thinking="low"`** is the substitute for low temperature. `temperature` is
  rejected with a 400 on both `claude-haiku-5-5` (non-default values) and
  `claude-opus-5-5` (removed). Thinking is on by default on Haiku 5.5, so
  output token counts vary per advert - visible in the usage numbers, where
  some adverts cost 13 output tokens and others 131.

Usage is accumulated on every call for the cost figures:

```python
result = await advert_agent.run(inputs.advert)
TASK_USAGE.add(result.usage)      # .usage is a property, not a method, in 2.71
return result.output
```

---

## 2. Layer 3: what Pydantic Evals is given

### Cases

One `Case` per advert, built from JSON. The metadata is the important part: it
carries the explanation, which never reaches the worker but is read later by the
adapter.

```python
Case(
    name="train-28",
    inputs=TaskInput(advert="A smart one bedroom flat in Balham..."),
    expected_output="NEEDS_INFO",
    metadata=CaseMetadata(
        explanation="The advert says pets are welcome and then that no pets "
                    "may be kept, a direct contradiction about the cat "
                    "requirement with nothing else failing.",
        scenarios=["contradiction", "key facts buried in long text"],
        split="train",
    ),
)
```

### Datasets

Four were built. The split boundary is enforced here, not by convention:

```python
train_dataset       = build_dataset("train")   # 30
val_dataset         = build_dataset("val")     # 10
test_dataset        = build_dataset("test")    # 40, from data/test_cases.json
optimization_dataset = Dataset(                # 40 = train + val ONLY
    cases=build_cases("train") + build_cases("val"),
    evaluators=[ExactLabelMatch()],
)
```

`optimization_dataset` is the only dataset the adapter ever receives. The test
split is not reachable from inside the optimisation loop.

### The evaluator

```python
class ExactLabelMatch(Evaluator[TaskInput, Label, CaseMetadata]):
    def evaluate(self, ctx):
        if ctx.expected_output is None:
            return {"accuracy": 1.0}
        return {"accuracy": 1.0 if ctx.output == ctx.expected_output else 0.0}
```

### The call and what comes back

```python
report = await dataset.evaluate(classify_advert, max_concurrency=5)
```

`report.cases` is a list of `ReportCase`, each carrying `name`, `inputs`,
`metadata`, `expected_output`, `output`, `scores` (dict of name ->
`EvaluationResult`), `assertions`, `task_duration`, `total_duration`.
`report.failures` holds `ReportCaseFailure` for cases that raised.

The adapter reads `rc.scores["accuracy"].value` for the score and
`rc.metadata.explanation` for the feedback. Everything downstream of the model
call comes out of this object.

---

## 3. Layer 2: what GEPA is given

### The optimize() call

```python
result = optimize(
    seed_candidate={"instructions": json.dumps(BASELINE_INSTRUCTION)},
    trainset=train_cases,           # 30 Case objects
    valset=val_cases,               # 10 Case objects
    adapter=adapter,
    max_metric_calls=300,
    reflection_minibatch_size=12,   # GEPA default is 3
    display_progress_bar=True,
    seed=seed,                      # 0, 1 or 2
)
```

Notes on each:

- **`seed_candidate` values are JSON-encoded strings.** GEPA's candidate type is
  `dict[str, str]`, so the instruction is `json.dumps`'d going in and
  `json.loads`'d coming out. Carried over from Pydantic's example; it matters
  only in that forgetting it gives you a prompt wrapped in quote marks.
- **`trainset` / `valset` are Pydantic Evals `Case` objects.** GEPA treats them
  as opaque `DataInst` and never inspects them - it only ever hands batches of
  them back to `adapter.evaluate`.
- **`max_metric_calls=300` counts individual advert evaluations**, not
  iterations. Each iteration spends `minibatch` calls (12) on the parent, plus
  12 more if a candidate is proposed and tested, plus 10 for a full validation
  pass if it is accepted.
- **`reflection_minibatch_size=12`** is the single most consequential change
  from defaults. See §6.
- **We did not pass `reflection_lm`.** GEPA has a default proposer; ours
  overrides it by assigning `self.propose_new_texts` in `__post_init__`, which
  GEPA detects by duck typing.
- **`use_merge` left off** (default). No candidate crossover happened; every
  candidate is a mutation of a single parent.

### The adapter contract

Three methods, from `gepa.core.adapter`:

```python
def evaluate(self, batch, candidate, capture_traces=False) -> EvaluationBatch
def make_reflective_dataset(self, candidate, eval_batch, components_to_update) -> dict
propose_new_texts: ProposalFn | None    # optional
```

`EvaluationBatch` must satisfy `len(outputs) == len(scores) == len(batch)`, and
`trajectories` must align one-to-one when `capture_traces=True`. The protocol
docstring is explicit that you must never raise for a single failed example -
return a 0.0 score and record the error instead, which is what the `failed`
branch in our `evaluate` does.

---

## 4. The reflective dataset: the exact record

GEPA's recommended schema is `{Inputs, Generated Outputs, Feedback}`. Ours adds
`score` so mistakes can be sorted to the front before the proposer's 10-example
cap truncates the list.

```python
{
  "Inputs": {"advert": "A smart one bedroom flat in Balham... Pets are welcome
                        at this property subject to the usual references.
                        Please note the terms set out in the tenancy agreement,
                        under which the landlord confirms that no pets may be
                        kept at the property..."},
  "Generated Outputs": "NO_MATCH",
  "Feedback": "Predicted NO_MATCH, expected NEEDS_INFO. Reason: The advert says
               pets are welcome and then that no pets may be kept, a direct
               contradiction about the cat requirement with nothing else failing.",
  "score": 0.0
}
```

The `Feedback` field is the only thing that differs between arms:

```python
if FEEDBACK_MODE == "score":
    return json.dumps({"accuracy": score})        # the published example
if predicted == expected:
    return f"Correct: {expected}."
return f"Predicted {predicted}, expected {expected}. Reason: {explanation}"
```

### Real payloads

From `optimization.json`, the reason arm's only proposal. Ten examples
reached the proposer; **one** was a mistake:

```
Predicted NO_MATCH, expected NEEDS_INFO. Reason: The advert says pets are
  welcome and then that no pets may be kept, a direct contradiction about the
  cat requirement with nothing else failing.
Correct: MATCH.
Correct: NO_MATCH.
Correct: NO_MATCH.
Correct: NO_MATCH.
Correct: MATCH.
Correct: MATCH.
Correct: MATCH.
Correct: NEEDS_INFO.
Correct: NO_MATCH.
```

From `score_s0_optimization.json`, the score arm's only proposal. Ten
examples, **two** mistakes, and this is the entire feedback channel:

```
{"accuracy": 0.0}
{"accuracy": 0.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
{"accuracy": 1.0}
```

That second payload is the one to dwell on. From two adverts marked wrong, eight
marked right, and nothing else, the rewriter produced the prompt that scored
40/40 on every test run - including the contradiction rule and a worked weekly
rent conversion. It was never told what the right answers were.

---

## 5. The proposer prompt, exactly as sent

System message (`PROPOSER_SYSTEM` in `adapter.py`):

```
You are an expert prompt engineer.

You are given the current instruction for a classifier, and a set of examples
showing how it performed, each with deterministic feedback naming the decisive
evidence it got wrong.

Write an improved instruction. Requirements:
- Return ONLY the new instruction text, with no preamble, commentary or quotes.
- The instruction must be a general rule set, not a list of answers to the
  specific adverts shown.
- Do not restate the requirements or the label definitions: the classifier
  already receives those in full, separately.
- Keep it concise and actionable.
```

User message, assembled in `_propose_new_texts_impl`:

```
CURRENT INSTRUCTION:
Assess this rental advert against the supplied requirements. Return MATCH, NO_MATCH or NEEDS_INFO.

EXAMPLES:

--- example 1 ---
  Advert: <full advert text>
  Classifier said: NO_MATCH
  Feedback: Predicted NO_MATCH, expected NEEDS_INFO. Reason: ...

--- example 2 ---
  ...up to 10 examples, mistakes first...

Write the improved instruction now.
```

### The thing I only noticed writing this up

**The proposer is never told what the four requirements are.** `adapter.py`
imports `REQUIREMENTS` from `task.py` but never puts it in the prompt - it's a
dead import. The system message actively tells it not to restate requirements it
has not been shown.

So the rewriter knew only: there is a classifier, it has unseen requirements,
here are adverts, here are labels it produced, here is which were wrong.

The generated prompts corroborate this exactly. Neither optimized prompt ever
names the GBP 1,700 threshold. They say:

> "Compare the stated rent figure itself against **the budget**."
> "A rent at or below **the limit** passes. A rent above it fails."

It wrote rules about a threshold it could not see, phrased generically. And it
still derived the arithmetic from the data alone:

> "Convert weekly rents to monthly before comparing: weekly × 52 ÷ 12.
>  Example: £395 pw ≈ £1,712 pcm."

£395/week is `train-18`. The conversion is correct to the pound. Nobody supplied
that example or that sum.

Whether the dead import is a bug depends on intent. Supplying the requirements
would probably produce better prompts; not supplying them makes the result more
striking. It was unintentional either way, and it is the same in all six runs,
so it does not confound the comparison between arms.

---

## 6. Why the minibatch size had to change

With `reflection_minibatch_size=3` (GEPA's default) and a baseline making 3
mistakes in 30 training cases, the chance a sampled minibatch contains a mistake
is:

```
P(at least one error) = 1 - C(27,k)/C(30,k)
  k=3   ->  28%
  k=10  ->  56%
  k=12  ->  80%
```

At the default k=3 this was observed directly: seven consecutive iterations drew
clean minibatches and the optimiser proposed nothing at all. Every one logged:

```
Iteration N: All subsample scores perfect for parent 0. Skipping.
Iteration N: Reflective mutation did not propose a new candidate
```

That is `skip_perfect_score=True`, on by default and left alone - GEPA refuses
to reflect when there is nothing to reflect on, which is correct behaviour and
the reason a strong baseline starves the optimiser.

The same mechanism ended every run early: once a candidate hit 30/30 on train,
no further minibatch contained an error, and the run skipped the rest of its
budget. Reason seed 0 made 1 proposal then skipped 22 iterations in a row.

---

## 7. Where the 300 metric calls went

Reason seed 0, reconstructed from the logs:

| phase | calls |
|---|---|
| iteration 0: seed candidate on full valset | 10 |
| iterations 1-2: minibatch on parent, clean, skipped | 24 |
| iteration 3: minibatch on parent | 12 |
| iteration 3: proposed candidate on same minibatch | 12 |
| iteration 3: accepted, full valset | 10 |
| iterations 4-23: minibatches, all clean, skipped | ~240 |
| **total** | **~308** |

Only 24 of roughly 308 calls did any optimisation work. The rest confirmed that
there was nothing to learn. That is the real cost profile of running GEPA
against a strong baseline, and it is invisible unless you read the logs.

---

## 8. Bugs and gotchas hit along the way

**Duplicate case names (real bug, fixed).** GEPA's minibatch sampler draws with
replacement; `Dataset` rejects duplicate case names and the run died mid-flight
with `Duplicate case name: 'train-25'`, losing the results. Fix: give each batch
slot a unique synthetic name and map results back by position, so a case sampled
twice is evaluated twice and weighted twice:

```python
slot_names = [f"{case.name}#{i}" for i, case in enumerate(batch)]
```

**`raise_on_exception=True` is GEPA's default.** One unhandled error anywhere in
the adapter discards the whole run, including candidates already found. Worth
knowing before spending a long budget.

**`tqdm` is an undeclared requirement** of `display_progress_bar=True`. It isn't
a dependency of `gepa 0.1.4`, so the first optimise attempt failed on
`ImportError: tqdm must be installed`.

**`result.usage` is a property in pydantic-ai 2.71**, not a method. Calling
`result.usage()` works but emits a deprecation warning.

**`asyncio.run` inside a sync adapter method.** GEPA calls `evaluate`
synchronously; `dataset.evaluate` is async. The published example uses
`asyncio.get_event_loop().run_until_complete`; this uses `asyncio.run`, which
creates and disposes a fresh loop per batch. Fine here, would break if the
adapter were ever called from inside a running loop.

**Metadata fields added mid-experiment.** `feedback_mode` and `seed` were added
to the saved payload after the headline run, so `optimization.json` has them as
`null` while the five arm files have them populated. The values for that run
were `reason` and `0`.

---

## 9. What each file does

| file | role |
|---|---|
| `task.py` | both requirements blocks, baseline instruction, the agent, `TaskInput`/`CaseMetadata`, usage and cost accounting |
| `evals.py` | loads JSON into `Case`s, builds the four datasets, `ExactLabelMatch`; enforces that `optimization_dataset` is train+val only |
| `adapter.py` | `evaluate` / `make_reflective_dataset` / `propose_new_texts`; `_feedback()` holds both feedback modes; records every proposal into `candidates` for later inspection |
| `run_experiment.py` | `baseline`, `optimize --max-calls --minibatch --seed`, `final --repeats --skip-baseline` |
| `run_arms.ps1` | the five-arm sweep over seed x feedback mode |
| `report.py` | reads the saved JSON and computes every measure in REPORT.md section B |
| `smoke_test.py` | 2 adverts, 1 call each: auth, model string, structured output, usage |
| `smoke_test_gepa.py` | 3 adverts: `evaluate` -> reflective dataset -> one real proposer call |

Saved per arm: `{tag}_optimization.json` (config, selected prompt, every
proposal with the exact feedback it saw), `{tag}_optimized_prompt.txt`,
`{tag}_final_runs.json` (per-case predictions for all five repeats).

---

## 10. If you pick this up again

- **Three seeds per condition is the minimum**, and it was nearly not enough.
  Seed spread within a condition was 2.4-3.2 cases against a 0.8-case difference
  between conditions.
- **Give the proposer the requirements** and rerun. It is a one-line change to a
  dead import and the obvious next question.
- **The budget is mostly wasted** once a candidate fits the training set. Either
  stop early on a no-proposal streak, or grow the training set so there is
  continuing signal.
- **`skip_perfect_score=False` is a trap.** It forces reflection on clean
  minibatches; the smoke test showed the proposer then inventing requirements
  that do not exist and contradicting the labelling rules.
- **The remaining test failures cannot be fixed from this training set.** Train
  is at 100%, so there is no signal left for part-furnished or
  contradictory-rent cases. Fixing them means adding training cases of those
  kinds - and since those failures have now been observed on the test set,
  doing so would be fitting to the test set. A fresh test split would be
  required first.
