# End-to-end explanation of the experiment
---

# Part 1: What the experiment was for

## The question

When you build something with a language model, you normally write a set of test
cases, run the model against them, and get a score: "it gets 87% of these
right". That score tells you how good the system is. It does not make the
system any better.

The question this experiment answers is: **can the failures from that test set
be fed back into the system automatically, so that the system improves?**

In other words, can evaluation data be used as fuel for improvement rather than
only as a measuring stick?

## The job the model was given

The model reads a rental advert and decides whether the flat meets four fixed
requirements:

1. Rent is no more than £1,700 per calendar month
2. It is a self-contained flat with at least one separate bedroom
3. It is furnished
4. A cat is permitted

It must answer with exactly one of three labels:

- **MATCH**: the advert explicitly satisfies all four requirements
- **NO_MATCH**: the advert explicitly fails at least one requirement
- **NEEDS_INFO**: nothing definitely fails, but at least one requirement is
  missing, vague, conditional, or contradicted somewhere in the advert

Here is an advert where the right answer is NEEDS_INFO:

> One bedroom flat in Hampton, £1,550 per calendar month. Furnished with one
> separate bedroom and a living room. Cats welcome at this property. Please note
> that the tenancy agreement states no cats may be kept.

The advert says cats are welcome and then says no cats may be kept. You cannot
tell whether a cat is allowed, so the answer is not "no" but it is "I need more
information

# Part 2: How it runs

## Two language models, doing two different jobs

**The task model** is the one being tested. It reads an advert and produces a
label. Here,`claude-haiku-5-5` - deliberately one of the smaller and cheaper
models. 

**The proposer model** never reads an advert in order to label it. Its only job
is to rewrite the instruction that the task model is given. Here, `claude-opus-5-5`, one of the most capable models, because rewriting an
instruction based on a set of failures is the harder of the two jobs. 

## The instruction being improved

The task model receives a message made of two parts. The first part is frozen
and never changes:

```
You are assessing rental adverts against a fixed set of requirements.

REQUIREMENTS
1. Rent is at most GBP 1,700 per calendar month.
2. A self-contained flat with at least one separate bedroom.
3. Furnished.
4. A cat is permitted.
```

The second part is the **instruction**, and it is the only thing in the entire
experiment that is allowed to change:

```
Assess this rental advert against the supplied requirements.
Return MATCH, NO_MATCH or NEEDS_INFO.
```

Then the advert text itself is sent as a separate message.

**Important:**  it never says what MATCH, NO_MATCH or
NEEDS_INFO actually mean. It never says how to convert a weekly rent into a
monthly one. It never says that bills do not count towards the rent, or that a
studio flat fails the bedroom requirement, or what to do when an advert
contradicts itself.

Those rules were deliberately left out. They are exactly the kind of judgement
the experiment is testing whether feedback can teach. If the model were handed
them up front, there would be nothing left to learn.

## The three sets of adverts

80 adverts were generated, split into three groups that are used for
completely different purposes:

| group | how many | what it is for |
|---|---|---|
| **training set** | 30 | The adverts the system is allowed to learn from. Its mistakes here become the feedback. |
| **validation set** | 10 | Used to decide whether a newly written instruction is actually better than the old one. |
| **test set** | 40 | Locked away. Used only at the very end, to measure the result. Never seen during improvement. |

Keeping the test set separate is what makes the final number trustworthy. If
the system had been allowed to learn from the test adverts, a good score would
only prove it had memorised them.

Each advert is stored with four things: the advert text, the correct label, a
one-sentence explanation of why that is the correct label, and some tags
describing what kind of case it is.

---

# Part 3: What each file is and what is in it

## The data

**`data/cases.json`** — the training set (30 adverts) and validation set (10
adverts). Each entry contains the advert text, the correct label, the
one-sentence explanation, and scenario tags. This file was frozen after being
reviewed and has not been changed since.

## The code

**`task.py` - defines the thing being tested**

Contains:
- the three valid labels, declared as a fixed list so the model physically
  cannot reply with anything else
- the starting instruction
- the task model itself, assembled and ready to call
- one function, `classify_advert`, which takes an advert and returns a label

**`evals.py` - defines the test sets and the marking**

Contains:
- code that reads the two data files and turns each advert into a test case
  object
- the marker, which is four lines long and does one thing: compare the label
  the model gave against the correct label, and award 1 if they are identical
  and 0 if they are not
- four assembled test sets: training, validation, test, and a combined
  training-plus-validation set

That last one matters. The combined training-plus-validation set is the *only*
one ever handed to the improvement process. The test set is not reachable from
inside it. The separation is enforced here, in code, rather than left to
discipline.

**`adapter.py` - ** translator, and the most important file**

The improvement tool (GEPA) and the testing tool (Pydantic Evals) know nothing
about each other. This file is the only thing that talks to both. It does three
jobs:

1. **Run a trial.** Given a proposed instruction, temporarily swap it into the
   task model, run it over a batch of adverts, and report how many were right.
2. **Build the feedback.** For each advert the task model got wrong, assemble a
   sentence describing the mistake. This is the part the experiment was really
   about
3. **Ask for a rewrite.** Send the current instruction plus the feedback to the
   proposer model and collect the new instruction it writes.

**`run_experiment.py` - the control panel**

Three commands:
- `baseline` - run the starting instruction over all three sets and record the
  scores. This is the "before" measurement.
- `optimise` - run the improvement loop on training and validation adverts
  only, and save the best instruction it finds along with every instruction it
  tried along the way.
- `final` - run the starting instruction and the improved instruction over the
  test set several times each, and save every individual decision.

It runs each prompt over the test set repeatedly because the model does not
give identical answers every time. Measuring once would not tell you whether a
difference is real or just the model being inconsistent.

## The outputs

For each variation of the experiment, four files are saved:

| file pattern | contains |
|---|---|
| `*_baseline_runs.json` | every decision the starting instruction made, advert by advert |
| `*_optimisation.json` | the settings used, the instruction chosen, and every instruction tried along the way together with the exact feedback that produced it |
| `*_optimised_prompt.txt` | the final improved instruction, as plain text |
| `*_final_runs.json` | every decision from every repeat run on the test set |

## The written documents

| file | what it is |
|---|---|
| `results/REPORT.md` | the main write-up: the prompts, the results tables, examples of changed decisions, the history of the optimisation, and the conclusions with their limitations |
| `results/TECHNICAL_WALKTHROUGH.md` | behind-the-scenes notes: the exact messages sent at every layer, with real payloads copied out of the saved files |
| `DECISIONS.md` | a log of the choices made and why, including the ones that would be easy to undo by accident |
| `explanation.md` | this document |

The files without a prefix — `results/baseline_runs.json`,
`results/optimisation.json`, `results/optimised_prompt.txt`,
`results/final_runs.json` and `results/results_table.md` — are the headline run
(reason feedback, seed 0) together with the baseline measurement, which is
shared by all six variations. The other five variations are prefixed
`reason_s1`, `reason_s2`, `score_s0`, `score_s1` and `score_s2`.

---

# Part 4 — How the improvement loop actually works

The improvement tool is called **GEPA**. It does not change the model in any
way. No training happens, no weights are adjusted. It only rewrites a block of
instruction text and checks whether the rewrite scores better.

It works as a loop. Here is one full turn of it, in order:

**Step 1 — Take a sample.** Pick 12 adverts at random from the 30 training
adverts.

**Step 2 — Run the current instruction over them.** The task model labels all
12. Each one is marked 1 or 0.

**Step 3 — Check whether there is anything to learn.** If all 12 were correct,
stop here and start again with a different sample. There is no mistake to
reflect on, so there is nothing to improve from. (This sounds like a detail. It
is not — see Part 6.)

**Step 4 — Describe the mistakes.** For each advert that was wrong, build a
record containing three things: the advert text, the label the task model gave,
and a sentence saying what went wrong. For the Hampton advert above, that
sentence is:

> Predicted NO_MATCH, expected NEEDS_INFO. Reason: The advert says pets are
> welcome and then that no pets may be kept, a direct contradiction about the
> cat requirement with nothing else failing.

**This sentence is assembled by ordinary code, not written by a model.** It
glues together three stored values: the label the task model gave, the correct
label from the answer key, and the one-sentence explanation written by hand when
the adverts were created. Because it is produced by code, it is identical on
every run and cannot be a fabrication.

**Step 5 — Ask for a better instruction.** Send the proposer model the current
instruction and up to ten of these records, with the mistakes listed first.
Ask it to write an improved instruction. It returns one.

**Step 6 — Test the new instruction on the same 12 adverts.** If it scores
better than the old one did, keep it. If not, throw it away.

**Step 7 — If it was kept, test it on all 10 validation adverts.** This is the
check on whether the improvement is real or specific to those 12 adverts. The
best instruction so far is tracked by this validation score.

**Step 8 — Repeat** until the budget runs out. The budget was 300 advert
evaluations per run.

One important rule throughout: **the task model never sees a correct answer or
an explanation.** It only ever sees an advert. The correct answers and
explanations go to the proposer model, and only for training and validation
adverts. The 40 test adverts are never involved.

---

# Part 5 — What was run, step by step, and what each step produced

## Step A — Check the setup works

`smoke_test.py`, then `smoke_test_gepa.py`.

**Produced:** confirmation that the API key worked, that the model returned one
of the three labels, and that the whole improvement machinery ran end to end.
Cost: about two hundredths of a penny for the first, under two pence for the
second.

## Step B — Measure the starting point

`run_experiment.py baseline`.

**Produced:** `results/baseline_runs.json` and these scores:

| set | score |
|---|---|
| training (30 adverts) | 27 out of 30 — 90.0% |
| validation (10 adverts) | 9 out of 10 — 90.0% |
| test (40 adverts) | 35 out of 40 — 87.5% |

The five test-set mistakes were not random. Four of them were adverts that
contradicted themselves, which the model labelled NO_MATCH when the correct
answer was NEEDS_INFO. It was treating "the advert disagrees with itself" as
"the answer is no", rather than "nobody can tell".

This is the moment the experiment became worth running: the mistakes formed a
clear, learnable pattern.

## Step C — Run the improvement loop

`run_experiment.py optimize`, six times in total.

Six runs were done because two things needed varying:

- **The random starting number (the "seed").** This controls which adverts get
  sampled in Step 1 of the loop. Change it and the proposer model sees different
  mistakes and writes a different instruction. Three values were used: 0, 1, 2.
- **What the proposer model is told about a mistake.** Two versions:
  - the full sentence with the reason, as described in Part 4
  - only a score — literally `{"accuracy": 0.0}`, meaning "this one was wrong",
    with no explanation at all. This is what Pydantic's published example does,
    and it was included as a control to find out whether the reason was actually
    the thing that mattered.

Three seeds times two feedback versions equals six runs.

**Produced:** six improved instructions, and a record of every instruction tried
along the way together with the exact feedback that produced it.

All six improved instructions contained rules that nobody had typed in. The
clearest example:

> Never resolve a contradiction by picking one statement. A self-contradiction
> is unresolved, not a violation.

That rule is the model's own mistake, turned into a general instruction, derived
from its report card.

## Step D — Measure the result

`run_experiment.py final --repeats 5`, for each of the six improved
instructions.

Each instruction was run over the 40 test adverts five separate times, because
the model does not answer identically every time. Running once would make it
impossible to tell a real improvement from ordinary inconsistency.

**Produced:** `*_final_runs.json` for each variation, holding every individual
decision, and these scores:

| instruction | five runs, out of 40 | average | lowest to highest |
|---|---|---|---|
| starting instruction | 35, 34, 35, 35, 35 | **34.8 (87.0%)** | 34–35 |
| improved, reason feedback, seed 0 | 38, 37, 37, 37, 37 | 37.2 (93.0%) | 37–38 |
| improved, reason feedback, seed 1 | 39, 40, 39, 40, 39 | 39.4 (98.5%) | 39–40 |
| improved, reason feedback, seed 2 | 37, 38, 37, 36, 37 | 37.0 (92.5%) | 36–38 |
| improved, score-only feedback, seed 0 | 40, 40, 40, 40, 40 | **40.0 (100%)** | 40 |
| improved, score-only feedback, seed 1 | 38, 36, 37, 36, 37 | 36.8 (92.0%) | 36–38 |
| improved, score-only feedback, seed 2 | 39, 39, 40, 39, 39 | 39.2 (98.0%) | 39–40 |

## Step E — Calculate the figures

`report.py`.

**Produced:** `results/results_table.md`, containing accuracy, the costly error
types, accuracy per label, and the list of individual adverts whose answer
changed.

---

# Part 6 — Following one advert all the way through

To make this concrete, here is the Hampton advert travelling through the entire
system.

1. The advert is stored in the data file with its correct label (NEEDS_INFO) and
   its explanation ("the advert says pets are welcome and then that no pets may
   be kept…").

2. The improvement loop samples it as one of 12 training adverts.

3. The task model is sent the frozen requirements, the current instruction, and
   the advert text. It replies `NO_MATCH`.

4. The marker compares `NO_MATCH` against the stored `NEEDS_INFO`. They differ,
   so it scores **0**.

5. The translator file builds a record: the advert text, `NO_MATCH`, and the
   sentence *"Predicted NO_MATCH, expected NEEDS_INFO. Reason: the advert says
   pets are welcome and then that no pets may be kept…"*.

6. That record, plus up to nine others, goes to the proposer model along with
   the current instruction.

7. The proposer model writes a longer instruction containing the new rule about
   contradictions.

8. The new instruction is tested on the same 12 adverts. It scores 12 out of 12,
   up from 11. It is kept.

9. It is tested on all 10 validation adverts. It scores 10 out of 10, up from 9.
   It becomes the best instruction so far.

10. At the very end, the improved instruction is run over the 40 test adverts.
    One of them is a different self-contradicting advert, about Kingston,
    that the starting instruction also got wrong. The improved instruction now
    gets it right — the rule learned from a pets contradiction transferred to a
    furnishing contradiction.

---

# Part 7 — What the results mean

## The improvement is real

Every one of the six improved instructions beat the starting instruction. The
starting instruction's best single run was 35 out of 40. The worst single run of
any improved instruction was 36 out of 40. The two sets of scores do not overlap
at all.

That matters because the model is inconsistent between runs — but only by about
one advert. The improvement is two to five adverts. It is bigger than the noise.

## All the improvement is in one label

| what the right answer was | starting instruction | improved |
|---|---|---|
| MATCH (13 adverts) | 13 out of 13 | 13 out of 13 |
| NO_MATCH (14 adverts) | 14 out of 14 | 14 out of 14 |
| NEEDS_INFO (13 adverts) | 8 out of 13 | 10 to 13 out of 13 |

The starting instruction was already perfect at recognising definite passes and
definite failures. Everything that improved was its handling of uncertainty.

## It is not simply hedging more

The obvious worry is that the model learned to say "NEEDS_INFO" more often and
got lucky. Four of the six improved instructions never once answered NEEDS_INFO
where the evidence was actually sufficient, while keeping MATCH and NO_MATCH
perfect. The extra NEEDS_INFO answers were the correct ones.

One exception, which is worth knowing about: one of the six (score-only
feedback, seed 1) did exactly what the worry describes. Its NEEDS_INFO accuracy
went to 13 out of 13, but its MATCH accuracy fell to 9 out of 13 — it broke four
perfectly straightforward adverts. Its overall accuracy still rose, from 87% to
92%, so the headline number looked like a success while the thing underneath got
worse in a way that would be obvious to anyone actually using it.

## Two findings that were not expected

**The explanation turned out not to matter.** The whole point of the experiment
was the hand-written reason sentence. The control version, which told the
proposer model nothing but "this one was wrong", did just as well — in fact it
produced both the single best instruction and the single worst. Averaged across
three seeds: 37.9 out of 40 with reasons, 38.7 out of 40 without. The difference
is smaller than the variation between seeds, so this experiment cannot tell them
apart.

The likely explanation is that the proposer model still sees the advert text and
the wrong label, and `claude-opus-5-5` is capable enough to work out the reason
for itself on a task whose rules can be inferred from the examples.

**The random seed mattered more than the design.** Within the reason-feedback
version alone, the three seeds averaged 37.0, 37.2 and 39.4 out of 40. That
spread is almost as large as the whole improvement. Choosing different single
seeds could have "proved" either feedback design better. This is why three runs
of each were done, and why any single-run result should be distrusted.

## What this does not show

- **The rules were deliberately withheld.** This shows that feedback can
  recover judgement rules the model was never given. It does **not** show that
  feedback improves an instruction that already contains those rules.
- **The sets are small.** 40 test adverts, so one advert is 2.5 percentage
  points.
- **The adverts are synthetic**, all written by one model. Real listings are
  messier.
- **Three seeds per design is few.** The correct statement about the two
  feedback designs is "no difference could be detected", not "there is no
  difference".
- **One task, one pair of models.** Nothing here shows this transfers
  elsewhere.

## Cost

About 85 US cents in total for everything in the write-up: one baseline
measurement, six improvement runs, and thirty-five test-set runs. Roughly two
hours of wall-clock time.

---

# Part 8 — Glossary

**Advert** — one of the 80 made-up rental listings.

**Answer key** — the correct label stored with each advert, plus the
one-sentence explanation of why it is correct.

**Baseline / starting instruction** — the single-sentence instruction the
experiment began with, before any improvement.

**Feedback** — the sentence describing a mistake, passed to the proposer model.
Assembled by code from the answer key, never written by a model.

**GEPA** — the tool that runs the improvement loop. It rewrites instruction
text; it does not train or modify the model.

**Instruction** — the only text allowed to change. Everything else is frozen.

**Label** — one of MATCH, NO_MATCH or NEEDS_INFO.

**Marker / evaluator** — four lines of code that compare the model's label
against the answer key and award 1 or 0. No model is involved.

**Proposer model** — `claude-opus-5-5`. Rewrites the instruction based on
failures. Never labels adverts for scoring purposes.

**Pydantic AI** — the library used to make the call to the model and to force
the reply to be one of the three labels.

**Pydantic Evals** — the library used to run the task model over a set of
adverts, mark each one, and return the results in a form that code can read.

**Seed** — the random starting number controlling which adverts get sampled
during the improvement loop. Different seed, different sampled mistakes,
different resulting instruction.

**Task model** — `claude-haiku-5-5`. The thing being tested. Reads adverts and
produces labels.

**Test set** — the 40 adverts used only for the final measurement, never during
improvement.

**Training set** — the 30 adverts whose mistakes become feedback.

**Validation set** — the 10 adverts used to decide whether a newly written
instruction is genuinely better.
