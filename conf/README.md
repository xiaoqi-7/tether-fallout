# Configuration

| Path | What it is |
|---|---|
| `providers.yaml` | provider endpoints, API-key variables, model IDs and per-model settings; a model is selected as `provider/model` |
| `generation/lineage.yaml`, `lineage-mixed.yaml`, `lineage-deferred.yaml` | dataset generation for Fallout-Core, -Mixed and -Split: model, worlds, seed, execution, `llm`, prompt file, `world` spec (families, gap, channel options, domain packs, relation timing) |
| `domains/<name>.yaml` | a domain pack (software, research, manufacturing): object kinds by role, relation/notice/attachment texts, people, simulator prompt words |
| `evaluation/lineage.yaml` | an evaluation run with gpt-6-luna: model, execution, `llm`, default methods and conditions (both overridable on the command line) |
| `evaluation/lineage-<model>.yaml` | the same with another backbone as memory writer, baselines' internal model and live agent |
| `methods/<name>.yaml` | one memory method: `factory`, its prompt file and options (retrieval, memory prompt, flush, edge noise, oracle edges) |
| `prompts/lineage.yaml` | benchmark prompts, exported into the dataset: history agent, live task, conditions, user simulator |
| `prompts/records.yaml` | Flat's and Tether's prompts: writers and the memory note shown live |

`env_file` supplies API keys only and is resolved relative to the config file (`../../.env`, the
repository root); a key exported in the shell overrides it.
