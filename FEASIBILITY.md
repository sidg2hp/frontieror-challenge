# Laptop feasibility trial

The [competition plan](PLAN.md) calls for a local trial before expanding to all eight practice problems. The three pilot families are orienteering, unsplittable multicommodity flow, and perishable replenishment.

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

## Best candidate per family

| Official case | Result | Checker objective | Local reference |
|---|---|---:|---:|
| Orienteering, tiny | Pass | 181 | 287 |
| Orienteering, large | Pass | 200 | 17,388 |
| Multicommodity flow, tiny | Pass | 111 | 64 |
| Perishable replenishment, tiny | Fail | — | 87 |

The 7B's all-rejected flow candidate passed again through the Main Track entry-point adapter. Its cost on the synthetic fixture was 39 against an optimum of 6. The smaller model's orienteering candidate originally passed only the synthetic fixture, scoring 15 against 17. It assumed that serialized tuple keys always had a space. A follow-up run supplied the observed formats from both cases and had the model replace only the distance lookup. The 7B patch reproduced the same bug. The 4B patch with a 1,000-token thinking budget fixed both official cases and preserved the synthetic result. The successful patch and validation took 24 seconds. The full generated sources and patches are kept in `.local/runs/`.

A final inventory-only pass still failed with a mis-sized initial inventory state. The combined best candidates passed **5 of 7** pilot cases, including **3 of 4** official cases. They also leave a substantial objective gap on the large routing case and on flow. The pilot therefore falls short of the threshold for committing to the full prize attempt. The next branch in the [plan](PLAN.md) is to validate typed inputs and witnesses before generating search logic. All reported results are from laptop checks. The portal has received no submissions.

On the prepared laptop, replay the routing repair from its recorded input:

```bash
FRONTIEROR_THINK_TOKENS=1000 bash run_local_trial.sh .local/models/Qwen3.5-4B-Q4_K_M.gguf \
  --mode patch --official --problem fischetti1998 --tokens 1600 \
  --repair-attempt .local/runs/20261228-004306-baseline/fischetti1998/attempt-2
```
