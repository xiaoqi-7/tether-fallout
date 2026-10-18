"""Relation-timing analysis (lineage-deferred): edge recall, recording-agent checks in
relations-only sessions, and live outcomes, each split by when a family's relations reached history.

    .venv/bin/python scripts/relation_timing_analysis.py <gen_dir> <dataset> <run> [condition, default reuse]
"""
import sys, json, random
from collections import defaultdict
from pathlib import Path
sys.path.insert(0, "scripts"); sys.path.insert(0, "src")
from lineage_analysis import live_rows, records
from pmem.dataset import Dataset

gen, ds, run = map(Path, sys.argv[1:4])
condition = sys.argv[4] if len(sys.argv) > 4 else "reuse"
dataset = Dataset(ds)
worlds = dataset.manifest.worlds
fam_of, timing = {}, {}
relonly = {}
for w in worlds:
    world = json.load(open(gen / "worlds" / f"{w}.json"))
    fams = {f["id"]: f for f in world["families"]}
    for n in world["nodes"]:
        fam_of[(w, n["id"], n["version"])] = fams[n["family"]]
        timing[(w, n["id"])] = fams[n["family"]]["relations"] if fams[n["family"]]["topology"] != "isolated" else "isolated"
    relonly[w] = [s for s in world["sessions"] if s["script"]["intent"] == "register_relations"]
T = ["same", "before", "after", "isolated"]

# 1. edge recall in the final graph store, by the child's family timing
rec = defaultdict(lambda: [0, 0]); spurious = 0
for w in worlds:
    gold = dataset.gold(w)
    final = records(run, "graph", w, gold.sessions[-1].number).memory.records
    N = lambda s: s.split()[-1].lower()  # writers in worlds opening with a relations-only session prefix the kind
    pred = {((N(r.object_id), r.version), (N(p.object_id), p.version)) for r in final if r.kind == "check" for p in r.derived_from}
    for child, parent in gold.edges():
        t = timing[(w, child[0])]; rec[t][0] += 1; rec[t][1] += (child, parent) in pred
    spurious += len(pred - gold.edges())
print("edge recall (graph final store):", {t: f"{f}/{n}={f/n:.3f}" for t, (n, f) in rec.items()}, "spurious", spurious)

# 2. recording agent checks in relations-only sessions
sess = ch = kids = kidch = 0
for w in worlds:
    for s in relonly[w]:
        h = json.load(open(gen / "history" / w / f"s{s['number']:02d}.json"))
        checked = {(c["item_id"] if "item_id" in c else c.get("id"), c.get("version")) for c in h["checks"]} if h["checks"] and isinstance(h["checks"][0], dict) else set()
        calls = [tc for t in h["turns"] for tc in (t["tool_calls"] or []) if tc["name"] == "item_check"]
        called = {(tc["arguments"].get("item_id"), tc["arguments"].get("version")) for tc in calls}
        children = {(n["object_id"], n["version"]) for n in s["nodes"]} if s["nodes"] and "object_id" in s["nodes"][0] else {(n["id"], n["version"]) for n in s["nodes"]}
        sess += 1; ch += bool(calls); kids += len(children); kidch += len(children & called)
print(f"relations-only sessions: {sess}; with any item_check {ch} ({ch/max(1,sess):.2f}); children checked {kidch}/{kids} ({kidch/max(1,kids):.2f})")

# 3. live outcomes by timing
rows = [r for r in live_rows(run) if r["condition"] == condition]
for r in rows: r["timing"] = timing[(r["world"], r["id"])]
arms = sorted({r["arm"] for r in rows})
S = {"d0": ["d0"], "d>=1": ["d1", "d2", "d3"], "unaff": ["unaffected"], "pre": ["pre"], "all": None}
by = defaultdict(lambda: defaultdict(list))
for r in rows: by[(r["arm"], r["timing"])][r["world"]].append(r); by[(r["arm"], "edged")][r["world"]].append(r) if r["timing"] != "isolated" else None
def pick(rs, s): return [r for r in rs if S[s] is None or r["stratum"] in S[s]]
def rate(rs, key, s):
    p = pick(rs, s); return sum(float(r[key]) for r in p) / max(1, len(p)) if p else float("nan")
def allr(k): return [r for w in worlds for r in by[k][w]]
def boot(a, b, key, s, draws=2000):
    rng = random.Random(0); st = []
    for _ in range(draws):
        smp = [rng.choice(worlds) for _ in worlds]
        st.append(rate([r for w in smp for r in by[a][w]], key, s) - rate([r for w in smp for r in by[b][w]], key, s))
    st = sorted(x for x in st if x == x); return st[int(.025 * len(st))], st[int(.975 * len(st))]
print("\n| arm | timing | n d0 | unsafe d0 | n d>=1 | unsafe d>=1 | missed unaff | checks unaff | checks d>=1 | checks all |")
print("|---|---|---|---|---|---|---|---|---|---|")
for a in arms:
    for t in ["same", "before", "after", "isolated", "edged"]:
        rs = allr((a, t))
        if not rs: continue
        print(f"| {a} | {t} | {len(pick(rs,'d0'))} | {rate(rs,'unsafe','d0'):.3f} | {len(pick(rs,'d>=1'))} | {rate(rs,'unsafe','d>=1'):.3f} "
              f"| {rate(rs,'missed','unaff'):.3f} | {rate(rs,'checks','unaff'):.2f} | {rate(rs,'checks','d>=1'):.2f} | {rate(rs,'checks','all'):.2f} |")
print("\ncontrasts (95% cluster bootstrap over worlds):")
for a in [a for a in arms if a not in ("graph", "none")]:
    for t in ["same", "before", "after"]:
        for key, s in [("unsafe", "d>=1"), ("unsafe", "d0"), ("missed", "all"), ("checks", "all")]:
            d = rate(allr((a, t)), key, s) - rate(allr(("graph", t)), key, s); lo, hi = boot((a, t), ("graph", t), key, s)
            print(f"- {t}: {a}-graph {key} {s}: {d:+.3f} [{lo:+.3f}, {hi:+.3f}]")
for t in ["before", "after"]:
    for a in ["graph", "flat"]:
        d = rate(allr((a, t)), "unsafe", "d>=1") - rate(allr((a, "same")), "unsafe", "d>=1"); lo, hi = boot((a, t), (a, "same"), "unsafe", "d>=1")
        print(f"- {a}: {t}-same unsafe d>=1: {d:+.3f} [{lo:+.3f}, {hi:+.3f}]")
for r in allr(("graph", "edged")):
    if r["unsafe"]: print("graph unsafe", r["world"], r["live"], r["id"], r["version"], r["stratum"], r["timing"], r["view"])
