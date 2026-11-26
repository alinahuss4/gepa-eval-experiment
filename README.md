# Can evaluation feedback improve an LLM's judgement?

An evaluation tells you how good a system is. It does not make it any better.

**This is a small experiment in whether the failures from an evaluation can be
fed back in automatically, so the system improves itself** — using
[GEPA](https://github.com/gepa-ai/gepa) for the optimisation, with
[Pydantic AI](https://ai.pydantic.dev) and
[Pydantic Evals](https://ai.pydantic.dev/evals/).

It is exploratory, not a benchmark. The sets are small, the data is synthetic,
and the write-up reports a null result and a regression alongside the headline.

---

## The result

A classifier labels rental adverts `MATCH` / `NO_MATCH` / `NEEDS_INFO` against
four fixed requirements. GEPA was given only its training-set failures and
allowed to rewrite its instruction — nothing else changed, and no model weights
were touched.

| instruction | test accuracy, 5 runs of 40 | average |
|---|---|---|
| starting instruction | 35, 34, 35, 35, 35 | **34.8 (87.0%)** |
| best optimised instruction | 40, 40, 40, 40, 40 | **40.0 (100%)** |

Six optimisation runs were done in total (three random seeds × two feedback
designs). **All six beat the starting instruction**, and the worst single run of
any optimised instruction still beat the best single run of the baseline.

Three findings, in the order that matters:

1. **It worked, and it reproduces** across seeds and both feedback designs.
2. **Hand-written explanations of each failure made no measurable difference.**
   That was the premise of the experiment. A control arm told the rewriting
   model only `{"accuracy": 0.0}` — "this was wrong", no reason — and did just
   as well. A capable enough rewriter appears to infer the reason itself.
3. **The random seed mattered more than the feedback design.** Changing the
   design moved the result by 0.8 of a case; changing only the seed moved it by
   up to 2.4. Any single-run conclusion here would have been unreliable.

Total cost: about **$0.85**.

---

## Read in this order

| file | what it is |
|---|---|
| [`summary.md`](summary.md) | **start here.** The ten-minute version: question, task, how the loop works, results, findings |
| [`explanation.md`](explanation.md) | end-to-end walkthrough in plain language, including what every file does |
| [`results/REPORT.md`](results/REPORT.md) | the formal write-up: prompts, full results tables, changed decisions, limitations |
| [`results/TECHNICAL_WALKTHROUGH.md`](results/TECHNICAL_WALKTHROUGH.md) | exactly what was sent at each layer, with real payloads from the saved runs |
| [`DECISIONS.md`](DECISIONS.md) | why things were done this way, including the choices easy to undo by accident |

---

## How it fits together

```
GEPA                    decides which instruction text to try next
 └─ adapter.py          translates between GEPA and Pydantic Evals
     └─ Pydantic Evals  runs the classifier over N adverts and marks each 1 or 0
         └─ Pydantic AI makes the Anthropic API call per advert
```

Two models, doing different jobs:

- **task model** — `claude-haiku-5-5`. Reads adverts, returns labels. The thing
  being tested. Only ever sees advert text, never an answer.
- **proposer model** — `claude-opus-5-5`. Never labels an advert. Reads the
  failures and rewrites the task model's instruction.

GEPA changes no weights. The only thing that varies across the whole experiment
is one block of instruction text.

---

## Running it

Requires Python 3.12 and an Anthropic API key.

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
# .venv/bin/python -m pip install -r requirements.txt      # macOS / Linux

cp .env.example .env     # then put your key in it
```

Check the setup for a fraction of a penny:

```bash
.venv/Scripts/python smoke_test.py        # 2 adverts, 1 call each
.venv/Scripts/python smoke_test_gepa.py   # 3 adverts, exercises the whole loop
```

Then the experiment:

```bash
.venv/Scripts/python run_experiment.py baseline
.venv/Scripts/python run_experiment.py optimize --max-calls 300 --minibatch 12 --seed 0
.venv/Scripts/python run_experiment.py final --repeats 5
.venv/Scripts/python report.py
```

`EVAL_FEEDBACK=score` switches to the control arm (score-only feedback).
`EVAL_TAG=<name>` prefixes the output filenames so runs don't overwrite each
other. `run_arms.ps1` reproduces the other five arms.

A full optimisation run is about 300 calls to `claude-haiku-5-5` and a handful
to `claude-opus-5-5` — roughly 10 US cents.

---

## Layout

```
task.py              the requirements, the baseline instruction, the task model
evals.py             Pydantic Evals datasets per split, and the 1/0 marker
adapter.py           the GEPA adapter; _feedback() holds both feedback designs
run_experiment.py    baseline / optimize / final commands
report.py            computes every figure in the write-ups
run_arms.ps1         the seed x feedback-design sweep
smoke_test*.py       setup checks

data/cases.json      30 training + 10 validation adverts
data/test_cases.json 40 held-out test adverts

results/             per-run records: baselines, optimisation traces,
                     the prompts GEPA produced, and every final run
```

The untagged results files are the headline run (reason feedback, seed 0) plus
the shared baseline. The other arms are prefixed `reason_s1`, `reason_s2`,
`score_s0`, `score_s1`, `score_s2`.

All 80 adverts are fictional and hand-written. No real listings, no scraping.

---

## A note on the data

The task model is given the four requirements but **not** told what the three
labels mean, how to convert a weekly rent, that bills don't count towards rent,
or what to do when an advert contradicts itself. Those rules were withheld on
purpose: they are what the experiment tests whether feedback can teach.

That is also the main limit on what this shows. It demonstrates that feedback
can **recover rules the model was never given**. It does not show that feedback
improves an instruction that already contains them.
