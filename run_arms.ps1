# Runs the five comparison arms.
#
# The headline run - reason feedback, seed 0 - is produced by run_experiment.py
# directly with no tag, writing results/baseline_runs.json, optimization.json,
# optimized_prompt.txt and final_runs.json. This script covers the rest:
#
#   reason  seeds 1,2   -> optimizer-run variance
#   score   seeds 0,1,2 -> the published example's feedback (scores dict only),
#                          the control for whether the REASON is what matters
#
# The baseline is skipped in the final runs: it does not depend on the arm and
# was already measured five times in results/final_runs.json.

$env:PYDANTIC_AI_NO_BANNER = 1

$arms = @(
    @{ fb = "reason"; seed = 1 },
    @{ fb = "reason"; seed = 2 },
    @{ fb = "score";  seed = 0 },
    @{ fb = "score";  seed = 1 },
    @{ fb = "score";  seed = 2 }
)

foreach ($a in $arms) {
    $tag = "$($a.fb)_s$($a.seed)"
    $env:EVAL_FEEDBACK = $a.fb
    $env:EVAL_TAG = $tag
    Write-Output ""
    Write-Output "================ $tag ================"

    .\.venv\Scripts\python.exe run_experiment.py optimize `
        --max-calls 300 --minibatch 12 --seed $a.seed 2>&1 |
        Select-String -Pattern 'proposals made|task model usage|proposer usage' |
        ForEach-Object { $_.Line.Trim() }

    .\.venv\Scripts\python.exe run_experiment.py final `
        --repeats 5 --skip-baseline 2>&1 |
        Select-String -Pattern 'optimized' |
        ForEach-Object { $_.Line.Trim() }
}

Write-Output ""
Write-Output "all arms complete"
