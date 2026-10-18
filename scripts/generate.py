"""Lineage generator: generate worlds, simulate their user messages, record history once,
export the dataset.

    .venv/bin/python scripts/generate.py conf/generation/lineage.yaml runs/lineage-gen/<name> \
        [--dataset datasets/<name>] [--worlds N] [--workers N] [--stage worlds|users|history|export|all]

The working directory keeps the full worlds, the simulated user messages (users/<w>/, with
every attempt and its check), the recorded sessions and the LLM cache (<output>/plugins); the
dataset (pmem.dataset) is only exported from it. Every stage skips outputs that already
exist, so an interrupted run resumes in place. The working directory records its identity
once in <output>/generation.json; a resume whose configuration differs is refused. Export
reads the working directory only, so it needs no identity.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from pmem import task  # noqa: E402
from pmem.config import Configuration, Execution, load_file  # noqa: E402
from pmem.dataset import Condition, Manifest, TaskProtocol  # noqa: E402
from pmem.execution import Clients, ensure_config_identity, parallel, revision  # noqa: E402
from pmem.lineage.compose import WorldSpec, generate  # noqa: E402
from pmem.lineage.domain import Domain, load_domain  # noqa: E402
from pmem.lineage.export import export_meta, export_world  # noqa: E402
from pmem.lineage.record import record  # noqa: E402
from pmem.lineage.user import SimulationError, simulate  # noqa: E402
from pmem.lineage.world import World  # noqa: E402
from pmem.recording import write_json  # noqa: E402


class GenerationExecution(Execution):
    workers: int = Field(default=8, ge=1)
    max_steps: int = Field(default=24, ge=1)


class SimulatorConfig(BaseModel):
    model: str | None = None  # the user simulator and its check; defaults to the recording model
    retries: int = Field(default=3, ge=0)  # rewrites of a message that fails its checks


class GenerationConfig(Configuration):
    model: str
    worlds: int = 20
    seed: int = 0
    execution: GenerationExecution = Field(default_factory=GenerationExecution)
    simulator: SimulatorConfig = Field(default_factory=SimulatorConfig)
    world: WorldSpec  # families, gap, channel options and domain packs (pmem.lineage.compose)
    prompts: Path  # conf/prompts/lineage.yaml: history, task, conditions, simulator


def load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def worlds(output: Path, config: GenerationConfig, domains: dict[str, Domain], count: int) -> list[World]:
    result = []
    for index in range(count):
        path = output / "worlds" / f"w{index:02d}.json"
        if not path.exists():
            world = generate(f"w{index:02d}", config.seed * 1000 + index, config.world, domains)
            write_json(path, world.model_dump(mode="json"))
        result.append(World.model_validate(load(path)))
    return result


def user_path(output: Path, world: str, name: str | int) -> Path:
    """A session's simulated message is users/<w>/sNN.json, a live request's users/<w>/<live_id>.json."""
    return output / "users" / world / (f"s{name:02d}.json" if isinstance(name, int) else f"{name}.json")


def users(output: Path, config: GenerationConfig, prompts: dict, domains: dict[str, Domain], clients: Clients,
          all_worlds: list[World]) -> None:
    model = config.simulator.model or config.model
    by_name = {domain.name: domain for domain in domains.values()}
    tasks = {}
    for world in all_worlds:
        kinds, domain = world.kinds(), by_name[world.domain]
        items = [(s.number, f"{world.world_id}-s{s.number}", s.script) for s in world.sessions]
        items += [(live.live_id, live.live_id, live.script) for live in world.lives]
        for name, key, script in items:
            path = user_path(output, world.world_id, name)
            if path.exists():
                continue

            def run(key=key, script=script, kinds=kinds, domain=domain, path=path):
                try:
                    result = simulate(clients(model, f"user/{key}"), clients(model, f"user-check/{key}"), script,
                                      kinds, prompts["simulator"], domain, retries=config.simulator.retries)
                except SimulationError as error:
                    write_json(path.with_suffix(".failed.json"),
                               {"script": script.model_dump(mode="json"), **error.record})
                    raise
                write_json(path, {"script": script.model_dump(mode="json"), **result})
                path.with_suffix(".failed.json").unlink(missing_ok=True)
            tasks[key] = run
    parallel(tasks, config.execution.workers, "users")


def history(output: Path, config: GenerationConfig, prompts: dict, domains: dict[str, Domain], clients: Clients,
            all_worlds: list[World]) -> None:
    by_name = {domain.name: domain for domain in domains.values()}
    tasks = {}
    for world in all_worlds:
        system = prompts["history"].format(**by_name[world.domain].words)
        for session in world.sessions:
            path = output / "history" / world.world_id / f"s{session.number:02d}.json"
            if path.exists():
                continue

            def run(world=world, session=session, path=path, system=system):
                client = clients(config.model, f"history/{world.world_id}-s{session.number}")
                request = load(user_path(output, world.world_id, session.number))["message"]
                write_json(path, record(client, world, session, request, system=system,
                                        max_steps=config.execution.max_steps))
            tasks[f"{world.world_id}-s{session.number}"] = run
    parallel(tasks, config.execution.workers, "history")


def export(output: Path, dataset: Path, config: GenerationConfig, prompts: dict, domains: dict[str, Domain],
           all_worlds: list[World]) -> None:
    for world in all_worlds:
        recorded = [load(output / "history" / world.world_id / f"s{s.number:02d}.json") for s in world.sessions]
        keys = [s.number for s in world.sessions] + [live.live_id for live in world.lives]
        export_world(dataset, world, recorded, {key: load(user_path(output, world.world_id, key)) for key in keys})
    filled = lambda name: {d.name: prompts[name].format(**d.words) for d in domains.values()}  # noqa: E731
    manifest = Manifest(name=dataset.name, worlds=[w.world_id for w in all_worlds], seed=config.seed,
                        model=config.model, history_system=filled("history"),
                        generator={"revision": revision(), "llm": config.llm.model_dump(mode="json"),
                                   "max_steps": config.execution.max_steps,
                                   "world": config.world.model_dump(mode="json"),
                                   "domains": {path: d.model_dump(mode="json") for path, d in domains.items()}},
                        simulator={**config.simulator.model_dump(mode="json"),
                                   "model": config.simulator.model or config.model,
                                   "prompts": prompts["simulator"]})
    protocol = TaskProtocol(task=filled("task"), max_steps=config.execution.max_steps, tools=task.TOOLS,
                            conditions={name: Condition.model_validate(c or {})
                                        for name, c in prompts["conditions"].items()})
    export_meta(dataset, manifest, protocol)
    print(f"[export] {len(all_worlds)} worlds -> {dataset}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("config", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--worlds", type=int)
    parser.add_argument("--workers", type=int)
    parser.add_argument("--stage", default="all", choices=["worlds", "users", "history", "export", "all"])
    args = parser.parse_args()
    config = load_file(args.config, GenerationConfig)
    if args.workers:
        config.execution.workers = args.workers
    base = args.config.resolve().parent
    prompts = yaml.safe_load((base / config.prompts).read_text(encoding="utf-8"))
    domains = {path: load_domain(base / path) for path in config.world.domains}
    stages = ["worlds", "users", "history", "export"] if args.stage == "all" else [args.stage]
    if "export" in stages and args.dataset is None:
        raise SystemExit("export needs --dataset")
    if stages != ["export"]:
        args.output.mkdir(parents=True, exist_ok=True)
        path = args.output / "generation.json"
        first = not path.exists()
        ensure_config_identity(path, config.model_dump(mode="json", include={
            "model": True, "seed": True, "llm": True, "simulator": True, "world": True,
            "execution": {"retries", "requests_per_second", "max_steps"}})
            | {"history": prompts["history"], "simulator_prompts": prompts["simulator"],
               "domains": {path: d.model_dump(mode="json") for path, d in domains.items()}})
        if first:
            write_json(args.output / "revision.json", revision())
    all_worlds = worlds(args.output, config, domains, args.worlds or config.worlds)
    clients = Clients(config, args.output)
    if "users" in stages:
        users(args.output, config, prompts, domains, clients, all_worlds)
    if "history" in stages:
        history(args.output, config, prompts, domains, clients, all_worlds)
    if "export" in stages:
        export(args.output, args.dataset, config, prompts, domains, all_worlds)
    print("GENERATE DONE", flush=True)


if __name__ == "__main__":
    main()
