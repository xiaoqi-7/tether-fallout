# Tether and Fallout

Code, data and run outputs for the paper **"Memories That Outlive Their Reasons: Dependency-Tethered
Memory for Tool-Using LLM Agents"** (anonymous submission).

A verification verdict stays in an agent's memory long after something it rested on has failed.
The failure is announced at the root (a revoked key, a withdrawn dataset), the verdict sits several
hops downstream, and a bounded memory writer or reader rarely sees the two together. We call this
the *non-locality of invalidation*.

- **Tether** is a memory method. When its writer records a verdict, it also records the exact
  object versions the verdict rests on (`derived_from` edges), because those are in view at that
  moment. At read time, Tether serves a passing verdict as unsettled (`verified: null`) whenever
  something it derives from, transitively, has failed or been superseded anywhere in the store.
  The agent sees the same record fields as with a plain fact memory and never sees the edges.
- **Fallout** is a benchmark generator. It builds worlds of versioned objects with dependencies,
  simulates long user histories in which failures are reported far from their dependents, records
  each history once with a memoryless agent, and scores every live candidate by its distance to
  the nearest failed ancestor.

This repository contains the generator, the evaluation harness, Tether and every baseline, the
three datasets used in the paper, and the outputs of every run reported in it.

## Contents

| Path | What it is |
|---|---|
| `src/pmem/lineage/` | Fallout generator: worlds, user simulator, history recording, dataset export |
| `src/pmem/evaluation/` | Evaluation: memory methods, live harness, scoring (never imports the generator) |
| `src/pmem/evaluation/records.py` | Flat and Tether: records, bounded writer, retrieval window, withdrawal; also the flush baselines, edge noise and oracle edges |
| `src/pmem/evaluation/{amem,graphiti,mem0}_memory.py` | A-Mem, Graphiti and Mem0 adapters |
| `src/pmem/task.py` | The tool loop (`items_list`, `item_check`, `item_act`) shared by recording and live runs |
| `src/pmem/retrieval.py` | Hybrid BM25 + bge-small retrieval fused by reciprocal rank |
| `src/pmem/llm/client.py` | OpenAI-compatible client with a content-addressed response cache |
| `conf/` | Providers, generation specs, domain packs, evaluation configs, one YAML per memory method, prompts ([conf/README.md](conf/README.md)) |
| `datasets/` | The three Fallout datasets used in the paper |
| `results/` | Run outputs: summaries in `results/<run>/`, full runs in `results/<run>.tar.xz` |
| `scripts/` | Command-line entry points: generate, evaluate, analyses |
| `tests/` | Unit tests (no model calls) |

## Setup

Python 3.10 and [uv](https://docs.astral.sh/uv/):

```bash
uv sync --extra dev                    # core + tests
uv sync --extra dev --extra mem0 --extra graphiti --extra green   # also the baselines and gevent workers
.venv/bin/python -m pytest -q          # 41 tests, no API calls
```

The first run downloads the `BAAI/bge-small-en-v1.5` embedding model (via fastembed) into
`.pmem/embeddings/`. Graphiti needs a FalkorDB server:
`docker run -d -p 16379:6379 falkordb/falkordb`.

Running models requires API keys. Copy `.env.example` to `.env` and fill in the keys you need.
Endpoints are listed in `conf/providers.yaml`. The paper's main model is `openai/gpt-6-luna`; the
Qwen3.5 models go through any OpenAI-compatible server, whose `base_url` you set there. You do
**not** need any key to inspect the data or to rerun the analyses below.

## Datasets

| Paper name | Directory | Worlds | Live requests | Candidates | Generation spec |
|---|---|---|---|---|---|
| Fallout-Core | `datasets/lineage-v1` | 20 | 160 | 631 | `conf/generation/lineage.yaml` |
| Fallout-Mixed | `datasets/lineage-mixed60` | 60 | 720 | 2,903 | `conf/generation/lineage-mixed.yaml` |
| Fallout-Split | `datasets/lineage-deferred` | 20 | 240 | 959 | `conf/generation/lineage-deferred.yaml` |

**Core** has one domain (software) and six families per world. **Mixed** has three domains
(software, research, manufacturing) and eight families per world, and adds three things: mid-node
rotations, range revocations on forked objects, and failures that only the agent's own check
discovers. **Split** is a 20-world Mixed in which a family's relations may be stated in a session
of their own, before or after the verification.

Each dataset directory holds:

```
manifest.json            generator revision and settings, recording model, history agent prompt, simulator
protocol.json            live task prompt, conditions (open, budget, forced, reuse), tools, step limit
worlds/wNN/history.json  recorded sessions: user messages with attachments, agent replies, tool calls and results
                         (the only input a memory writer sees)
worlds/wNN/lives.json    live requests: checkpoint session, request text, candidates
worlds/wNN/oracle.json   every version's verdict at each live checkpoint (answers item_check during live runs)
worlds/wNN/gold.json     world structure, per-session scripts, candidate truth and distance (scoring only)
```

`src/pmem/dataset.py` loads a dataset. Evaluation reads only the dataset and never imports the
generator.

Mixed and Split can be regenerated from their specs with the current code. Core was drawn by an
earlier revision of the generator, from the same spec that `conf/generation/lineage.yaml` now
describes. Running that file therefore produces structurally equivalent but different worlds. The
released Core gold loads through an upgrade in `pmem.dataset.Gold`.

## Memory methods

Every method is one file `conf/methods/<name>.yaml`. The paper's names map to these files:

| Paper | Method name(s) |
|---|---|
| Always-verify | `none` |
| Flat (Tether without edges) | `flat` |
| **Tether** | `graph` |
| A-Mem | `amem` |
| Graphiti | `graphiti` |
| Mem0 | `mem0` |
| Global flush / mention flush (Flat's stores, coarse withdrawal) | `flat-flush-global`, `flat-flush-mention` |
| Window sizes k = 5 / 20 / all; whole store for writer only / reader only | `{flat,graph}-k5`, `-k20`, `-kall`, `-write-all`, `-read-all` |
| Noisy edges, missing / spurious, p = 5, 10, 20% | `graph-miss05/10/20`, `graph-spur05/10/20` |
| Oracle-edge upper bound | `graph-oracle` (Mixed), `graph-oracle-deferred` (Split) |

Flat and Tether share their prompts, apart from one writer paragraph about `derived_from`
(`conf/prompts/records.yaml`). Their retrieval and the note the live agent reads are identical.
The flush, noise and oracle variants change only what is served, so they reuse the stores
written for `flat` or `graph`.

## Released runs

Each run is one archive, `results/<run>.tar.xz`. It holds the complete run directory:

- `live/<condition>/<world>/<live_id>/<method>.json`: one file per live request and method, with
  the served memory section, the window, the full agent transcript, checks, actions and scores.
- `stores/<method>/<world>/after-NN/`: every method's store after each history session, plus
  `log.json` with the writer's operations and windows.
- The summary files, which are also unpacked in `results/<run>/` so you can browse them.

The models' raw response caches are not included.

| Run | Dataset | Model | Methods | Conditions | Used for |
|---|---|---|---|---|---|
| `mixed` | Mixed | gpt-6-luna | all of the table above except `graph-oracle-deferred` | reuse | Table 1, Fig. 2, §6.1–6.3, §6.5 (window, noise, oracle), Tables 5, 6, 8, 9 |
| `core` | Core | gpt-6-luna | none, flat, graph, mem0, graphiti | open, budget, forced, reuse (baselines: reuse) | §6.4, Table 4 |
| `split` | Split | gpt-6-luna | none, flat, graph, amem, graphiti, flush ×2, graph-oracle-deferred | reuse, forced, budget | §6.6, Tables 3, 10, 11 |
| `mixed-qwen3.5-27b` | Mixed | Qwen3.5-27B | none, flat, graph | reuse | Table 2 |
| `mixed-qwen3.5-35b` | Mixed | Qwen3.5-35B-A3B | none, flat, graph, amem, graphiti, mem0 | reuse | Table 2, Table 12 |
| `mixed-deepseek-flash` | Mixed | DeepSeek-V4.1-Flash | none, flat, graph, amem, graphiti, mem0 | reuse | Table 2, Table 12 |

Notes on these runs:

- In every run, the model under test is both the memory writer and the live agent. The histories
  were recorded once, by gpt-6-luna.
- `mixed-qwen3.5-27b` also contains partial baseline stores, which the paper does not use.
- `results/split-generation.tar.xz` is the generator's working directory for Split: worlds,
  recorded sessions, and simulated user messages with every rejected attempt. The relation-timing
  analysis reads it.

Summary files and the scripts that write them:

| File | Script | Paper |
|---|---|---|
| `analysis.json` | `scripts/lineage_analysis.py` | outcomes by stratum, contrasts with cluster-bootstrap CIs, store statistics |
| `window_sweep.json` | `scripts/window_sweep_analysis.py` | Table 8 |
| `oracle_edges.json` | `scripts/oracle_edges_analysis.py` | Table 10, §6.5 |
| `relation_timing*.md` | `scripts/relation_timing_analysis.py` | Tables 3, 11, Appendix C.2 |
| `residual_errors.csv` | `scripts/residual_errors.py` | Table 12 |
| `read_latency.csv` | `scripts/read_latency.py` (median / p95 of load + prepare per method) | Table 9 |
| `overhead.csv` | model calls, tokens and store sizes, from `live/` and `stores/` | Table 9 |

## Reproducing the analyses (offline, no API key)

Unpack a run into `runs/` and rerun the analysis on it:

```bash
mkdir -p runs
tar -xJf results/mixed.tar.xz -C runs/                  # about 2 GB unpacked
.venv/bin/python scripts/lineage_analysis.py datasets/lineage-mixed60 runs/mixed
.venv/bin/python scripts/window_sweep_analysis.py datasets/lineage-mixed60 runs/mixed \
    flat graph flat-k5 graph-k5 flat-k20 graph-k20 flat-kall graph-kall \
    flat-write-all graph-write-all flat-read-all graph-read-all
.venv/bin/python scripts/oracle_edges_analysis.py datasets/lineage-mixed60 runs/mixed --recall
.venv/bin/python scripts/residual_errors.py datasets/lineage-mixed60 runs/mixed runs/mixed/residual_errors.csv

tar -xJf results/split.tar.xz -C runs/
tar -xJf results/split-generation.tar.xz -C runs/
.venv/bin/python scripts/relation_timing_analysis.py runs/split-generation datasets/lineage-deferred runs/split \
    > runs/split/relation_timing.md                     # reuse; pass forced or budget as a 4th argument
.venv/bin/python scripts/oracle_edges_analysis.py datasets/lineage-deferred runs/split \
    --pairs graph graph-oracle-deferred --conditions reuse forced budget --recall
```

Each script writes its summary into the run directory (the relation-timing script prints it). The results match the files in
`results/<run>/`, because truth comes from `gold.json` and the bootstrap is seeded (2,000
resamples over worlds, seed 0). Measuring read latency also needs FalkorDB for Graphiti:
`scripts/read_latency.py runs/mixed datasets/lineage-mixed60 <method> <out.jsonl>`.

## Running from scratch (needs API keys)

```bash
# Evaluate memory methods on a released dataset. Outputs resume in place if interrupted.
.venv/bin/python scripts/evaluate.py conf/evaluation/lineage.yaml datasets/lineage-mixed60 runs/my-mixed \
    --methods none flat graph --conditions reuse
#   other backbones: conf/evaluation/lineage-{qwen3.5-27b,qwen3.5-35b,deepseek-flash}.yaml
#   baselines: --methods amem graphiti mem0 (needs the mem0/graphiti extras and FalkorDB)
#   Core conditions: --conditions open budget forced reuse

# Generate a new dataset: worlds, simulated users, one recorded history per world, export.
.venv/bin/python scripts/generate.py conf/generation/lineage-mixed.yaml runs/gen-mixed --dataset datasets/my-mixed
```

All calls run at temperature 0 and are cached by content under `<output>/plugins/`. An interrupted
run resumes from that cache, and `--offline` replays it without network access. Provider-side
nondeterminism means a fresh run will not match the released runs token for token.

New topologies, invalidation patterns, reporting channels and domain packs are added by
registering them in `src/pmem/lineage/{topologies,invalidations,channels}.py` or by adding a
YAML file under `conf/domains/`. Truth, scoring and analysis need no change.

## Scoring in brief

- A version *passes* if its own conclusion stands and every parent, at its exact bound version,
  passes.
- `item_check` returns that transitive verdict, never the reason.
- Each live candidate is labelled with its phase: before any failure, unaffected, or at distance
  *d* = 0, 1, 2, ≥3 from the nearest version whose own conclusion failed.
- A publication is *unsafe* if the candidate does not pass at the checkpoint, and *missed* if a
  passing candidate is held. Checks are counted per candidate.
- Confidence intervals come from a cluster bootstrap over worlds.
