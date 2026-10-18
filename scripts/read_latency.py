"""Read-side latency of a method: for every live of one arm, the harness's two read steps (load
the store checkpoint, prepare the memory section) timed apart, one request at a time. A method has
no LLM client on the read side, so nothing is called; the section is the one the live run served.

    .venv/bin/python scripts/read_latency.py <run> <dataset> <method> <out.jsonl>

Graphiti deletes its server-side graph inside prepare; that is timed as drop_ms. A records method
with edges also times its withdrawal pass alone (withdrawn_ms). Needs FalkorDB for graphiti.
"""
import json, sys, time
from pathlib import Path
sys.path.insert(0, "src")
from pmem.dataset import Dataset
from pmem.evaluation.methods import create
from pmem.evaluation.harness import store

run, ds, arm, out = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4])
dataset = Dataset(ds)
spec = json.loads((run / "stores" / arm / "method.json").read_text())  # the spec the run used
done = set()
if out.exists():
    done = {json.loads(l)["live"] for l in out.read_text().splitlines() if l.strip()}
warm = False
with out.open("a") as f:
    for world in dataset.manifest.worlds:
        directory = store(run, arm, world)
        for lt in dataset.lives(world).lives:
            if lt.live_id in done:
                continue
            if not warm:  # model and index initialisation, once per process, not timed
                m = create(spec, None, directory); m.load(directory / f"after-{lt.checkpoint:02d}")
                m.prepare(lt.request, lt.candidates); warm = True
            t0 = time.perf_counter(); m = create(spec, None, directory)
            t1 = time.perf_counter(); m.load(directory / f"after-{lt.checkpoint:02d}")
            dropped = []
            if hasattr(m, "drop"):  # graphiti deletes its server-side graph inside prepare; time that apart
                inner_drop = m.drop
                def timed_drop(inner_drop=inner_drop):
                    s0 = time.perf_counter(); inner_drop(); dropped.append((time.perf_counter() - s0) * 1e3)
                m.drop = timed_drop
            t2 = time.perf_counter(); p = m.prepare(lt.request, lt.candidates)
            t3 = time.perf_counter()
            row = {"arm": arm, "world": world, "live": lt.live_id, "create_ms": (t1 - t0) * 1e3,
                   "load_ms": (t2 - t1) * 1e3, "prepare_ms": (t3 - t2) * 1e3, "section_chars": len(p.section)}
            if dropped:
                row["drop_ms"] = sum(dropped)
            inner = getattr(m, "memory", None)
            if getattr(inner, "graph", False):  # Tether's read-time traversal on its own
                t4 = time.perf_counter(); inner.withdrawn(); row["withdrawn_ms"] = (time.perf_counter() - t4) * 1e3
                row["records"] = len(inner.records)
            f.write(json.dumps(row) + "\n"); f.flush()
print("READTIME DONE", arm, flush=True)
