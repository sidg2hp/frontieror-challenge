# FrontierOR practice coverage and prize readiness

## What is in place

- Main Track registration is confirmed. All eight problem bundles, 12 public cases and eight organizer checkers are available locally. Development inference and solver runs use the laptop and free software. [Competition and schedule](https://frontieror-challenge.com/)
- The local workflow normalizes an instance into typed solver inputs, generates a solver and any helper functions, checks its witness, and runs the organizer checker outside the solver sandbox. It records source hashes, model responses, every reported objective and resource use. The local sandbox runs without network access. [Main Track environment](https://frontieror-challenge.com/docs/main/submission-format)
- The first three-family pilot passed seven out of seven checks. The first eight-family replay ran all 12 official cases, with 11 passes, plus three passing synthetic siblings. The shuttle family was held out while developing the rest of the workflow. Its frozen first pass failed on a CP-SAT API call. A subsequent feasibility-only dispatch recipe passed. The local logs are `20261228-185235-replay` and `20261228-112227-schema` under `.local/runs/`.
- The next replay passed all 12 official cases and all three synthetic siblings. Dial-a-ride used a penalized construction search, with every pickup and drop-off still required by the schema adapter and independent checker. The local replay produced a 62,815-byte Main Track ZIP. Neither the official container nor the upload flow has been exercised. The complete baseline replay is `.local/runs/20261228-185622-replay/summary.json`.
- The local environment now includes OR-Tools 9.15.6755 from the open-source package. The other solver dependencies and both inference models remain local. A clean setup can install the pinned wheel with `uv pip install --python .venv/bin/python ortools==9.15.6755`.

## Baseline objectives

All values below are from organizer checkers run on the laptop. The reference column uses the pinned audited benchmark only when its input matches the portal case. The inventory value is an independently checked two-day exact reference. A published benchmark incumbent can differ from an optimum or the organizer's private scoring reference. [Audited public data](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

| Official practice case | Direction | First full replay | Local reference |
|---|---|---:|---:|
| Perishable inventory | Min | 129 | 87 |
| Orienteering, tiny | Max | 287 | 287 |
| Orienteering, large | Max | 14,160 | 17,388 |
| Multicommodity flow | Min | 64 | 64 |
| Airline crew partitioning | Min | 16 | 16 |
| Facility location, tiny | Min | 84,141.98 | 74,706.09 |
| Facility location, large | Min | 72,133.49 | 63,727.53 |
| Divisible pickup and delivery, tiny | Min | 948 | 948 |
| Divisible pickup and delivery, large | Min | 17,662 | 13,986 |
| Dial-a-ride, tiny | Min | No assignment | 313.18494 |
| Dial-a-ride, large | Min | 243.79843 | 243.75044 |
| Last-mile shuttle, holdout | Min | 24 after coverage repair | — |

## Selected improvements

| Case | Feasible baseline | Improved objective | Local reference |
|---|---:|---:|---:|
| Official inventory | 129 | 87 | 87 |
| Synthetic inventory | 130 | 116 | 96 |
| Large divisible pickup and delivery | 17,662 | 14,535 | 13,986 |
| Tiny divisible pickup and delivery | 948 | 948 | 948 |

Inventory improved through a search over express orders. The model generated the FIFO pricing and policy search separately. For divisible pickup and delivery, it packed delivery and pickup stops separately, then matched groups with a linear assignment while preserving every stop. The large route improved 17.7% and ended 3.9% above the benchmark incumbent. The synthetic inventory gap still needs mixed regular and express ordering.

The selected replay passed 12 official and three synthetic cases in 40.763 seconds. Most of that time was spent on the two dial-a-ride instances at about 18.16 seconds each. The largest observed solver process used about 76 MiB RSS. The 67,425-byte archive has 24 entries, exactly `solve.py`, `solver.py` and `practice_schema.py` for each problem. The source hashes and ZIP integrity agree with the checked replay. Evidence is in `.local/runs/20261228-190417-replay/`. These timings use the laptop sandbox and the practice time limit.

The selected solver manifest is `.local/practice/practice-solvers.json`. To replay it and produce a fresh archive from the same validated code and entry point, run the following from the project directory.

```bash
.venv/bin/python -m unittest -v test_practice_schema
.venv/bin/python run_practice.py --mode replay --official \
  --solver-manifest .local/practice/practice-solvers.json --archive
```

## Run the unattended workflow on an unseen problem

Put the problem manifest, instance files and a trusted checker in one local directory. The manifest contains `slug`, `statement`, `direction` (`minimize` or `maximize`), `instance_schema`, `solution_schema`, and `checker` (a relative Python path). Use JSON Schema Draft 2020-12, or set `schema_dialect` to `annotated` for the portal's annotated examples. Set `time_limit_s` to the per-case limit when it differs from 60 seconds. Provide `development` and `holdout` lists of objects with an `id`, an `instance` path, and an optional numeric `reference`. Reserve cases before generation and keep them out of the statement and development files.

The checker runs on the host with `--instance_path`, `--solution_path` and `--result_path`. It writes a JSON report with a boolean `feasible`, a `violations` list on failure, and preferably a `computed_objective_value` on success. Use an organizer checker or an independently verified local checker. Treat the loose annotated schema as a type check and use the checker to enforce dimensions and optimization constraints.

```bash
uv pip install --python .venv/bin/python jsonschema==4.26.0
bash run_local_trial.sh .local/models/qwen2.5-coder-7b-instruct-q4_k_m.gguf \
  --bundle .local/practice/unseen/bottleneck-synthetic/problem.json \
  --attempts 3 --tokens 1200
```

The runner chooses a generic recipe from the statement, generates locally, and sends only development excerpts and diagnostics into the repair loop. It ranks tried candidates by feasible development coverage, then objective and runtime. It saves the selected source and its SHA-256 before it reads a held-out instance. Each run records the prompts, responses, witness checks, and resources under `.local/runs/`. A bundle whose selected solver passes all supplied cases gets its own candidate ZIP. A failed holdout remains in the report and does not trigger another generation.

The synthetic bottleneck assignment passed its development case and both held-out feasibility checks. The holdout costs were 81 and 96 against exact references of 20 and 35. The public quadratic knapsack and balanced graph bisection each failed the development and holdout feasibility checks. A repeat with three attempts per family and a 10-second per-case limit reproduced those failures. Its development errors included a list indexed by a NumPy mask, overweight selections and a broken subset-sum backtrack. The synthetic run is `.local/runs/20261229-000702-unseen-a6d4ii35/`. The public repeat is `.local/runs/20261229-000804-unseen-mk2649ge/`.

## Orienteering and facility location follow-up

| Case | Direction | Previous | Selected | Local reference |
|---|---|---:|---:|---:|
| Orienteering, official large | Max | 14,160 | 14,916 | 17,388 |
| Orienteering, official tiny | Max | 287 | 287 | 287 |
| Orienteering, reserved large | Max | 7,574 | 8,419 | 9,528 |
| Facility location, official large | Min | 72,133.49 | 64,623.87 | 63,727.53 |
| Facility location, official tiny | Min | 84,141.98 | 74,954.38 | 74,706.09 |
| Facility location, reserved large | Min | 69,049.21 | 54,428.75 | 54,529.76 |

The orienteering solver removes groups of stops from its best route, shortens the route, and reinserts feasible stops. The facility solver preserves the greedy feasible allocation, solves transportation recourse with SciPy HiGHS for every demand scenario, and drops unused facilities. Both retain a feasible incumbent during improvement. The reserved large instances were opened after the comparison script saved the chosen source and hash. Both families improved on those instances, and the published reference for facility location is a benchmark incumbent. [Pinned benchmark data](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

The comparison reports are `.local/runs/20261229-000717-comparison-z44n1b7d/summary.json` and `.local/runs/20261229-000800-comparison-qq14iamp/summary.json`. The original manifest remains available for reproducing the previous results. The promoted manifest `.local/practice/transfer-tuned-solvers.json` replays the two frozen solver copies.

The full replay passed all 12 official cases and all three synthetic siblings in 52.522 seconds. Against the previous replay, three objectives improved and the other 12 matched. Large orienteering took 3.525 seconds versus 1.168 previously. Large facility location took 9.042 seconds versus 0.617 previously. The highest observed solver memory was 125 MiB RSS. The 69,648-byte archive has the expected 24 files and matches the checked solver, schema and entry-point sources. The replay report and ZIP are in `.local/runs/20261229-000836-replay/`.

```bash
.venv/bin/python -m unittest -v test_practice_schema test_unseen
.venv/bin/python run_practice.py --mode replay --official \
  --solver-manifest .local/practice/transfer-tuned-solvers.json --archive
```

## Work required for a prize attempt

1. **Retain feasible incumbents under new conditions.** Every problem needs a checked feasible solution before improvement starts. Both public dial-a-ride cases now pass. Its initial search still needs a broader test on tight schedules and the shorter time class. Return the strongest completed incumbent and exit before the deadline. The judge awards zero for rejected and timed-out cases. [Scoring](https://frontieror-challenge.com/docs/main/scoring)
2. **Improve the largest remaining measured gaps.** Large orienteering still earns 14,916 against a reference of 17,388. Large facility location is 1.4% above its official-case reference and the recourse pass takes more time. Measure additional route neighborhoods and trade the marginal objective gain against judge time. Keep testing mixed inventory decisions and divisible route construction with new cases.
3. **Improve cold feasibility and objective quality.** The unattended schema, generation, checking and selection path is in place. Extend coverage with multiple development sizes per family, reusable validated solver primitives and new external holdouts. Testing problems are excluded from Stage 1. Organizers expect 20–40% of the qualification problems to be outside the public collection. [Contest FAQ](https://frontieror-challenge.com/faq)
4. **Rehearse packaging and the judge contract.** Check a full archive under the official image's dependency versions, the three time classes and the 2 vCPU / 4 GB limits. Add an offline archive smoke test and a preflight for the official entry point. Try a portal practice submission only with authorization and before 30 December at 10:29 am IST. Qualification starts 4 January at 10:30 am IST. [Submission format](https://frontieror-challenge.com/docs/main/submission-format) · [Schedule](https://frontieror-challenge.com/)
5. **Build a weekly qualification workflow.** Process all ten problems in each round, submit an early complete archive, and use the scored feedback to decide which objective improvements are worth a subsequent slot. Track both private-instance score and runtime share across all four rounds. Finalists need a repeatable autonomous workflow on new final problems and the framework source. Stage 1 allows edits to generated algorithms, and Stage 2 requires autonomy. The detailed final rules are due 1 February. [Contest FAQ](https://frontieror-challenge.com/faq)

The laptop can generate and run the practice solvers. The strongest objection to treating the current result as prize-ready is the dependence on problem-specific tuning. Consistent feasible coverage on unseen families, within the actual judge budgets and with objectives close to strong references, would change that assessment. No submission or leaderboard score is recorded.
