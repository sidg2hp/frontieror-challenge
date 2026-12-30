# FrontierOR practice coverage and prize readiness

## What is in place

- Main Track registration is confirmed. All eight problem bundles, 12 public cases and eight organizer checkers are available locally. Development inference and solver runs use the laptop and free software. [Competition and schedule](https://frontieror-challenge.com/)
- The local workflow normalizes an instance into typed solver inputs, generates a solver and any helper functions, checks its witness, and runs the organizer checker outside the solver sandbox. It records source hashes, model responses, every reported objective and resource use. The local sandbox runs without network access. [Main Track environment](https://frontieror-challenge.com/docs/main/submission-format)
- The first three-family pilot passed seven out of seven checks. The first eight-family replay ran all 12 official cases, with 11 passes, plus three passing synthetic siblings. The shuttle family was held out while developing the rest of the workflow. Its frozen first pass failed on a CP-SAT API call. A subsequent feasibility-only dispatch recipe passed. The local logs are `20261228-185235-replay` and `20261228-112227-schema` under `.local/runs/`.
- The next replay passed all 12 official cases and all three synthetic siblings. Dial-a-ride used a penalized construction search, with every pickup and drop-off still required by the schema adapter and independent checker. The local replay produced a 62,815-byte Main Track ZIP. The complete baseline replay is `.local/runs/20261228-185622-replay/summary.json`.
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

The runner chooses a generic recipe from the statement, generates locally, and sends only development excerpts and diagnostics into the repair loop. For a recognized formulation, the model can generate a small schema binding for a reusable feasibility routine. The runner bundles that routine with the generated source. It ranks tried candidates by feasible development coverage, then objective and runtime. It saves the selected source and its SHA-256 before it reads a held-out instance. Each run records the prompts, responses, witness checks, and resources under `.local/runs/`. A bundle whose selected solver passes all supplied cases gets its own candidate ZIP. A failed holdout remains in the report and does not trigger another generation.

The initial synthetic bottleneck assignment passed its development case and both held-out feasibility checks. The holdout costs were 81 and 96 against exact references of 20 and 35. The initial public quadratic knapsack and balanced graph bisection each failed their development and holdout feasibility checks. A repeat with three attempts per family and a 10-second per-case limit reproduced those failures. Its development errors included a list indexed by a NumPy mask, overweight selections and a broken subset-sum backtrack. The synthetic run is `.local/runs/20261229-000702-unseen-a6d4ii35/`. The public repeat is `.local/runs/20261229-000804-unseen-mk2649ge/`.

### Feasibility repairs and transfer tests

The quadratic knapsack now tracks remaining capacity as it inserts items. The bisection routine finds a reachable group weight within both capacity bounds and reconstructs the split. The first frozen bindings passed both development and reserved cases. With those repairs frozen, the fresh Brandão bin-packing trial failed on a SciPy bounds call. A reusable best-fit decreasing routine then passed it. The fresh Delorme trial exposed a recipe selection miss on the hyphenated bin-packing name. After recognizing that name, the existing packing routine passed both families, including one newly reserved large case each. Each retry saw development data only.

| Public problem | Direction | Selected attempt | Held-out objective | Published reference |
|---|---|---:|---:|---:|
| Caprara quadratic knapsack | Max | 1 | 483,228 | 483,417 |
| Armbruster balanced bisection | Min | 1 | 93,983 | 9,245 |
| Brandão bin packing | Min | 2 | 51 and 51 | 44 and 51 |
| Delorme bin packing | Min | 1 | 146 and 168 | 135 and 167 |

The final laptop rerun passed four development cases and six reserved cases, each with a 10-second wall limit. The two original repairs are in `.local/runs/20261229-001945-unseen-nlgvwu4g/`. The cold bin-packing trials are in `.local/runs/20261229-002045-unseen-6xfna8b1/` and `.local/runs/20261229-095629-unseen-zf04r0p6/`. The final rerun is in `.local/runs/20261229-095822-unseen-7c17wazd/`. [Pinned benchmark data](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

### Bisection quality

The runner now packages a weighted bisection constructor and its improvement routines with the generated schema binding. The original feasible split is the starting incumbent. Graph traversal and spectral orderings guide new splits, and equal-weight exchanges improve the cut without changing the group loads. The weight reconstruction stores checkpoints so memory grows more slowly than saving a bitset for every node.

| Public Armbruster case | Role | Feasibility baseline | Improved cut | Published reference |
|---|---|---:|---:|---:|
| Tiny | Development | 121 | 59 | 58 |
| Large 1 | Development | 56,592 | 34,520 | 51,158 |
| Large 2 | New holdout | 89,097 | 1,669 | 42,273 |
| Large 5 | New holdout | 88,051 | 1,588 | 918 |
| Large 3 | Earlier holdout replay | 93,983 | 1,729 | 9,245 |

The first generated binding passed all five cases at a 10-second limit. The prior solver was replayed on the same inputs. Both new holdouts also passed in the official image, taking 1.066 and 0.966 seconds with the same cuts. The organizer checker recomputed each cut, and the published references are benchmark incumbents. Evidence is in `.local/runs/20261229-155154-unseen-mmvp0vl7/bundle-1/`, `.local/runs/bisection-baseline-mdjzac7g/` and `.local/runs/bisection-official-image-v7crsh75/`.

### Job-shop transfer

The newly reserved Bierwirth job shop failed its first unattended run on solver API and witness errors. A local reasoning-model retry passed on its third attempt using a serial construction, with held-out costs of 286,179 and 260,595. The runner now dispatches competing operations from a feasible schedule when the annotated schema matches its job-shop binding. It reads release dates and due dates directly and respects precedence and machine availability. This path ran without inference. It passed development and all three held-out cases, including a third large case reserved after freezing the binding. Objectives were 56,578, 60,632 and 63,851 against references of 31,805, 30,402 and 28,244. The fresh run demonstrated a feasible fallback and exposed a separate tardiness gap. Evidence is in `.local/runs/20261229-155154-unseen-mmvp0vl7/bundle-2/`, `.local/runs/20261229-155644-unseen-hrymiscc/bundle-1/` and `.local/runs/20261229-155902-unseen-p_hmq76g/bundle-1/`.

### Job-shop objective improvement

The existing dispatch remains the first feasible incumbent. A portfolio of active schedules chooses operations using slack, remaining processing time, due dates and weights. A bounded two-worker CP-SAT search starts from the best schedule and can replace it only with a lower-cost feasible schedule. The optimizer budgets up to six seconds and retains the incumbent if search does not return an improvement. All four previously seen cases became development cases for this phase. Their costs fell from 4,925, 56,578, 60,632 and 63,851 to 2,197, 31,892, 30,677 and 30,763.

| Fresh Bierwirth case | Dispatch cost | Improved cost | Published reference | Solver time |
|---|---:|---:|---:|---:|
| Large 1 | 64,252 | 34,171 | 30,880 | 6.230 s |
| Large 2 | 65,975 | 31,807 | 31,916 | 6.177 s |

The two large cases were downloaded after freezing the selected solver and its archive hash. Both archives passed the published checker on both cases in the organizer's image with a 10-second limit. The new solver lowered costs by 46.8% and 51.8%. The dispatch alone took at most 0.265 seconds on these inputs. The references are published benchmark incumbents. The development record and standalone candidate ZIP are in `.local/runs/20261229-223543-unseen-dgtqpy6t/bundle-1/`. The held-out comparison is in `.local/runs/job-shop-holdouts-ysdpqnpt/`. [Pinned benchmark data](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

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

### Large orienteering follow-up

The improved solver starts with the verified route and changes it only after checking the exact travel cost and collected prize. It combines vectorized 2-opt, removal and reinsertion, one-for-one visit exchanges, and a budgeted subsequence search over an expanded tour order. It uses NumPy already present in the official image. The native development comparison kept the tiny objective at 287 and the synthetic objective at 17. It raised the known large objective from 14,916 to 15,785 and the previously tested large case from 8,419 to 9,049. The short-budget native trial collected 15,652 on the known large case in 7.732 seconds under a 10-second limit.

| Case | Role | Previous prize | Improved prize | Published reference | New solver time |
|---|---|---:|---:|---:|---:|
| Large 1 | Official practice | 14,916 | 15,785 | 17,388 | 12.348 s in the image |
| Large 2 | Earlier holdout replay | 8,419 | 9,049 | 9,528 | 6.278 s locally |
| Large 3 | New holdout | 17,294 | 18,783 | 20,169 | 16.501 s in the image |
| Large 5 | New holdout | 24,646 | 25,352 | 25,982 | 18.412 s in the image |

The two fresh large cases were downloaded after saving the selected solver and archive hashes. Both routes passed the organizer checker in the official image, using 303 and 475 units of their respective travel budgets. The references are benchmark incumbents. Development evidence is in `.local/runs/20261229-224423-comparison-nf31p9s_/` and `.local/runs/orienteering-development-10s-7x5hcg9r/`. The fresh test is in `.local/runs/orienteering-fresh-holdouts-p565rgod/`. The promoted manifest is `.local/practice/orienteering-tuned-solvers.json`. [Pinned benchmark data](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

```bash
.venv/bin/python orienteering_search.py \
  --incumbent .local/runs/20261229-000717-comparison-z44n1b7d/selected.py \
  --output .local/practice/orienteering-rebuilt-solver.py
```

### Large divisible pickup and delivery follow-up

The solver retains the verified solution while trying capacity-aware route merges, nearby route exchanges, and a time-bounded exact-cover search over feasible routes. It checks that every delivery and pickup stop appears once and that the combined load stays within capacity along the route before replacing the incumbent. The first development variant used route merges and exact cover. The second added nearby relocations, swaps and tail exchanges. The frozen version kept the tiny objective at 948 and reduced the two development large cases from 14,535 to 13,816 and from 6,300 to 3,291. The development comparisons are in `.local/runs/divisible-development-as_6e5hb/` and `.local/runs/divisible-neighborhood-development-u68k0i0v/`.

| Fresh case | Previous distance | Improved distance | Reduction | New solver time |
|---|---:|---:|---:|---:|
| Public Large 3 | 14,855 | 13,200 | 11.1% | 26.152 s |
| Synthetic uniform, 199 customers | 13,322 | 11,256 | 15.5% | 25.549 s |
| Synthetic clustered, 199 customers | 13,691 | 10,592 | 22.6% | 26.199 s |

All three cases passed the published checker in the official image. Public Large 3 has a published reference of 13,361. Public Large 4 and Large 5 have the same solver inputs as development Large 2 and Large 1 respectively, so the fresh comparison excludes them. The two independently seeded synthetic inputs were created after the candidate was frozen. The report, input hashes and frozen source are in `.local/runs/divisible-fresh-holdouts-6mbg5qus/`. [Pinned benchmark data](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

```bash
.venv/bin/python divisible_search.py \
  --incumbent .local/runs/20261228-190401-patch/solver.py \
  --output .local/practice/divisible-rebuilt-solver.py
```

## Official image rehearsal

The 69,648-byte ZIP passed all 12 public practice cases in FrontierOR's default `python-3.12` Linux amd64 image. The image reported Python 3.12.14, NumPy 2.5.3, SciPy 1.18.1 and OR-Tools 9.15.6755. The local OCI copy matched the registry layers and runtime configuration. The registry manifest was `sha256:c9ba726323f599753fb0f44f463b78f83f4a76bb041926ea66f90d6f03e7ec9b`. The local runner unpacked the unchanged ZIP, exercised its submitted entry points and ran all eight published checkers in that image. It used a 2 CPU quota, 4 GiB without swap, a read-only algorithm mount, and an isolated network namespace. [Main Track image and sandbox](https://frontieror-challenge.com/docs/main/submission-format)

All 12 official objectives matched the earlier laptop replay. The API assigns a 60-second limit to all 12 practice cases. The longest solver run took 18.256 seconds, and solving took 55.496 seconds in total. The archive hash and 24 members matched the earlier replay. The official image report is `.local/runs/20261229-095645-official-image-vb28ww5w/summary.json`. Image verification used local compute and did not consume a contest submission.

The same 12 inputs all passed in the official image with locally imposed limits of 10 and 300 seconds. At 10 seconds, the longest solver took 8.384 seconds and the large facility cost rose to 72,133.49 because its fallback discarded partial recourse. At 300 seconds, all 12 objectives matched the 60-second run. The budget stress reports are `.local/runs/20261229-154844-official-image-85yjlao1/summary.json` and `.local/runs/20261229-154919-official-image-rpll79uj/summary.json`.

The revised facility solver keeps completed transportation allocations and reuses the feasible incumbent for unfinished scenarios. The new ZIP passed the 12 official inputs and three synthetic siblings on the laptop. It then passed 12 out of 12 in the official image at each of the three budgets. At 10 seconds, large facility cost fell from 72,133.49 to 68,033.15, a 5.7% improvement. The 60- and 300-second objectives matched the previous ZIP. The new manifest is `.local/practice/time-class-tuned-solvers.json`. The new ZIP and native replay are in `.local/runs/20261229-155452-replay/`. The image checks are in `.local/runs/20261229-155555-official-image-4cmi1yfc/`, `.local/runs/20261229-155629-official-image-mfk9pocy/` and `.local/runs/20261229-155732-official-image-1d9egh1k/`.

After the job-shop holdout test, the unchanged eight-problem practice ZIP passed all 12 cases again in the official image at their published 60-second limits. All objectives matched the previous 60-second replay. The slowest case took 18.312 seconds. The fresh report is `.local/runs/20261229-223710-official-image-ey45iagv/summary.json`.

The orienteering ZIP changes one solver file and preserves the other 23 archive members byte for byte. It passed all 12 official cases in the organizer image at the published 60-second limits. The large route improved from 14,916 to 15,785 and took 12.348 seconds versus 4.477 previously. The other 11 objectives matched. At a locally imposed 10-second limit in the same image, the new large route collected 15,632 in 7.982 seconds. The archive is `.local/runs/orienteering-practice-tkV2vHHi/submission.zip`. The full replay and short-budget check are in `.local/runs/20261229-224650-official-image-50cb_p28/` and `.local/runs/orienteering-short-image-7jz5dqq9/`.

The divisible pickup-and-delivery ZIP changes one solver file and preserves the other 23 members byte for byte. All 12 cases passed in the official image twice at their published 60-second limits. The updated large case cost 13,844 in 25.801 seconds and 13,910 in 25.490 seconds on the two-core repeat, against 14,535 previously. The updated case also passed a 10-second check with a cost of 14,000 in 8.745 seconds. The unchanged large orienteering solver collected 15,632 and 15,652 versus the earlier replay's 15,785. A two-core control run of the previous ZIP, whose orienteering files are byte-identical, collected 15,559. The remaining 10 objectives matched.

The new ZIP is `.local/runs/divisible-practice-aoySeoRq/submission.zip`, and its solver manifest is `.local/practice/divisible-tuned-solvers.json`. The image reports are in `.local/runs/20261230-120725-official-image-e36x54wh/` and `.local/runs/20261230-121006-official-image-5ijae7tw/`. The short-budget check and previous-ZIP control are in `.local/runs/divisible-short-image-bcyv74_w/` and `.local/runs/orienteering-previous-zip-control-wbnthjv5/`.

```bash
.venv/bin/python verify_archive.py \
  --archive .local/runs/divisible-practice-aoySeoRq/submission.zip \
  --rootfs .local/toolchain/official-images/python-3.12/bundle/rootfs \
  --image-reference public.ecr.aws/c1l9o3a2/sandbox-python-base:3.12 \
  --image-digest sha256:c9ba726323f599753fb0f44f463b78f83f4a76bb041926ea66f90d6f03e7ec9b \
  --case-manifest .local/toolchain/official-starter/verified-practice-cases.json
```

## Work required for a prize attempt

1. **Retain feasible incumbents under new conditions.** Every problem needs a checked feasible solution before improvement starts. Both public dial-a-ride cases now pass. Its initial search still needs a broader test on tight schedules and the shorter time class. Return the strongest completed incumbent and exit before the deadline. The judge awards zero for rejected and timed-out cases. [Scoring](https://frontieror-challenge.com/docs/main/scoring)
2. **Improve the largest remaining measured gaps.** Large orienteering now earns 15,785 against a reference of 17,388. Large facility location is 1.4% above its official-case reference and the recourse pass takes more time. Trade marginal objective gains against judge time and keep testing mixed inventory decisions and divisible route construction with new cases.
3. **Improve cold feasibility and objective quality.** The bisection changes improved all five tested cases. The job-shop solver recovered feasibility and reduced tardiness on two new holdouts, with a 10.7% gap to the published reference on one. Cold coverage outside recognized formulations remains a gap. Testing problems are excluded from Stage 1. Organizers expect 20–40% of the qualification problems to be outside the public collection. [Contest FAQ](https://frontieror-challenge.com/faq)
4. **Use the released time limits for qualification.** The current archive passed the 60-second practice cases in the official image and passed local 10- and 300-second stress tests on those inputs. Replay each qualification archive locally at the newly released case limits. Qualification starts 4 January at 10:30 am IST. [Submission format](https://frontieror-challenge.com/docs/main/submission-format) · [Schedule](https://frontieror-challenge.com/)
5. **Build a weekly qualification workflow.** Process all ten problems in each round, submit an early complete archive, and use the scored feedback to decide which objective improvements are worth a subsequent slot. Track both private-instance score and runtime share across all four rounds. Finalists need a repeatable autonomous workflow on new final problems and the framework source. Stage 1 allows edits to generated algorithms, and Stage 2 requires autonomy. The detailed final rules are due 1 February. [Contest FAQ](https://frontieror-challenge.com/faq)

The laptop can generate and run the practice solvers. The strongest objection to treating the current result as prize-ready is the dependence on problem-specific tuning. Consistent feasible coverage on unseen families, within the actual judge budgets and with objectives close to strong references, would change that assessment. No submission or leaderboard score is recorded.
