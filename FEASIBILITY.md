# Laptop feasibility trial

The [competition plan](PLAN.md) calls for a local trial before expanding to all eight practice problems. The three pilot families are orienteering, unsplittable multicommodity flow, and perishable replenishment.

The follow-up eight-problem replay and remaining prize-readiness gaps are recorded in [Practice coverage](PRACTICE.md).

## Evaluation inputs

- The signed-in portal provided 12 official instances and eight organizer checkers. The laptop copy is under `.local/practice/official/<problem-slug>/`, with the JSON files and `feasibility_check.py` in the same folder. All instances parse and all checkers compile. [Practice problems](https://frontieror-challenge.com/problems)
- The official pilot set has four cases across the three families. Three independently authored tiny fixtures exercise those families as well. The older six-case trial used the same three synthetic fixtures and three public benchmark cases.
- The portal orienteering and flow cases match the audited benchmark instances field for field. Their reference objectives come from the benchmark's solver output. The two-day inventory references come from exhaustive enumeration under an independent simulator. The organizer checker agreed with the recomputed objective on all 13 feasible policies for the official inventory case. [Public benchmark revision](https://huggingface.co/datasets/frontieror/FrontierOR/tree/ef42a2eac13595453f986d9df0b62e86e75ab596)

## Local environment

- Ubuntu 24.04, Python 3.12, Intel i5-12450HX, and RTX 3050 Laptop GPU with 6 GiB VRAM. The solver environment uses NumPy 2.4.2, SciPy 1.17.1, and NetworkX 3.6.1.
- `llama.cpp` release `b13728` with its Ubuntu CUDA 12.8 runtime serves one inference slot with a 6,144-token context on authenticated loopback. All generation and local checks run on the laptop. [Runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b13728)
- Bubblewrap isolates generated code from the network and home directory. The run uses two distinct CPU cores, a 4 GiB per-process address-space limit, and a 60-second wall clock cutoff. The CLI adapter supplies a 50-second internal budget. The official sandbox has its own environment and resource accounting. [Main Track submission format](https://frontieror-challenge.com/docs/main/submission-format)

## Reproduce on the prepared laptop

Run from this directory. Keep the upstream benchmark at `.local/practice/benchmark/tasks/` for the benchmark cases and reference values. The harness saves the exact prompts, model outputs, code hashes, local checker reports, and timings for each round of prompt changes. A pass allows up to two model attempts per problem. The generic CLI adapter handles serialization. Every solver and revision comes from a local model response. [Testing rules](https://frontieror-challenge.com/faq)

```bash
bash run_local_trial.sh .local/models/Qwen3.5-4B-Q4_K_M.gguf --mode recipe --tokens 2400
bash run_local_trial.sh .local/models/Qwen3.5-4B-Q4_K_M.gguf --mode direct --tokens 2400
bash run_local_trial.sh .local/models/qwen2.5-coder-7b-instruct-q4_k_m.gguf \
  --mode baseline --official --schema-examples --tokens 1200
FRONTIEROR_THINK_TOKENS=2200 bash run_local_trial.sh .local/models/Qwen3.5-4B-Q4_K_M.gguf \
  --mode baseline --official --schema-examples --tokens 3900
```

The published weights were pinned by revision and verified by SHA-256 at download. [4B weights](https://huggingface.co/unsloth/Qwen3.5-4B-GGUF/tree/e87f176479d0855a907a41277aca2f8ee7a09523) · [7B weights](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct-GGUF/tree/13fb94bfda8c8cf22497dc57b78f391a9acb426a)

## Measured results

| Model and prompt | Cases accepted locally | Trial time | Peak GPU memory observed |
|---|---:|---:|---:|
| Qwen3.5-4B with recipes | 0 of 6 | 279 s | 3,045 MiB |
| Qwen3.5-4B direct generation | 0 of 6 | 211 s | 3,045 MiB |
| Qwen2.5-Coder-7B with recipes and schema examples | 0 of 6 | 146 s | 4,731 MiB |
| Qwen2.5-Coder-7B with narrower methods | 0 of 6 | 93 s | 4,731 MiB |
| Qwen2.5-Coder-7B, simplified methods, first official pass | 2 of 7 | 81 s | 4,731 MiB |
| Qwen2.5-Coder-7B, shortened prompts, official pass | 0 of 7 | 49 s | 4,727 MiB |
| Qwen2.5-Coder-7B, explicit field access and focused repair, official pass | 0 of 7 | 64 s | 4,731 MiB |
| Qwen3.5-4B with thinking and simplified methods, official pass | 1 of 7 | 273 s | 3,045 MiB |

Each row counts cases from one candidate per family in that trial. The 4B ran at about 47–48 generated tokens per second without thinking. The 7B ran at about 34 tokens per second. Early failures included partial Python, incorrect dict and list access, a missing route witness, and an inventory matrix with the wrong number of rows.

## Initial pilot results by family

| Official case | Result | Checker objective | Local reference |
|---|---|---:|---:|
| Orienteering, tiny | Pass | 181 | 287 |
| Orienteering, large | Pass | 200 | 17,388 |
| Multicommodity flow, tiny | Pass | 111 | 64 |
| Perishable replenishment, tiny | Fail | — | 87 |

The 7B's all-rejected flow candidate passed again through the Main Track entry-point adapter. Its cost on the synthetic fixture was 39 against an optimum of 6. The smaller model's orienteering candidate originally passed only the synthetic fixture, scoring 15 against 17. It assumed that serialized tuple keys always had a space. A follow-up run supplied the observed formats from both cases and had the model replace only the distance lookup. The 7B patch reproduced the same bug. The 4B patch with a 1,000-token thinking budget fixed both official cases and preserved the synthetic result. The successful patch and validation took 24 seconds. The full generated sources and patches are kept in `.local/runs/`.

A final inventory-only pass in the initial trial failed with a mis-sized initial inventory state. The combined candidates passed **5 of 7** pilot cases, including **3 of 4** official cases. The gaps on large routing and flow led to the typed schema work below.

On the prepared laptop, replay the routing repair from its recorded input:

```bash
FRONTIEROR_THINK_TOKENS=1000 bash run_local_trial.sh .local/models/Qwen3.5-4B-Q4_K_M.gguf \
  --mode patch --official --problem fischetti1998 --tokens 1600 \
  --repair-attempt .local/runs/20261228-004306-baseline/fischetti1998/attempt-2
```

## Schema validation and objective improvement

The input adapter checks dimensions and IDs before handing named arguments to the model-generated code. It expands the inventory demand tree into per-item paths, normalizes both spellings of undirected routing keys into a symmetric matrix, and preserves actual arc and commodity IDs for flow. The output adapter converts NumPy values to JSON-compatible values and checks witness shape before the independent feasibility checker recomputes each objective.

Inventory passed first when the 7B model generated separate functions for FIFO path pricing and order construction. Replaying the generated functions through the shared JSON adapter gave a cost of 129 on the official case and 130 on the synthetic case. Both use the zero-purchase policy. The physical constraints and objective were then checked outside the generated code.

Routing improved after separate generation of the seed tour and insertion functions. The seed is the cheapest depot triangle. The search repeatedly inserts the highest-scoring city and position whose incremental travel fits the remaining budget. On the 500-city case, it visits 190 distinct cities including the depot, uses all 242 travel units, and earns 14,160 prize, or 81.4% of the published local reference. The tiny case matches the reference of 287. The synthetic case matches its optimum of 17.

Flow improved with residual-capacity routing over 100 request orders from a fixed seed. The model generated the shortest-path function and the request allocator separately. Replacing the path function with a model-generated revision fixed accumulation of nonzero arc costs. The independent checker accepted the solution on a weighted synthetic case with cost 23, matching the exact fixture reference. The official case matched the benchmark cost of 64.

| Official case | Initial local result | Schema pilot replay | Local reference | Replay wall time |
|---|---:|---:|---:|---:|
| Perishable replenishment, tiny | Fail | 129 | 87 | 0.115 s |
| Orienteering, tiny | 181 | 287 | 287 | 0.033 s |
| Orienteering, large | 200 | 14,160 | 17,388 | 1.118 s |
| Multicommodity flow, tiny | 111 | 64 | 64 | 0.032 s |

The final replay passed **7 of 7 cases**, including all four official pilot cases and all three synthetic siblings. It took 1.73 seconds including local validation and excluding model generation. The largest solver process used about 44 MiB RSS. These are public-case results from the laptop. Inventory uses the feasibility baseline, and held-out performance remains unmeasured. The next phase covers all eight practice problems. No entry was uploaded.

The final summary is at `.local/runs/20261228-110637-replay/summary.json`. The sources below are local generated artifacts, assembled with the shared adapter. Their inference prompts and responses are kept in the original run directories. The tests use the organizer checkers on official cases and an independent replay on synthetic inventory.

```bash
.venv/bin/python -m unittest -v test_practice_schema
stock=.local/runs/20261228-013247-schema/stocksim2026/attempt-1/solver-with-json-adapter.py
route=.local/runs/20261228-110128-schema/fischetti1998/attempt-1/solver.py
flow=.local/runs/20261228-110608-flow-seeded-Vj99/solver.py
.venv/bin/python run_practice.py --mode replay --official \
  --solver "stocksim2026=$stock" --solver "fischetti1998=$route" --solver "barnhart2000=$flow"
```
