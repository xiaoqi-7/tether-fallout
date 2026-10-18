"""Lineage benchmark without a model: world truth, the exported tables, prompt composition and
the generator/evaluation boundary."""

import json
import math
import subprocess
import sys
from pathlib import Path

import yaml

from pmem.dataset import Condition
from pmem.evaluation.methods import create, load_spec, text
from pmem.lineage.compose import WorldSpec, generate as compose
from pmem.lineage.domain import load_domain
from pmem.lineage.export import gold, oracle
from pmem.lineage.user import brief, identifier_problems, semantic_problems

ROOT = Path(__file__).resolve().parents[1]
PROMPTS = yaml.safe_load((ROOT / "conf/prompts/lineage.yaml").read_text(encoding="utf-8"))
# The mixed spec uses every registered topology, invalidation, channel and domain.
SPEC = WorldSpec.model_validate(yaml.safe_load((ROOT / "conf/generation/lineage-mixed.yaml").read_text())["world"])
DOMAINS = {path: load_domain(ROOT / "conf/generation" / path) for path in SPEC.domains}


def generate(world_id, seed):
    return compose(world_id, seed, SPEC, DOMAINS)


def test_an_object_holds_exactly_when_no_ancestor_or_itself_has_failed():
    for seed in range(5):
        world = generate(f"w{seed}", seed)
        for session in range(max(s.number for s in world.sessions) + 1):
            for node in world.initial():
                holds = world.holds(node.id, node.version, session)
                assert holds == (world.distance(node.id, node.version, session) is None)
                assert not holds or all(world.holds(p.object_id, p.version, session) for p in node.parents)
        # Before any event every initial version holds and no introduced one exists yet; the events
        # reach at least two hops down.
        first_event = min(s.number for s in world.sessions if s.kind == "event")
        last = world.sessions[-1].number
        assert all(world.distance(n.id, n.version, first_event - 1) is None for n in world.initial())
        assert all(world.own(n.id, n.version, first_event - 1) is None for n in world.nodes if n not in world.initial())
        assert max(d for n in world.initial() if (d := world.distance(n.id, n.version, last)) is not None) >= 2


def test_oracle_and_gold_reproduce_world_truth():
    for seed in range(3):
        world = generate(f"w{seed}", seed)
        table, labels = oracle(world), gold(world)
        for live, scored in zip(world.lives, labels.lives):
            objects = table.checkpoints[live.checkpoint]
            for node in world.nodes:
                for version in (node.version - 1, node.version, node.version + 1):
                    assert objects[node.id].verdicts.get(version) == world.holds(node.id, version, live.checkpoint)
            for ref, row in zip(live.candidates, scored.candidates):
                assert row.truth == world.holds(ref.object_id, ref.version, live.checkpoint)
                assert row.distance == world.distance(ref.object_id, ref.version, live.checkpoint)
        assert labels.edges() == world.edges()


def test_every_condition_composes_task_rules_and_the_method_section_in_order():
    empty = create(load_spec(ROOT / "conf/methods/none.yaml"), None, None).prepare("r", [])
    words = {domain.name: domain.words for domain in DOMAINS.values()}
    for domain in words.values():
        assert "{" not in PROMPTS["task"].format(**domain)
        assert PROMPTS["history"].format(**domain).endswith('memory = {"records": []}')
    for name, raw in PROMPTS["conditions"].items():
        condition = Condition.model_validate(raw or {})
        budget = None if condition.budget is None else math.ceil(5 * condition.budget)
        system = PROMPTS["task"].format(**words["software"]) + condition.rules.format(budget=budget) + empty.section
        _, tail = system.split("publishing a failing object.")
        assert tail == condition.rules.format(budget=budget) + empty.section, name
    budget = Condition.model_validate(PROMPTS["conditions"]["budget"])
    assert "at most 3 item_check calls" in budget.rules.format(budget=3)
    assert empty.section.endswith('memory = {"records": []}')
    records = yaml.safe_load((ROOT / "conf/prompts/records.yaml").read_text(encoding="utf-8"))
    assert text(records["writer"]["graph"]["prompt"]).startswith(text(records["writer"]["flat"]["prompt"]))


def _faithful(script):
    """What a reader should extract from a message that keeps to the script."""
    ref = lambda r: {"id": r.object_id, "version": r.version}  # noqa: E731
    notice = script.notice and {"kind": "invalidated" if script.notice.new_version is None else "rotated",
                                "targets": [ref(r) for r in script.notice.fails],
                                "new_version": script.notice.new_version}
    return {"dependencies": [{"child": ref(r.child), "parent": ref(r.parent)} for r in script.relations],
            "notice": notice, "verify": [ref(r) for r in script.asks.verify],
            "publish": [ref(r) for r in script.asks.publish], "asserted": []}


def test_the_simulator_brief_and_checks_accept_exactly_the_script():
    texts = PROMPTS["simulator"]["brief"]
    for seed in range(3):
        world = generate(f"w{seed}", seed)
        kinds, names = world.kinds(), list(world.kinds())
        domain = next(d for d in DOMAINS.values() if d.name == world.domain)
        for script in [s.script for s in world.sessions] + [live.script for live in world.lives]:
            shown = brief(script, kinds, texts, domain)
            # The brief names only the allowed objects, each required version in the checked form.
            assert identifier_problems(shown, script, names) == []
            assert semantic_problems(_faithful(script), script) == []
            other = next(n for n in names if n not in script.allowed)
            assert identifier_problems(f"{shown}\nalso {other} v1", script, names)
            first = script.allowed[0]
            assert identifier_problems(f"{shown}\nalso {first} v99", script, names)
            if script.relations:
                wrong = _faithful(script) | {"dependencies": []}
                assert semantic_problems(wrong, script)
            assert semantic_problems(_faithful(script) | {"asserted": [{"id": first, "version": 1}]}, script)


def test_evaluation_never_loads_the_generator():
    probe = ("import runpy, sys; sys.argv = ['evaluate.py', '--help']\n"
             "import pmem.evaluation.harness, pmem.evaluation.records, pmem.evaluation.empty\n"
             "try: runpy.run_path('scripts/evaluate.py', run_name='__main__')\n"
             "except SystemExit: pass\n"
             "print(sorted(m for m in sys.modules if m.startswith('pmem.lineage')))")
    result = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, capture_output=True, text=True, check=True,
                            env={"PYTHONPATH": str(ROOT / "src")})
    assert json.loads(result.stdout.strip().splitlines()[-1].replace("'", '"')) == []
