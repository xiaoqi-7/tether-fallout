"""Evaluate memory methods on a lineage dataset: build each method's store, then run lives.

    .venv/bin/python scripts/evaluate.py conf/evaluation/lineage.yaml datasets/<name> runs/lineage/<name> \
        [--methods NAME ...] [--conditions NAME ...] [--worlds N] [--workers N]
        [--cache DIR] [--offline] [--stage build|live|all] [--gevent]

A method is conf/methods/<name>.yaml; a condition is a name from the dataset's protocol.json.
Outputs:

    stores/<method>/<world>/after-NN/   the method's saved state after history session NN
    stores/<method>/<world>/log.json    what writing did (Method.report)
    live/<condition>/<world>/<live_id>/<method>.json

Every stage skips outputs that already exist, so an interrupted run resumes in place. LLM
responses are cached under --cache (default <output>/plugins); --offline replays that cache
and fails on a miss. The run records its identity in <output>/evaluation.json, each method in
stores/<method>/method.json and each condition in live/<condition>/condition.json; a resume
whose configuration differs is refused. Worlds, methods, conditions and workers are not run
identity, so a run can be extended by any of them.
"""

from __future__ import annotations

import argparse
import sys

if "--gevent" in sys.argv:  # before anything imports socket, ssl or threading
    from gevent import monkey
    monkey.patch_all()

from pathlib import Path  # noqa: E402

from pydantic import Field  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pmem.config import Configuration, Execution, load_file  # noqa: E402
from pmem.dataset import Dataset  # noqa: E402
from pmem.evaluation import harness  # noqa: E402
from pmem.evaluation.methods import load_spec  # noqa: E402
from pmem.execution import Clients, ensure_config_identity, parallel, revision  # noqa: E402
from pmem.recording import write_json  # noqa: E402

METHODS = ROOT / "conf" / "methods"


class EvaluationExecution(Execution):
    workers: int = Field(default=8, ge=1)


class EvaluationConfig(Configuration):
    model: str
    execution: EvaluationExecution = Field(default_factory=EvaluationExecution)
    methods: list[str]
    conditions: list[str]


def identity(path: Path, payload: dict) -> None:
    first = not path.exists()
    ensure_config_identity(path, payload)
    if first:
        write_json(path.with_name("revision.json"), revision())


def build(dataset: Dataset, output: Path, config: EvaluationConfig, specs: dict, clients: Clients,
          worlds: list[str]) -> None:
    tasks = {}
    for method, spec in specs.items():
        for world in worlds:
            if (harness.store(output, method, world) / "log.json").exists():
                continue

            def run(method=method, spec=spec, world=world):
                harness.build(dataset, world, method, spec, clients(config.model, f"writer-{method}/{world}"), output)
            tasks[f"{method}-{world}"] = run
    parallel(tasks, config.execution.workers, "build")


def live(dataset: Dataset, output: Path, config: EvaluationConfig, specs: dict, clients: Clients,
         worlds: list[str]) -> None:
    for name in config.conditions:
        identity(output / "live" / name / "condition.json",
                 {"task": dataset.protocol.task, **dataset.protocol.conditions[name].model_dump(mode="json")})
    tasks = {}
    for world in worlds:
        golds = {g.live_id: g for g in dataset.gold(world).lives}
        for live_task in dataset.lives(world).lives:
            for name in config.conditions:
                for method, spec in specs.items():
                    path = output / "live" / name / world / live_task.live_id / f"{method}.json"
                    if path.exists():
                        continue

                    def run(world=world, live_task=live_task, gold=golds[live_task.live_id], name=name,
                            method=method, spec=spec, path=path):
                        client = clients(config.model, f"live-{method}/{live_task.live_id}")
                        write_json(path, harness.live(dataset, world, live_task, gold, method, spec, name, client,
                                                      output))
                    tasks[f"{name}-{live_task.live_id}-{method}"] = run
    parallel(tasks, config.execution.workers, "live")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("dataset", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--methods", nargs="+")
    parser.add_argument("--conditions", nargs="+")
    parser.add_argument("--worlds", type=int)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--offline", action="store_true")
    parser.add_argument("--stage", default="all", choices=["build", "live", "all"])
    parser.add_argument("--gevent", action="store_true",
                        help="workers as greenlets in one thread; not for methods that run their own event loop")
    args = parser.parse_args()
    config = load_file(args.config, EvaluationConfig)
    config.methods = args.methods or config.methods
    config.conditions = args.conditions or config.conditions
    if args.gevent and "graphiti" in config.methods:
        raise SystemExit("graphiti runs an asyncio loop per store, which greenlets sharing one thread cannot")
    if args.workers:
        config.execution.workers = args.workers
    dataset = Dataset(args.dataset)
    unknown = set(config.conditions) - set(dataset.protocol.conditions)
    if unknown:
        raise SystemExit(f"unknown conditions {sorted(unknown)}; defined: {sorted(dataset.protocol.conditions)}")
    specs = {name: load_spec(METHODS / f"{name}.yaml") for name in config.methods}
    worlds = dataset.manifest.worlds[:args.worlds]

    args.output.mkdir(parents=True, exist_ok=True)
    identity(args.output / "evaluation.json", {
        "dataset": dataset.manifest.model_dump(mode="json"),
        **config.model_dump(mode="json", include={"model": True, "llm": True,
                                                  "execution": {"retries", "requests_per_second"}})})
    for name, spec in specs.items():
        identity(args.output / "stores" / name / "method.json", spec)
    clients = Clients(config, args.output, cache=args.cache, offline=args.offline)
    if args.stage in ("build", "all"):
        build(dataset, args.output, config, specs, clients, worlds)
    if args.stage in ("live", "all"):
        live(dataset, args.output, config, specs, clients, worlds)
    print("EVALUATE DONE", flush=True)


if __name__ == "__main__":
    main()
