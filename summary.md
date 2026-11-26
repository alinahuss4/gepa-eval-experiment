# Using evaluation feedback to improve a model's judgement

A small experiment with GEPA, Pydantic AI and Pydantic Evals.

Everything above the divider is the talk. Everything below it is reference.

---

## The question

An evaluation normally tells you how good a system is. It does not make it any
better.

**Can the failures from an evaluation be fed back in automatically, so the system
improves itself?**

---

## The task

Read a rental advert and judge it against four requirements:

1. Rent no more than £1,700 per calendar month
2. A self-contained flat with at least one separate bedroom
3. Furnished
4. A cat permitted

Answer with one of three labels:

- **MATCH**: all four explicitly satisfied
- **NO_MATCH**: at least one explicitly fails
- **NEEDS_INFO**: nothing definitely fails, but something is missing, vague,
  conditional or contradicted

The hard cases look like this:

> One bedroom flat in Hampton, £1,550 per calendar month. Furnished with one
> separate bedroom and a living room. **Cats welcome at this property. Please
> note that the tenancy agreement states no cats may be kept.**

The advert contradicts itself, so the answer is not "no" but it is NEEDS_INFO.

---

## The pieces

| | what it is | what it does here |
|---|---|---|
| **task model** | `claude-haiku-5-5` | reads adverts, returns labels. The thing being tested - it only ever sees advert text, never the answer key. |
| **Pydantic AI** | library | makes the call, and forces the reply to be one of the three labels |
| **Pydantic Evals** | library | runs the task model over a batch and marks each answer 1 or 0. Answers *"how did it do?"* |
| **GEPA** | library | decides what to try next and whether to keep it. Answers *"what should we change?"* Never changes the model - it only rewrites instruction text. |
| **proposer model** | `claude-opus-5-5` | writes a new instruction from the failures. Never labels adverts. |

The important bit: **GEPA uses Pydantic Evals inside its own loop.** Every time
GEPA tries a candidate instruction, Pydantic Evals is what runs and marks it.
(Across one optimisation run that is about 300 adverts marked).

---

## The input

**80 adverts**, split three ways:

| split | count | used for |
|---|---|---|
| training | 30 | the mistakes that become feedback |
| validation | 10 | deciding whether a new instruction is actually better |
| test | 40 | the final measurement only - never seen during improvement |

Each advert is stored with the correct label and a one-sentence explanation of
why, for example *"the advert says pets are welcome and then that no pets may be
kept."*

**The starting instruction**, and the only thing allowed to change:

> Assess this rental advert against the supplied requirements.
> Return MATCH, NO_MATCH or NEEDS_INFO.

The task model is also given the four requirements but it is **not** told
what the three labels mean, how to convert a weekly rent, that bills don't
count, or what to do with a self-contradicting advert. Those rules were withheld
on purpose - they are exactly what the experiment is testing whether feedback
can teach.

---

## The process

Four moves: write the data, measure the "before", run the loop, measure the
"after". The loop is the interesting part.

Measured before anything was optimised, the starting instruction scored
**35 out of 40** on the test set. Four of its five mistakes were
self-contradicting adverts labelled NO_MATCH instead of NEEDS_INFO - the
failures had a pattern.

Then the training and validation adverts go to GEPA, and this runs:

**1. Sample.** *GEPA.* Takes 12 adverts at random from the 30 training adverts.

**2. Run and mark.** *Task model, then Pydantic Evals.* The task model labels
all 12; Pydantic Evals marks each 1 or 0.

**3. Stop if there is nothing to learn.** *GEPA.* If all 12 are correct, it
skips and starts again. No mistake means nothing to reflect on.

**4. Describe the mistakes.** *Plain code, no model.* For each wrong answer,
build a record: the advert, the label the task model gave, and a sentence saying
what went wrong -

> Predicted NO_MATCH, expected NEEDS_INFO. Reason: the advert says pets are
> welcome and then that no pets may be kept.

Three stored values glued together: the label given, the correct label, and the
explanation written when the adverts were created.

**5. Ask for a better instruction.** *Proposer model.* It receives the current
instruction plus up to ten of these records, and writes a new instruction.

**6. Keep it only if it earns its place.** *Task model re-runs, GEPA decides.*
The new instruction goes back over the same 12 adverts. Better? GEPA keeps it
and checks it on all 10 validation adverts. Worse? It throws it away.

Then repeat, up to a budget of 300 adverts evaluated.

**The two models never talk to each other, and the task model never sees a
correct answer.** It produces labels, Pydantic Evals turns those into marks,
code turns the wrong ones into sentences, and only then does the proposer model
see anything - and what it sees is failures, never a live advert to judge.
Correct answers and explanations exist only on that side of the wall, and only
for training and validation adverts. The 40 test adverts never enter the loop.

### What came out of it

Every run produced an instruction containing rules I didn't type in. The clearest:

> **Never resolve a contradiction by picking one statement. A
> self-contradiction is unresolved, not a violation.**

That is the model's own mistake, turned into a general rule, derived from its
report card.

---

## What was run

The loop was run **six times**, varying two things:

- **the random seed** (0, 1, 2) - which adverts get sampled, so which mistakes
  the proposer model sees
- **what the proposer model is told about a mistake** - either the full reason
  sentence above, or *only* a score: `{"accuracy": 0.0}`, meaning "this was
  wrong" with no explanation at all

That second one is the control, and it is what Pydantic's published example
does. It tests whether the *reason* was the active ingredient, or just the loop.

Each resulting instruction was then run over the 40 test adverts **five times**,
because the model does not answer identically every time.

---

## Results

| instruction | five runs, out of 40 | average |
|---|---|---|
| starting instruction | 35, 34, 35, 35, 35 | **34.8 (87.0%)** |
| reason feedback, seed 0 | 38, 37, 37, 37, 37 | 37.2 (93.0%) |
| reason feedback, seed 1 | 39, 40, 39, 40, 39 | 39.4 (98.5%) |
| reason feedback, seed 2 | 37, 38, 37, 36, 37 | 37.0 (92.5%) |
| score only, seed 0 | 40, 40, 40, 40, 40 | **40.0 (100%)** |
| score only, seed 1 | 38, 36, 37, 36, 37 | 36.8 (92.0%) |
| score only, seed 2 | 39, 39, 40, 39, 39 | 39.2 (98.0%) |

All the movement is in one label:

| right answer was | starting | improved |
|---|---|---|
| MATCH (13 adverts) | 13/13 | 13/13 |
| NO_MATCH (14 adverts) | 14/14 | 14/14 |
| NEEDS_INFO (13 adverts) | **8/13** | **10–13/13** |

Cost: about $0.85

---

## Three findings

**1. It worked, and it reproduces.** All six improved instructions beat the
starting one. The starting instruction's best single run was 35 out of 40; the
worst single run of any improved instruction was 36. 

**2. The written reason made no measurable difference.** This was the point of
the experiment, and it did not hold up. Averaged over three seeds: 37.9 out of
40 with reasons, 38.7 without.

The likely explanation: the proposer model still sees the advert and the wrong
label, and `claude-opus-5-5` is capable enough to work out the reason itself on
a task whose rules can be inferred from the examples.

If that generalises, the expensive part of expert involvement - writing out the
*why* - may be skippable, and just saying which answer is right may be enough.

Caveat: one task, and one where the rules are deducible. Where the rule is
private convention rather than logic, the reason would very plausibly matter.

**3. The seed mattered more than the design**, changing the **design** (reason vs score) moved the result by 0.8 of an advert. Changing nothing but the **random seed** moved it by up to
2.4. 

---

## What this does not show

- **The rules were deliberately withheld.** This shows feedback can recover
  judgement rules the model was never given. It does not show it improves an
  instruction that already contains them.
- **Small sets.** 40 test adverts, so one advert is 2.5 percentage points.
- **Synthetic data**, real listings are messier.

---
---

# Reference - not for reading aloud

Everything below here is for answering questions, not for presenting.

---

## The code, tool by tool

### Pydantic AI - makes the call

The agent is declared once. `output_type` is what forces the reply to be one of
the three labels, so the model physically cannot waffle:

```python
advert_agent = Agent(
    "anthropic:claude-haiku-5-5",
    output_type=Literal["MATCH", "NO_MATCH", "NEEDS_INFO"],
    system_prompt=REQUIREMENTS,          # frozen
    instructions=BASELINE_INSTRUCTION,   # the only optimisable text
    model_settings=ModelSettings(thinking="low"),
)

async def classify_advert(inputs: TaskInput) -> Label:
    result = await advert_agent.run(inputs.advert)
    return result.output
```

The request that actually goes to the API is one system message - the
requirements and the instruction concatenated - then the advert as the user
message:

```
SYSTEM:
You are assessing rental adverts against a fixed set of requirements.

[the four requirements, exactly as listed above]

Assess this rental advert against the supplied requirements.
Return MATCH, NO_MATCH or NEEDS_INFO.

USER:
One bedroom flat in Hampton, GBP 1,550 per calendar month. Furnished with one
separate bedroom and a living room. Cats welcome at this property. [...]
```

No label, no explanation, no case ID. The reply is a single word.

### Pydantic Evals - runs and marks

A test case:

```python
Case(
    name="train-28",
    inputs=TaskInput(advert="A smart one bedroom flat in Balham..."),
    expected_output="NEEDS_INFO",
    metadata=CaseMetadata(
        explanation="The advert says pets are welcome and then that no pets "
                    "may be kept, a direct contradiction...",
        scenarios=["contradiction"],
        split="train",
    ),
)
```

The marker, in full. This is the entire scoring logic of the experiment:

```python
class ExactLabelMatch(Evaluator[TaskInput, Label, CaseMetadata]):
    def evaluate(self, ctx):
        return {"accuracy": 1.0 if ctx.output == ctx.expected_output else 0.0}
```

And the call that runs everything:

```python
report = await dataset.evaluate(classify_advert, max_concurrency=5)
```

That returns a report object whose rows carry the advert, the label given, the
expected label, the score and the metadata - readable by code, which is what
makes the next step possible.

### GEPA - decides what to change

```python
result = optimize(
    seed_candidate={"instructions": json.dumps(BASELINE_INSTRUCTION)},
    trainset=train_cases,           # 30 adverts
    valset=val_cases,               # 10 adverts
    adapter=adapter,                # the bridge to Pydantic Evals
    max_metric_calls=300,           # budget, counted in adverts evaluated
    reflection_minibatch_size=12,
    seed=0,
)
```

Note what is *not* passed: the 40 test adverts. They are not reachable from
inside this call.

GEPA knows nothing about Pydantic Evals, so `adapter.py` bridges them with
three methods:

```python
def evaluate(self, batch, candidate, capture_traces=False):
    # swap the candidate instruction in, run it through Pydantic Evals
    with self.agent.override(instructions=instructions):
        report = asyncio.run(batch_dataset.evaluate(self.task, ...))

def make_reflective_dataset(self, candidate, eval_batch, components):
    # turn the marked failures into {advert, label given, feedback} records
    # THIS is where the feedback sentence is built

def propose_new_texts(self, candidate, reflective_dataset, components):
    # send those records to the proposer model, collect the new instruction
```

The feedback sentence itself, the crux of the experiment:

```python
if FEEDBACK_MODE == "score":
    return json.dumps({"accuracy": score})          # the control arm
return f"Predicted {predicted}, expected {expected}. Reason: {explanation}"
```

---

## Index

| Ask | open this |
|---|---|
| What did GEPA actually write? | `results/optimized_prompt.txt` - read the contradiction rule aloud |
| Show me the numbers | `results/results_table.md` |
| What exactly was sent to the model? | `results/TECHNICAL_WALKTHROUGH.md`, section 1 |
| What feedback did the proposer actually see? | `results/optimization.json` - the `candidates_proposed` entries hold the verbatim feedback for every proposal |
| Can I see the data? | `data/cases.json` (training + validation), `data/test_cases.json` (the held-out 40) |
| Where's the interesting code? | `adapter.py` - the three methods that join GEPA to Pydantic Evals |
| Why did you do X that way? | `DECISIONS.md` |
| Is there a full write-up? | `results/REPORT.md` for the formal version, `explanation.md` for the end-to-end walkthrough |

---

## Questions 
**Couldn't you have just written that prompt yourself?** 
Yes - and that is the sharpest question. Hand-write the rules into the prompt and the task model scores about 93% on training immediately, roughly what GEPA reached. The claim is not that GEPA beats a careful human. It is that GEPA *derived* those rules from failure data with nobody reading the failures, which is the part that scales when you have ten thousand cases and no time to read them.

**Is it just saying NEEDS_INFO more often to be safe?"**
Mostly no: NEEDS_INFO accuracy rose while MATCH and NO_MATCH stayed perfect in five of six runs. One run did exactly that, though - its MATCH accuracy fell from 13/13 to 9/13 while overall accuracy still rose.

**Does this fine-tune the model?** 
No. Not one weight changes. The model is identical before and after; only a block of instruction text differs.

**How is this different from DSPy?** 
Same family - automated optimisation of prompts against a metric - and GEPA sits in that lineage. GEPA is a standalone library with adapters for DSPy, LangChain and others. I picked it because it had a working Pydantic Evals example to start from.

**What's the 'Pareto' in Genetic-Pareto for?**
GEPA does not keep only the best-average prompt. It tracks which *individual* cases each candidate gets right and keeps a front of candidates that are each best at something, so a prompt that is mediocre overall but uniquely cracks two hard cases stays in the pool. It stops the search collapsing down one lineage.

**Would this work on real data?** 
Unknown from this experiment. Real listings are messier, and the labels here were exact because the adverts were invented. The failure mode I would watch for is the one in finding 3: a headline number improving while a specific error class gets worse.
