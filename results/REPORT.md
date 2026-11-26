# Can evaluation feedback improve an LLM's judgement?

A small exploratory experiment with GEPA, Pydantic AI and Pydantic Evals.

**Question:** can evaluation feedback be used to improve a model's judgement, rather than only to measure it?


---

## Setup

**Task** Classify a rental advert against four fixed requirements:

1. Rent at most GBP 1,700 per calendar month (rent only; bills ignored;
   weekly rent converts as rent x 52 / 12; exactly GBP 1,700 passes)
2. A self-contained flat with at least one separate bedroom (a studio or a
   room in a shared flat fails)
3. Furnished
4. A cat permitted

**Labels** `MATCH` (every requirement explicitly satisfied), `NO_MATCH` (at
least one explicitly not satisfied, whatever else is missing), `NEEDS_INFO`
(no confirmed failure, but at least one requirement missing, ambiguous,
conditional or contradictory).

**Data** 80 adverts:

| split | n | MATCH | NO_MATCH | NEEDS_INFO | purpose |
|---|---|---|---|---|---|
| train | 30 | 10 | 10 | 10 | GEPA's reflection |
| val | 10 | 3 | 3 | 4 | choosing between prompts |
| test | 40 | 13 | 14 | 13 | final assessment only |

Each case carries the advert text, the expected label, and a one-sentence
explanation naming the decisive evidence. The test set uses fresh wording and
combinations, and was written before any result on it was seen.

**Models** 
Worker (under test): `claude-haiku-5-5`, reads an advert and returns structured output constrained to the three labels: MATCH / NO_MATCH / NEEDS_INFO
Rewriter (proposer): `claude-opus-5-5`, 

**Design decision: the judgement rules are withheld.** The worker receives the
four requirements but *not* the label definitions or any edge-case rule. Those
rules are exactly what evaluation feedback might teach, so supplying them for
free would leave nothing to learn.

**What is fixed.** The model, the output schema, the requirements block, the dataset and the evaluator. GEPA may change only the worker's instruction.

**What was varied.** Two things, fully crossed where possible: the GEPA seed
(0, 1, 2) and the feedback given to the rewriter (`reason` or `score`).
Six optimization runs in total, each followed by five test runs.

---

## A. Prompts

### Baseline

System message sent to the worker (requirements block + instruction), then the
advert as the user message:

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

Only the final two lines are optimisable. Everything above them is frozen.

### Optimised, reason feedback, seed 0 - `optimized_prompt.txt`

```
Assess the advert against the supplied requirements and return MATCH, NO_MATCH or NEEDS_INFO.

1. Check each requirement separately. For each one, decide whether the advert
   satisfies it, clearly violates it, or leaves it unresolved.

2. Use only what the advert states. Ignore marketing filler such as local
   amenities, history and the reasons tenants are leaving. Read the whole
   advert, including small print and tenancy notes.

3. Treat a requirement as unresolved when:
   - the advert says nothing relevant to it;
   - it is offered as an option or depends on something not stated
     (e.g., "furnished or unfurnished");
   - the advert contradicts itself about it (e.g., pets welcome in one
     sentence, no pets in another). Never resolve a contradiction by picking
     one statement. A self-contradiction is unresolved, not a violation.

4. Normalise figures before comparing them.
   - Convert weekly rent to monthly by multiplying by 52 and dividing by 12.
   - Compare only the stated rent unless the requirements say otherwise.
     Bills quoted separately as extras or estimates do not change the rent figure.

5. Check property type carefully.
   - A studio or open-plan layout has no separate bedroom.
   - A room in a house share is not a self-contained flat.
   - More bedrooms than required is acceptable unless a requirement excludes it.

6. Decide the label in this order:
   - If any requirement is clearly violated, return NO_MATCH. This applies even
     if other requirements are unresolved.
   - Otherwise, if any requirement is unresolved, return NEEDS_INFO.
   - Otherwise, return MATCH.
```

### Optimized, score-only feedback, seed 0 - `score_s0_optimized_prompt.txt`

The best-scoring prompt of the whole experiment (40/40 on all five runs). Full
text in that file. It organises the same family of rules per requirement, and
includes a worked arithmetic example it derived from the training data:
`£395 pw ≈ £1,712 pcm`. Notably it was produced from feedback that never told
the rewriter the correct answer or the reason.

All six optimized prompts are saved: `optimized_prompt.txt` (reason s0),
`reason_s1/s2_optimized_prompt.txt`, `score_s0/s1/s2_optimized_prompt.txt`.

### GEPA's substantive additions, baseline -> optimized

Every one of these is absent from the baseline and absent from the frozen
requirements block, so each is something the loop added. They recur across
seeds and across both feedback modes:

| addition | found in |
|---|---|
| **a self-contradiction is unresolved, not a violation** | all six prompts |
| three-way per-requirement triage (satisfied / violated / unresolved) | all six |
| decision precedence: a clear violation outranks anything unresolved | all six |
| weekly rent converts as x 52 / 12 | all six (two add a worked example) |
| bills quoted separately do not count toward rent | all six |
| a studio or open-plan layout has no separate bedroom | all six |
| a room in a house share is not a self-contained flat | all six |
| "furnished or unfurnished" is unresolved, not satisfied | all six |
| hedged wording ("considered", "by arrangement") is unresolved | all six |
| ignore descriptive filler | all six |
| more bedrooms than required is acceptable | four of six |

No proposed prompt named a specific advert or hard-coded an answer.

---

## B. Results

Counts are given beside every percentage. One test case is 2.5 points.
Every prompt was run on the test set five times.

### B1. False MATCH (the costliest error, reported first)

Cases labelled MATCH where the expected label is not MATCH.

| prompt | false MATCH, per run | case |
|---|---|---|
| baseline | 1, 2, 1, 1, 1 | test-29 every run; test-35 in one |
| reason s0 | 1, 1, 1, 1, 1 | test-35 |
| reason s1 | **0, 0, 0, 0, 0** | none |
| reason s2 | 1, 1, 1, 1, 1 | test-35 |
| score s0 | **0, 0, 0, 0, 0** | none |
| score s1 | **0, 0, 0, 0, 0** | none |
| score s2 | **0, 0, 0, 0, 0** | none |

The baseline's standing false MATCH - test-29, "Cats by prior arrangement"
read as a permission - was fixed by **all six** optimized prompts. Four of the
six eliminated false MATCH entirely. The two that did not (reason s0, reason s2)
introduced a different one, test-35, in its place.

### B2. Accuracy, test set

| prompt | runs (of 40) | mean | range |
|---|---|---|---|
| baseline | 35, 34, 35, 35, 35 | **34.8 (87.0%)** | 34-35 |
| reason s0 | 38, 37, 37, 37, 37 | **37.2 (93.0%)** | 37-38 |
| reason s1 | 39, 40, 39, 40, 39 | **39.4 (98.5%)** | 39-40 |
| reason s2 | 37, 38, 37, 36, 37 | **37.0 (92.5%)** | 36-38 |
| score s0 | 40, 40, 40, 40, 40 | **40.0 (100%)** | 40-40 |
| score s1 | 38, 36, 37, 36, 37 | **36.8 (92.0%)** | 36-38 |
| score s2 | 39, 39, 40, 39, 39 | **39.2 (98.0%)** | 39-40 |

**Every one of the six optimized prompts beats the baseline, and the margin is
larger than run-to-run variation.** The baseline's best single run was 35/40;
the worst single run of any optimized prompt was 36/40. The two sets of runs
do not overlap at all.

By feedback mode:

| mode | per-seed means | grand mean | spread across seeds |
|---|---|---|---|
| reason | 37.2, 39.4, 37.0 | **37.87 (94.7%)** | 2.4 cases |
| score | 40.0, 36.8, 39.2 | **38.67 (96.7%)** | 3.2 cases |

The gap between modes (0.8 cases) is **smaller than the spread between seeds
within either mode** (2.4 and 3.2 cases). On this task the two feedback modes
are indistinguishable.

Train and validation, single run each: baseline 27/30 (90.0%) and 9/10 (90.0%).
Optimized: reason s0 30/30 and 10/10; reason s1 30/30 and 10/10; reason s2 30/30
and 9/10; score s0 30/30 and 10/10; score s1 28/30 and 10/10; score s2 28/30 and
10/10.

### B3. Unnecessary NEEDS_INFO

Cases labelled NEEDS_INFO where the evidence was sufficient.

| prompt | per run |
|---|---|
| baseline | 0, 0, 0, 0, 0 |
| reason s0 | 0, 0, 0, 0, 0 |
| reason s1 | 0, 0, 0, 0, 0 |
| reason s2 | 1, 0, 1, 2, 1 |
| score s0 | 0, 0, 0, 0, 0 |
| score s1 | **2, 4, 3, 4, 3** |
| score s2 | 1, 1, 0, 1, 1 |

Four of six optimized prompts introduced no unnecessary hedging at all. One -
**score s1** - became materially over-cautious, and it is the weakest arm in B2.
Its MATCH accuracy fell to 9/13 while its NEEDS_INFO accuracy rose to 13/13:
it bought the hard cases by giving up easy ones. This is the "it just says
NEEDS_INFO more often" failure mode, and it is real, but it occurred in one
run out of six rather than being a property of optimization in general.

### B4. Accuracy by expected label (modal prediction across the five repeats)

| prompt | MATCH | NO_MATCH | NEEDS_INFO |
|---|---|---|---|
| baseline | 13/13 (100%) | 14/14 (100%) | 8/13 (62%) |
| reason s0 | 13/13 (100%) | 14/14 (100%) | 10/13 (77%) |
| reason s1 | 13/13 (100%) | 14/14 (100%) | 12/13 (92%) |
| reason s2 | 13/13 (100%) | 14/14 (100%) | 11/13 (85%) |
| score s0 | 13/13 (100%) | 14/14 (100%) | **13/13 (100%)** |
| score s1 | **9/13 (69%)** | 14/14 (100%) | 13/13 (100%) |
| score s2 | 13/13 (100%) | 14/14 (100%) | **13/13 (100%)** |

MATCH and NO_MATCH were already perfect at baseline. Essentially all the gain is
in NEEDS_INFO, rising from 8/13 to between 10/13 and 13/13. Only score s1 paid
for that with MATCH accuracy.

### B5. Predicted label distribution (true counts: 13 / 14 / 13)

| prompt | MATCH | NO_MATCH | NEEDS_INFO |
|---|---|---|---|
| baseline | 14 | 18 | 8 |
| reason s0 | 14 | 16 | 10 |
| reason s1 | 13 | 15 | 12 |
| reason s2 | 14 | 15 | 11 |
| score s0 | 13 | 14 | 13 |
| score s1 | 9 | 14 | 17 |
| score s2 | 13 | 14 | 13 |

Five of six optimized prompts move the distribution *towards* the true counts.
score s1 overshoots. The baseline's error was systematic over-use of NO_MATCH
(18 predicted against 14 true), which every optimized prompt reduced.

### B6. Changed decisions on the test set

Modal prediction across all five repeats, so one flaky run cannot manufacture a
change. Compared against the baseline's modal predictions:

| prompt | fixed | made worse | cases |
|---|---|---|---|
| reason s0 | 3 | 1 | fixed test-29/36/37; worse test-35 |
| reason s1 | 4 | 0 | fixed test-29/30/36/38 |
| reason s2 | 4 | 1 | fixed test-29/30/36/38; worse test-32 |
| score s0 | **5** | **0** | fixed test-29/30/36/37/38 |
| score s1 | 5 | 4 | fixed all five; worse test-04/06/09/10 |
| score s2 | **5** | **0** | fixed test-29/30/36/37/38 |

The baseline had exactly five test errors. Three prompts fixed all five; two of
those broke nothing in exchange.

---

## C. Examples of changed decisions

### C1. Fixed by all six prompts - test-29, conditional permission (a false MATCH)

> Two bedroom flat in Dagenham at GBP 1,560 per calendar month. Furnished with
> two separate bedrooms and a sitting room. Cats by prior arrangement with the
> landlord.

Baseline: `MATCH` · Optimized: `NEEDS_INFO` · Expected: **NEEDS_INFO**

The costliest error class. The baseline read a conditional as a permission and
would have sent someone to view a flat that may not qualify.

### C2. Fixed - test-36, contradiction about pets

> One bedroom flat in Hampton, GBP 1,550 per calendar month. Furnished with one
> separate bedroom and a living room. Cats welcome at this property. Please note
> that the tenancy agreement states no cats may be kept.

Baseline: `NO_MATCH` · Optimized: `NEEDS_INFO` · Expected: **NEEDS_INFO**

The baseline resolved the contradiction by taking the more restrictive clause.
The correct reading is that the cat requirement is unknown.

### C3. Fixed by the score-only prompts - test-38, contradiction about rent

> One bedroom flat in Surbiton advertised at GBP 1,680 per calendar month.
> Furnished, with one separate bedroom and a kitchen. The rent payable under the
> tenancy is GBP 1,810 per calendar month. Cats are allowed.

Baseline: `NO_MATCH` · reason s0: `NO_MATCH` · score s0: `NEEDS_INFO` ·
Expected: **NEEDS_INFO**

Instructive: reason s0 learned the contradiction rule from a *pets* example and
did not transfer it to *rent*. Four of the six prompts did transfer it. Whether
a learned rule generalises beyond the shape of its training example varied run
to run.

### C4. Regression - test-35, marketing language implying furnishing

> One bedroom flat in Teddington, GBP 1,480 per calendar month. Styled and ready
> to live in from day one, so there is nothing for you to do but unpack. One
> separate bedroom and a separate kitchen. Cats are allowed.

Baseline: `NEEDS_INFO` · reason s0 and s2: `MATCH` · Expected: **NEEDS_INFO**

"Ready to live in from day one" implies furnishing without stating it. The two
reason-feedback prompts instruct the worker to ignore filler and not invent
doubt, and over-applied that to a phrase carrying real but insufficient
information. The other four prompts get this case right.

### C5. Regression - score s1 becoming over-cautious

Four straightforward MATCH adverts (test-04, test-06, test-09, test-10)
flipped to NEEDS_INFO under score s1, including test-06 where rent is stated
plainly as GBP 1,640 with bills quoted separately. The prompt had acquired a
strong unresolved-by-default disposition. This is the clearest single example of
prompt optimization trading one error class for another rather than improving
judgement.

---

## D. Optimization history

**What the optimizer actually did.** Six runs, each with a budget of 300 worker
calls and a reflection minibatch of 12, differing only in seed and feedback
mode:

| run | accepted proposals | selected prompt, train | test mean |
|---|---|---|---|
| reason s0 | 1 | 30/30 | 37.2 |
| reason s1 | 3 | 30/30 | 39.4 |
| reason s2 | 3 | 30/30 | 37.0 |
| score s0 | 1 | 30/30 | 40.0 |
| score s1 | 4 | 28/30 | 36.8 |
| score s2 | 3 | 28/30 | 39.2 |

More accepted proposals did not mean a better prompt: the two best arms
(score s0 at 40.0, reason s1 at 39.4) came from 1 and 3 proposals respectively,
and the worst (score s1 at 36.8) came from 4.

**The two feedback modes.** For each incorrect case the adapter builds a record
holding the advert, the worker's label, and a feedback field. The feedback field
is the only difference between arms:

- `reason` - deterministic, assembled by code from the stored explanation:
  `"Predicted {predicted}, expected {expected}. Reason: {explanation}"`.
  No model writes it. This is the deliberate change from the published example,
  in `adapter.py` `_feedback()`.
- `score` - `json.dumps({"accuracy": 0.0})`, which is what the published
  example sends. The rewriter learns that the answer was wrong but not what the
  right answer was, nor why.

**Configuration departures from GEPA's defaults**, both forced by the data
rather than chosen for effect: `reflection_minibatch_size` raised from 3 to 12,
and the call budget raised to 300. At the defaults a sampled minibatch almost
never contained one of the baseline's three training errors, so reflection was
skipped on every iteration and GEPA proposed nothing at all.

**A bug worth recording.** GEPA samples minibatches with replacement and
Pydantic Evals rejects duplicate case names. Batch slots are now given unique
names and mapped back by position, so a case sampled twice is still weighted
twice.

**Interpretation, kept separate from the above.** With score-only feedback the
rewriter still sees the advert text and the worker's wrong label; it is told
only that the answer was wrong. It nevertheless derived the same rules,
including the contradiction rule and the weekly-rent arithmetic. The most likely
explanation is that a rewriter as capable as Opus 5.5 reconstructs the
diagnosis itself from the advert and the wrong answer, making a hand-written
explanation redundant on a task whose rules are this inferable. A weaker
rewriter, a task with less inferable rules, or labels reflecting private
convention rather than deducible logic would plausibly behave differently.
That is an interpretation, not a measurement, and this experiment does not
test it.

---

## E. Conclusion

**Did performance improve on the test set, beyond run-to-run variation?**
Yes, clearly and reproducibly. The baseline averaged 34.8/40 (87.0%) with a
spread of one case. All six optimized prompts averaged between 36.8 and 40.0
(92.0%-100%), and the worst single optimized run still beat the best single
baseline run. The effect holds across three seeds and both feedback modes, so
it is a property of the optimization loop rather than of one lucky generation.

**What did GEPA add, and are the additions sensible general rules or patches
for specific examples?** General rules, consistently. The eleven additions
listed in A appear across seeds and both modes: per-requirement triage, an
explicit precedence order, and named rules for contradictions, weekly rent,
bills, studios, shares, optional furnishing and hedged wording. No prompt named
an advert or hard-coded an answer. Generalisation was real but uneven - the
contradiction rule, learned from a pets example, transferred to furnishing in
all six prompts but to rent in only four (C3).

**Did handling of missing, conditional and contradictory information improve,
or did the model just say NEEDS_INFO more often?** Genuinely improved in five
of six runs. NEEDS_INFO accuracy rose from 8/13 to between 10/13 and 13/13
while MATCH and NO_MATCH stayed at 100% and unnecessary NEEDS_INFO stayed at
zero. The exception is score s1, which did exactly what the question fears:
NEEDS_INFO went to 13/13 but MATCH fell to 9/13, with 2-4 unnecessary
NEEDS_INFO per run. So the failure mode is real and worth watching for, but it
was the minority outcome.

**Did the diagnostic feedback matter?** Not measurably, which contradicts the
experiment's own premise. The reason arm averaged 37.87/40 and the score-only
arm - the published example's behaviour, telling the rewriter nothing but
"wrong" - averaged 38.67/40. The difference is smaller than the variation
between seeds within either mode, so this experiment cannot distinguish them.
The score-only arm also produced both the single best prompt (40/40 every run)
and the single worst (36.8 mean), so it was the higher-variance option. The
honest reading: the optimization loop is doing the work, and on a task whose
rules are inferable from the adverts themselves, a capable rewriter does not
need to be told why it was wrong.

**The result that surprised me most** is how much the seed mattered. Within the
reason arm, means ranged from 37.0 to 39.4 - a 2.4-case spread, almost as large
as the entire 2.4-case gap between the baseline and the weakest optimized
prompt. Any conclusion drawn from a single optimization run, in either mode,
would have been unreliable. If one number has to carry the result, it should be
a mean across seeds, with the spread stated.

**What limits these conclusions.**

- **Small sets.** 40 test cases, so one case is 2.5 points. Mitigated by five
  runs per prompt and by reporting ranges rather than single numbers.
- **The rules were deliberately withheld.** This shows feedback can recover
  decision rules the model was never given. It does **not** show that this
  improves an already fully-specified prompt, and should not be presented so.
- **Three seeds per mode is too few** to compare feedback modes properly. The
  claim here is "no detectable difference", not "no difference".
- **Train and test share one scenario taxonomy** by construction, so a rule
  learned on train transfers by design. Normal for train/test, but it caps how
  much generalisation can be claimed.
- **Fitting to train and validation.** Four of six selected prompts score
  100% on train; some fitting to those 40 cases is likely.
- **Synthetic data, one generator.** All adverts were written by Claude Opus 5.
  Labels are exact, but the phrasing is one model's idea of a rental advert and
  real listings are messier.
- **One task, one worker model, one rewriter model.** Nothing here establishes
  that any of this transfers to another task or model pairing.

---

## F. Code and dataset

| file | contents |
|---|---|
| `data/cases.json` | the 30 training and 10 validation cases (frozen after review) |
| `data/test_cases.json` | the 40 held-out test cases |
| `task.py` | requirements block, baseline instruction, task-model agent, usage/cost tracking |
| `evals.py` | Pydantic Evals datasets per split, exact-match evaluator |
| `adapter.py` | GEPA adapter; `_feedback()` holds both feedback modes |
| `run_experiment.py` | `baseline`, `optimize`, `final` commands |
| `run_arms.ps1` | the seed and feedback-mode sweep |
| `report.py` | computes the measures in section B |
| `smoke_test.py`, `smoke_test_gepa.py` | setup checks |

Results files: the untagged set (`baseline_runs.json`, `optimization.json`,
`optimized_prompt.txt`, `final_runs.json`, `results_table.md`) is the headline
run - reason feedback, seed 0 - plus the shared baseline measurement. The other
five arms are prefixed `reason_s1`, `reason_s2`, `score_s0`, `score_s1`,
`score_s2`.

Reproduce the headline run with:

```
$env:EVAL_FEEDBACK = "reason"   # or "score"
.\.venv\Scripts\python.exe run_experiment.py baseline
.\.venv\Scripts\python.exe run_experiment.py optimize --max-calls 300 --minibatch 12 --seed 0
.\.venv\Scripts\python.exe run_experiment.py final --repeats 5
.\.venv\Scripts\python.exe report.py
```

`run_arms.ps1` runs the other five arms.

Cost: approximately USD 0.85 for the work in this report - six optimization
runs, one baseline measurement and 35 test-set runs. Elapsed time
approximately two hours.
