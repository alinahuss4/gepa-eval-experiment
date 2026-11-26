# Results

## B0. Test-set accuracy across repeats

- **baseline**: [35, 34, 35, 35, 35] out of 40 -> mean 34.8/40 (87.0%), range 34-35
- **optimized**: [38, 37, 37, 37, 37] out of 40 -> mean 37.2/40 (93.0%), range 37-38

- gap in means: **2.4 cases (6.0 pp)**
- within-prompt spread: baseline 1 case(s), optimized 1 case(s)
- ranges overlap: **no**

## B1. False MATCH (reported first: the costliest error)

| run | false MATCH | cases |
|---|---|---|
| baseline train | 0/30 | - |
| baseline val | 0/10 | - |
| optimized train | 0/30 | - |
| optimized val | 0/10 | - |
| baseline test run 1 | 1/40 | test-29 (exp NEEDS_INFO) |
| baseline test run 2 | 2/40 | test-29 (exp NEEDS_INFO), test-35 (exp NEEDS_INFO) |
| baseline test run 3 | 1/40 | test-29 (exp NEEDS_INFO) |
| baseline test run 4 | 1/40 | test-29 (exp NEEDS_INFO) |
| baseline test run 5 | 1/40 | test-29 (exp NEEDS_INFO) |
| optimized test run 1 | 1/40 | test-35 (exp NEEDS_INFO) |
| optimized test run 2 | 1/40 | test-35 (exp NEEDS_INFO) |
| optimized test run 3 | 1/40 | test-35 (exp NEEDS_INFO) |
| optimized test run 4 | 1/40 | test-35 (exp NEEDS_INFO) |
| optimized test run 5 | 1/40 | test-35 (exp NEEDS_INFO) |

## B2. Accuracy, every run

| run | accuracy |
|---|---|
| baseline train | 27/30 (90.0%) |
| baseline val | 9/10 (90.0%) |
| optimized train | 30/30 (100.0%) |
| optimized val | 10/10 (100.0%) |
| baseline test run 1 | 35/40 (87.5%) |
| baseline test run 2 | 34/40 (85.0%) |
| baseline test run 3 | 35/40 (87.5%) |
| baseline test run 4 | 35/40 (87.5%) |
| baseline test run 5 | 35/40 (87.5%) |
| optimized test run 1 | 38/40 (95.0%) |
| optimized test run 2 | 37/40 (92.5%) |
| optimized test run 3 | 37/40 (92.5%) |
| optimized test run 4 | 37/40 (92.5%) |
| optimized test run 5 | 37/40 (92.5%) |

## B3. Unnecessary NEEDS_INFO

| run | count | cases |
|---|---|---|
| baseline train | 0/30 | - |
| baseline val | 0/10 | - |
| optimized train | 0/30 | - |
| optimized val | 0/10 | - |
| baseline test run 1 | 0/40 | - |
| baseline test run 2 | 0/40 | - |
| baseline test run 3 | 0/40 | - |
| baseline test run 4 | 0/40 | - |
| baseline test run 5 | 0/40 | - |
| optimized test run 1 | 0/40 | - |
| optimized test run 2 | 0/40 | - |
| optimized test run 3 | 0/40 | - |
| optimized test run 4 | 0/40 | - |
| optimized test run 5 | 0/40 | - |

## B4. Accuracy by expected label

| run | MATCH | NO_MATCH | NEEDS_INFO |
|---|---|---|---|
| baseline train | 9/10 (90.0%) | 10/10 (100.0%) | 8/10 (80.0%) |
| baseline val | 3/3 (100.0%) | 3/3 (100.0%) | 3/4 (75.0%) |
| optimized train | 10/10 (100.0%) | 10/10 (100.0%) | 10/10 (100.0%) |
| optimized val | 3/3 (100.0%) | 3/3 (100.0%) | 4/4 (100.0%) |
| baseline test run 1 | 13/13 (100.0%) | 14/14 (100.0%) | 8/13 (61.5%) |
| baseline test run 2 | 13/13 (100.0%) | 14/14 (100.0%) | 7/13 (53.8%) |
| baseline test run 3 | 13/13 (100.0%) | 14/14 (100.0%) | 8/13 (61.5%) |
| baseline test run 4 | 13/13 (100.0%) | 14/14 (100.0%) | 8/13 (61.5%) |
| baseline test run 5 | 13/13 (100.0%) | 14/14 (100.0%) | 8/13 (61.5%) |
| optimized test run 1 | 13/13 (100.0%) | 14/14 (100.0%) | 11/13 (84.6%) |
| optimized test run 2 | 13/13 (100.0%) | 14/14 (100.0%) | 10/13 (76.9%) |
| optimized test run 3 | 13/13 (100.0%) | 14/14 (100.0%) | 10/13 (76.9%) |
| optimized test run 4 | 13/13 (100.0%) | 14/14 (100.0%) | 10/13 (76.9%) |
| optimized test run 5 | 13/13 (100.0%) | 14/14 (100.0%) | 10/13 (76.9%) |

## B5. Predicted label distribution (is it just saying NEEDS_INFO more?)

| run | MATCH | NO_MATCH | NEEDS_INFO |
|---|---|---|---|
| baseline train | 9 | 13 | 8 |
| baseline val | 3 | 4 | 3 |
| optimized train | 10 | 10 | 10 |
| optimized val | 3 | 3 | 4 |
| baseline test run 1 | 14 | 18 | 8 |
| baseline test run 2 | 15 | 18 | 7 |
| baseline test run 3 | 14 | 18 | 8 |
| baseline test run 4 | 14 | 18 | 8 |
| baseline test run 5 | 14 | 18 | 8 |
| optimized test run 1 | 14 | 15 | 11 |
| optimized test run 2 | 14 | 16 | 10 |
| optimized test run 3 | 14 | 16 | 10 |
| optimized test run 4 | 14 | 16 | 10 |
| optimized test run 5 | 14 | 16 | 10 |

## B6. Changed decisions on the test set

Modal prediction across all repeats, so a single flaky run cannot manufacture a change.

- fixed by the optimized prompt: **3**
  - test-29: MATCH -> NEEDS_INFO (expected NEEDS_INFO)
  - test-36: NO_MATCH -> NEEDS_INFO (expected NEEDS_INFO)
  - test-37: NO_MATCH -> NEEDS_INFO (expected NEEDS_INFO)
- made worse: **1**
  - test-35: NEEDS_INFO -> MATCH (expected NEEDS_INFO)
- changed but still wrong: **0**

## B7. Remaining errors under the optimized prompt

- optimized train: none
- optimized val: none
- optimized test run 1: test-35 (MATCH vs NEEDS_INFO), test-38 (NO_MATCH vs NEEDS_INFO)
- optimized test run 2: test-30 (NO_MATCH vs NEEDS_INFO), test-35 (MATCH vs NEEDS_INFO), test-38 (NO_MATCH vs NEEDS_INFO)
- optimized test run 3: test-30 (NO_MATCH vs NEEDS_INFO), test-35 (MATCH vs NEEDS_INFO), test-38 (NO_MATCH vs NEEDS_INFO)
- optimized test run 4: test-30 (NO_MATCH vs NEEDS_INFO), test-35 (MATCH vs NEEDS_INFO), test-38 (NO_MATCH vs NEEDS_INFO)
- optimized test run 5: test-30 (NO_MATCH vs NEEDS_INFO), test-35 (MATCH vs NEEDS_INFO), test-38 (NO_MATCH vs NEEDS_INFO)
