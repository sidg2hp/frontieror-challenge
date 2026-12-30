# FrontierOR Challenge plan

Enter the Main Track with a workflow that generates dependable optimization solvers on one laptop. Aim to qualify across all 40 problems and compete for one of the six cash places. Use a short practice trial to decide whether the prize attempt is worth the January commitment.

Research checked 27 December 2026. All clock times below are IST. See [research and problem notes](RESEARCH.md) for the evidence behind this proposal.

Main Track registration is confirmed by the entrant. All 12 official practice instances and eight organizer checkers are saved locally. See [local evaluation](FEASIBILITY.md) for setup, inputs, and measured results.

The schema-validation pilot cleared all four official cases and three synthetic siblings on the laptop. The expanded replay covered all eight problems and passed all 12 official cases. The shuttle holdout needed a post-check repair. The latest replay includes orienteering and facility variants that improved on two reserved large cases. The unattended workflow runs end to end and needs stronger cold feasibility on public benchmarks. [Pilot results](FEASIBILITY.md#schema-validation-and-objective-improvement) · [Expanded results and prize-readiness gaps](PRACTICE.md)

## Scope and constraints

- The initial laptop trial is approved. Expand to all eight problems after the trial demonstrates reliable generation across the pilot families.
- Budget ₹0 for model calls, software, and external compute. Development and inference run on the laptop. FrontierOR supplies the official Main Track evaluation infrastructure at no charge. GitHub is for version control.
- The laptop has an Intel i5-12450HX, 15 GiB usable system RAM, and an RTX 3050 Laptop GPU with 6 GiB VRAM. Both candidate models ran locally with a 6,144-token context. The [trial notes](FEASIBILITY.md) record throughput and memory use.
- Assume solo entry. Enter the Main Track because it carries the cash awards. First earns $10,000, second $5,000, and third through sixth $1,500 each. Qualification is a separate step. The finalist count is unpublished.
- Keep upstream checkers, contest downloads, model weights, credentials, generated runs, and submission archives local. Track original source and permitted documentation. Verify licenses before redistributing external material. [Terms](https://frontieror-challenge.com/terms) · [Challenge and awards](https://frontieror-challenge.com/)

## Proposed approach

**Use one local coding model with a small library of solver recipes.** Give the model the official statement, input and output schemas, and one or two method templates selected by problem structure. Have it generate genuine problem-specific Python, including the parser, constraints or search moves, and output adapter. Run that code in an isolated local process, check feasibility and the recomputed objective, and keep the best valid candidate. Use a second generation only to repair a failure or test a materially different method. Carry general fixes back into the recipes or test suite.

| Approach | What happens on a new problem | Decision |
|---|---|---|
| Direct generation and repair | The local model writes the whole solver and uses checker feedback to revise it. | Keep as the baseline. The organizers already use execution feedback and repeated attempts. |
| Recipe-guided generation and repair | The same model starts with an appropriate method, generates the problem-specific code, and earns more attempts only when the evidence justifies them. | Recommended. It spends fewer tokens rediscovering standard methods and can adapt to unfamiliar schemas. |
| Multiple models or broad search | Several agents generate and revise candidates in parallel. | Defer. The extra memory and runtime would consume the laptop budget before we know whether the recipes work. |

```mermaid
flowchart LR
    A[Statement and schemas] --> B[Select a solver recipe]
    B --> C[Local model generates Python]
    C --> D[Run within CPU, RAM and time limits]
    D --> E[Check feasibility and objective]
    E -->|Valid candidate| F[Keep the best solver]
    E -->|Actionable failure| G[One focused repair]
    G --> C
    F --> H[Build offline contest archive]
```

**Worked case.** For last-mile shuttles, the model translates passenger releases, route durations, and fleet capacity into a time-indexed model, then emits trips with concrete vehicle IDs. A tiny case with a shuttle returning at the minute a train arrives checks the event order. A larger case checks whether the time grid fits in memory. The same recipe can transfer to other timetable problems by changing the formulation and output adapter. [Practice statement](https://frontieror-challenge.com/problems/wang2019_lmts)

**Start with four recipes.** Use construction and local search for routes and packing, sparse MILP or CP-SAT for allocation and scheduling, candidate path selection for network flows, and shared decisions plus scenario evaluation for stochastic problems. Treat these as starting methods. Keep a small-instance exact reference where practical, and give a challenger time only after the baseline has a feasible solution.

**Keep generation and judging separate.** The model runs locally to generate Python. The submitted `solve.py` runs with open-source dependencies, no model, and no network. Stick to the contest image's SciPy/HiGHS, OR-Tools, NumPy and NetworkX initially. Target the official 2 vCPU and 4 GB limits and leave time to write the result and exit. The three judge time classes are 10, 60 and 300 seconds. The archive limit is 4 MB. [Submission environment](https://frontieror-challenge.com/docs/main/submission-format)

**Recovery if the pilot fails.** Validate a machine-readable input and output contract against the tiny case before generating optimization code. Evaluate schema binding, feasible construction, and objective improvement in that order. Generate any algorithm-specific parser and repair through the workflow, and keep the shared CLI and checker integration generic. Rerun the three-family pilot with the same attempt and laptop limits. Advance to all eight problems once the revised workflow passes the pilot and shows measurable improvement over trivial feasible policies. [Workflow rules](https://frontieror-challenge.com/faq)

## Phase-by-phase plan

| Phase | Work | Evidence required to move on |
|---|---|---|
| **0. Entry and rules · before 30 Dec, 10:29 am** | Confirm portal registration and a team entry set to Main. Download the eight official practice bundles through the signed-in portal. Record rules, sources, and permitted dependencies. Keep the competition token local. | The dashboard shows Main and the practice download path works. If registration is already closed, stop the prize-entry plan unless the organizers publish a reopening. |
| **1. Laptop feasibility · before practice closes if access allows** | Install one pinned free `llama.cpp` release. Start with **Qwen3.5-4B Q4_K_M** for GPU memory headroom. Try **Qwen2.5-Coder-7B-Instruct Q4_K_M** if solver generation is poor and the larger model fits. Generate solvers for orienteering, multicommodity flow, and perishable replenishment. Use one inference job and record generation time, CPU/GPU memory, tokens, checker results, and end-to-end time. | Initial target is three checker-valid solvers on the selected public cases and a separately authored synthetic sibling per family. Allow 30 minutes for a single three-problem pass including validation, and at most one focused repair per problem. If neither model clears this gate, simplify the recipes and rerun before committing January. |
| **2. Practice coverage and fair comparison · by 3 Jan** | Cover all eight practice problems through the same pipeline. Validate against the 12 saved public instances, then add larger and edge-case instances from authorized public data or our own generators. Compare direct generation against recipe guidance with the same model, attempt cap, and local budget. Keep at least one problem family out of recipe tuning. | All 12 public cases pass as the target for a full prize attempt. Report feasibility by problem and family, objective relative to the verified local reference, runtime share, peak memory, and generation cost. Require improved coverage or objective on held-out cases without a material runtime regression before assuming the added workflow helps. |
| **3. Qualification · 4–30 Jan** | For each set of ten, generate a valid candidate for every problem first. Use the opening days to fix feasibility, scaling and timeouts. Improve objectives only after coverage is strong. Make an early scored attempt through the portal and reserve the final slot for changes that passed locally. Use at most one official submission per EST weekday and five per round. | Save each round's best scored archive, public validation, per-instance portal outcome, leaderboard snapshot, and model provenance. Every round contributes to qualification. Compare with the published organizer references after each round. |
| **4. Final readiness · 1–7 Feb** | Read the detailed Stage 2 rules when released on 1 Feb. Confirm whether the local model path, runtime, weights, and execution boundary meet the final requirements. Rehearse autonomous generation on unseen problem families using a fresh local environment. Prepare framework source and provenance. | A replay starts with a statement and schemas and produces a checked solver without manual intervention. Verify packaging against the released rules before submitting a final entry. |
| **5. Final · organizer dates 8–14 Feb ET** | If invited, freeze the reproducible framework, run the autonomous workflow on the released problems and submit through the approved route. Keep the evaluation report suitable for the optional write-up. | Official receipt, reproducible archive and framework, final rank, and the actual prize outcome. |

### Qualification calendar

| Round | Opens at 10:30 am IST | Closes at 10:29 am IST |
|---|---|---|
| 1 | 4 Jan | 9 Jan |
| 2 | 11 Jan | 16 Jan |
| 3 | 18 Jan | 23 Jan |
| 4 | 25 Jan | 30 Jan |

The last day opens at the preceding Friday's 10:30 am IST reset. Treat Friday evening IST as the working cutoff to leave time for upload and judging feedback. [Schedule](https://frontieror-challenge.com/) · [Submission limits](https://frontieror-challenge.com/docs/main/submission-flow)

### What gets measured

- **Coverage first.** A missing or rejected problem scores zero. With equal problem weights, nine results at 0.95 and one zero average 0.855. Ten at 0.90 average 0.90.
- **Score fairly.** Use the checker-recomputed objective and the correct maximize or minimize direction. Keep scores based on our local references distinct from official private-instance results. Compare runtime shares after feasibility and quality. A process still running at the cutoff receives zero even if it wrote an incumbent.
- **Keep evidence that transfers.** Record the problem family, model and revision, recipe, prompt and generated changes, checker outcome, wall time, peak memory, and artifact hash. Record human changes allowed in qualification. Repeated manual fixes should become recipe improvements or tests before the final. [Scoring](https://frontieror-challenge.com/docs/main/scoring) · [Workflow rules](https://frontieror-challenge.com/faq)

## Open questions

- The practice ZIP passed all 12 cases at the published limits in the default official image. The earlier ZIP passed full 10- and 300-second stress tests. Large orienteering, bisection and job-shop objectives each improved on two new holdouts. Divisible pickup and delivery improved on one distinct public holdout and two independently generated large cases. Cold coverage outside recognized formulations remains unproven.
- FrontierOR plans to publish the final rules on 1 Feb. Finalist count and final workflow packaging are unresolved. [White paper](https://frontieror-challenge.com/white-paper.pdf)
