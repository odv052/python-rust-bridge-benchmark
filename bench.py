"""Micro-benchmarks of the Python <-> Rust boundary (PyO3).

    python bench.py           # full run
    python bench.py --quick   # fewer iterations, for a smoke test

Build first with `maturin develop --release`.

Four questions:
  1. Python -> Rust: what does one call cost, and what do arguments and results add?
  2. Rust -> Python: what does one callback cost?
  3. Data: what does copying a list across the boundary cost per element?
  4. Granularity: the same element-wise work done per element across the boundary,
     in one batch call, with data already in Rust, and with numpy.
  5. Anatomy of one per-pair Levenshtein call: what each part of the call costs.
"""

from __future__ import annotations

import argparse
import math
import os
import platform
import random
import subprocess
import sys
import timeit
from dataclasses import dataclass

import numpy as np

import bridge
from kernels import best_matches, kernel_np, kernel_py, levenshtein_py


# ---------------------------------------------------------------- Python references


def py_noop():
    pass


def py_noop_ints(a, b):
    pass


def py_noop_float(x):
    pass


def py_noop_obj(o):
    pass


def py_read10(p):
    # Reads ten attributes only. The Rust side (Params) also converts each to f64,
    # so this is a lower bound; py_read10f is the like-for-like reference.
    p.p0, p.p1, p.p2, p.p3, p.p4, p.p5, p.p6, p.p7, p.p8, p.p9


def py_read10f(p):
    # What the Rust side does for Params: read ten attributes and convert each to float.
    (float(p.p0), float(p.p1), float(p.p2), float(p.p3), float(p.p4),
     float(p.p5), float(p.p6), float(p.p7), float(p.p8), float(p.p9))


def py_noop_str(s):
    pass


def py_noop_two_str(a, b):
    pass


def py_ret_float():
    return 1.5


def py_ret_tuple():
    return 1.5, 2, 3


def py_ret_str():
    return "lawn"


def py_ret_str_u():
    return "İstanbul"


class PyThing:
    def noop(self):
        pass


@dataclass(frozen=True)
class Params:
    p0: float = 0.0
    p1: float = 1.0
    p2: float = 2.0
    p3: float = 3.0
    p4: float = 4.0
    p5: float = 5.0
    p6: float = 6.0
    p7: float = 7.0
    p8: float = 8.0
    p9: float = 9.0


def py_call_n(f, n):
    for _ in range(n):
        f()


def py_call_n_args(f, n):
    acc = 0.0
    for i in range(n):
        acc += f(1.5, i)
    return acc


def cb_noop():
    pass


def cb_args(x, i):
    return x


# ---------------------------------------------------------------- timing


def cpu_name() -> str:
    if sys.platform == "darwin":
        try:
            return subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
        except (OSError, subprocess.CalledProcessError):
            pass
    elif sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo") as f:
                for line in f:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine()


class Timer:
    def __init__(self, repeat: int, scale: float):
        self.repeat = repeat
        self.scale = scale
        self.ns = dict(globals())
        self.loop_ns = 0.0
        self.loop_ns = self.per_call("pass", 1_000_000, net=False)

    def per_call(self, stmt: str, number: int, net: bool = True, setup: str = "pass") -> float:
        """Best-of-repeat time of `stmt` in ns, minus the empty timeit loop."""
        number = max(1, int(number * self.scale))
        t = timeit.Timer(stmt, setup=setup, globals=self.ns)
        best = min(t.repeat(repeat=self.repeat, number=number)) / number * 1e9
        return best - self.loop_ns if net else best

    def once(self, stmt: str, setup: str = "pass") -> float:
        """Best-of-repeat time of one execution of `stmt`, in ns (no loop correction)."""
        t = timeit.Timer(stmt, setup=setup, globals=self.ns)
        return min(t.repeat(repeat=self.repeat, number=1)) * 1e9


def fmt_ns(ns: float) -> str:
    if ns >= 1e6:
        return f"{ns / 1e6:.1f} ms"
    if ns >= 1e4:
        return f"{ns / 1e3:.1f} µs"
    if ns >= 100:
        return f"{ns:.0f} ns"
    return f"{ns:.1f} ns"


def table(headers: list[str], rows: list[list[str]]) -> str:
    widths = [max(len(h), *(len(r[i]) for r in rows)) for i, h in enumerate(headers)]
    line = lambda cells: "| " + " | ".join(c.ljust(w) for c, w in zip(cells, widths)) + " |"  # noqa: E731
    return "\n".join([line(headers), "|" + "|".join("-" * (w + 2) for w in widths) + "|", *map(line, rows)])


# ---------------------------------------------------------------- sections


def section_calls(T: Timer):
    # Rust functions bound to global names, like the Python references: no module
    # attribute lookup inside the timed statement.
    T.ns.update(p=Params(), o=object(), thing=bridge.Thing(), pything=PyThing(), x=100.0, y=5.0,
                w="flaw", w2="lawn", u="İstanbul", u2="Üsküdar")
    T.ns.update({f"rs_{name}": getattr(bridge, name) for name in (
        "noop", "noop_ints", "noop_float", "noop_obj", "noop_struct", "ret_float", "ret_tuple", "noop_detach",
        "kernel", "noop_str", "noop_two_str", "noop_string", "ret_str", "ret_str_u", "ret_string", "ret_string_u")})
    n = 2_000_000
    cases = [
        ("No arguments, returns None", "py_noop()", "rs_noop()"),
        ("Two ints", "py_noop_ints(1, 2)", "rs_noop_ints(1, 2)"),
        ("One float", "py_noop_float(1.5)", "rs_noop_float(1.5)"),
        ("Any object, no conversion", "py_noop_obj(o)", "rs_noop_obj(o)"),
        ("Object with 10 float attributes: Python reads only", "py_read10(p)", None),
        ("Object with 10 float attributes: read and convert to float", "py_read10f(p)", "rs_noop_struct(p)"),
        ("Method on an instance", "pything.noop()", "thing.noop()"),
        ("Returns a float", "py_ret_float()", "rs_ret_float()"),
        ("Returns a tuple (float, int, int)", "py_ret_tuple()", "rs_ret_tuple()"),
        ("Release and retake the GIL (py.detach)", None, "rs_noop_detach()"),
        ("kernel(x, y): two floats in, float out (section 4 kernel)", "kernel_py(x, y)", "rs_kernel(x, y)"),
        ("One str → &str, ASCII 'flaw'", "py_noop_str(w)", "rs_noop_str(w)"),
        ("One str → &str, non-ASCII 'İstanbul' (UTF-8 cached)", "py_noop_str(u)", "rs_noop_str(u)"),
        ("Two str → &str, &str, ASCII", "py_noop_two_str(w, w2)", "rs_noop_two_str(w, w2)"),
        ("Two str → &str, &str, non-ASCII (UTF-8 cached)", "py_noop_two_str(u, u2)", "rs_noop_two_str(u, u2)"),
        ("One str → String (owned, allocates), ASCII", None, "rs_noop_string(w)"),
        ("One str → String (owned, allocates), non-ASCII (cached)", None, "rs_noop_string(u)"),
        ("Returns a str: &'static str, ASCII", "py_ret_str()", "rs_ret_str()"),
        ("Returns a str: &'static str, non-ASCII", "py_ret_str_u()", "rs_ret_str_u()"),
        ("Returns a str: String, ASCII", "py_ret_str()", "rs_ret_string()"),
        ("Returns a str: String, non-ASCII", "py_ret_str_u()", "rs_ret_string_u()"),
    ]
    rows = []
    for name, py_stmt, rs_stmt in cases:
        py = fmt_ns(T.per_call(py_stmt, n)) if py_stmt else "—"
        rs = fmt_ns(T.per_call(rs_stmt, n)) if rs_stmt else "—"
        rows.append([name, py, rs])
    print("## 1. Python → Rust: one call\n")
    print("Time per call, empty timeit loop subtracted. The Python column is a pure Python")
    print("function doing the same nothing, for reference.\n")
    print(table(["Call", "Python function", "Rust function (PyO3)"], rows))
    print()
    print("A Python function that returns a str literal returns the same constant object;")
    print("Rust builds a new Python str from UTF-8 on every call.\n")


def section_fresh_str(T: Timer):
    # CPython builds the UTF-8 form of a non-ASCII str on first request and caches it in
    # the object; an ASCII str is its own UTF-8. Each repeat gets a list of new str objects
    # (built in setup, `head + tail` gives a new object without the cache); "cached" warms
    # every object once in setup. Time of one pass over the list, minus an empty pass.
    n = int(200_000 * T.scale)
    T.ns.update(n_fresh=n, rs_noop_str=bridge.noop_str, rs_noop_string=bridge.noop_string)
    rows = []
    for name, word in [("ASCII 'flaw'", "flaw"), ("non-ASCII 'İstanbul'", "İstanbul")]:
        setup = f"head, tail = {word[:-1]!r}, {word[-1]!r}\nfresh = [head + tail for _ in range(n_fresh)]"
        warm = setup + "\nfor s in fresh: rs_noop_str(s)"
        empty = T.once("for s in fresh: pass", setup)

        def per_call(f: str, setup: str) -> str:
            return fmt_ns((T.once(f"for s in fresh: {f}(s)", setup) - empty) / n)

        rows.append([name, per_call("py_noop_str", setup),
                     per_call("rs_noop_str", setup), per_call("rs_noop_str", warm),
                     per_call("rs_noop_string", setup), per_call("rs_noop_string", warm)])
    print("### 1b. str argument: first call on a new str object vs UTF-8 already cached\n")
    print(f"Time per call over a list of {n:,} new str objects, an empty loop over the same")
    print("list subtracted. \"Fresh\": each object is passed to Rust for the first time.")
    print("\"Cached\": every object was passed once before timing.\n")
    print(table(["Argument", "Python function", "&str, fresh", "&str, cached", "String, fresh", "String, cached"], rows))
    print()


def section_callbacks(T: Timer):
    n = int(1_000_000 * T.scale)
    T.ns.update(n=n)
    rows = []
    for name, py_stmt, rs_stmt in [
        ("f() → None", "py_call_n(cb_noop, n)", "bridge.call_n(cb_noop, n)"),
        ("f(1.5, i) → float, summed", "py_call_n_args(cb_args, n)", "bridge.call_n_args(cb_args, n)"),
        ("f = float builtin, f() → 0.0", "py_call_n(float, n)", "bridge.call_n(float, n)"),
    ]:
        py = T.once(py_stmt) / n
        rs = T.once(rs_stmt) / n
        rows.append([name, fmt_ns(py), fmt_ns(rs)])
    print("## 2. Rust → Python: one callback\n")
    print(f"Time per call of a Python callable, {n:,} calls in a loop. Left: the loop is in")
    print("Python. Right: the loop is in Rust (PyO3 `call0` / `call1` + `extract`).\n")
    print(table(["Callback", "Loop in Python", "Loop in Rust"], rows))
    print()


def section_data(T: Timer):
    size = 100_000
    rng = random.Random(0)
    strs = random_words(rng, size, 8, 12)
    T.ns.update(fl=[float(i) for i in range(size)], il=list(range(size)), size=size,
                strs=strs, rs_strs=bridge.Strings(strs))
    rows = []
    for name, stmt in [
        ("list[float] → Vec<f64>", "bridge.list_in_f64(fl)"),
        ("list[int] → Vec<i64>", "bridge.list_in_i64(il)"),
        ("Vec<f64> → list[float]", "bridge.list_out_f64(size)"),
        ("Vec<i64> → list[int]", "bridge.list_out_i64(size)"),
        ("Reference: list(fl) in Python (copy of pointers)", "list(fl)"),
        ("Reference: [float(i) for i in range(n)] in Python", "[float(i) for i in range(size)]"),
        ("list[str] → Vec<String>, ASCII 8–12 chars", "bridge.list_in_str(strs)"),
        ("list[str] → Vec<String> → Vec<Vec<char>> (in Rust)", "bridge.list_in_chars(strs)"),
        ("Vec<String> → list[str] (held in Rust, no Rust allocation)", "rs_strs.to_list()"),
        ("Reference: list(strs) in Python (copy of pointers)", "list(strs)"),
    ]:
        rows.append([name, fmt_ns(T.once(stmt) / size)])
    print("## 3. Data across the boundary\n")
    print(f"Time per element for a list of {size:,} elements, best of {T.repeat}.\n")
    print(table(["Conversion", "Per element"], rows))
    print()


def section_granularity(T: Timer):
    size = int(1_000_000 * T.scale)
    rng = np.random.default_rng(0)
    xa = rng.uniform(10.0, 300.0, size)
    ya = rng.uniform(-30.0, 30.0, size)
    xs, ys = xa.tolist(), ya.tolist()
    data = bridge.Data(xs, ys)
    T.ns.update(xs=xs, ys=ys, xa=xa, ya=ya, data=data, kernel_rs=bridge.kernel)

    expected = [kernel_py(x, y) for x, y in zip(xs, ys)]
    checks = {
        "rust per element": [bridge.kernel(x, y) for x, y in zip(xs, ys)],
        "rust batch": bridge.kernel_batch(xs, ys),
        "rust data": data.kernel(),
        "numpy": kernel_np(xa, ya).tolist(),
    }
    for name, got in checks.items():
        if got != expected:
            raise SystemExit(f"granularity: '{name}' differs from pure Python")
    # np.sum adds pairwise, Rust's .sum() left to right: equal only up to rounding.
    rs_sum, np_sum = data.kernel_sum(), float(kernel_np(xa, ya).sum())
    if not math.isclose(rs_sum, np_sum, rel_tol=1e-12):
        raise SystemExit(f"granularity: Rust sum {rs_sum!r} and numpy sum {np_sum!r} differ")

    cases = [
        ("Pure Python loop", "[kernel_py(x, y) for x, y in zip(xs, ys)]"),
        ("Python loop, Rust kernel per element", "[kernel_rs(x, y) for x, y in zip(xs, ys)]"),
        ("One Rust call: lists in, list out", "bridge.kernel_batch(xs, ys)"),
        ("Data already in Rust, list out", "data.kernel()"),
        ("Data already in Rust, compute only (sum)", "data.kernel_sum()"),
        ("numpy: lists in, list out", "kernel_np(np.asarray(xs), np.asarray(ys)).tolist()"),
        ("numpy: arrays already built, array out", "kernel_np(xa, ya)"),
        ("numpy: arrays already built, sum", "kernel_np(xa, ya).sum()"),
    ]
    totals = [T.once(stmt) for _, stmt in cases]
    base = totals[0]
    rows = [
        [name, fmt_ns(total), fmt_ns(total / size), f"{base / total:.1f}×"]
        for (name, _), total in zip(cases, totals)
    ]
    print("## 4. Granularity: where the boundary eats the win\n")
    print(f"The same element-wise kernel (a few flops, one branch) on {size:,} elements.")
    print("All list and array variants return bit-identical results; the Rust and numpy sums")
    print("agree within rel_tol=1e-12 (numpy sums pairwise, Rust left to right). Checked")
    print("before timing.\n")
    print(table(["Variant", "Total", "Per element", "Speedup"], rows))
    print()


def random_words(rng: random.Random, n: int, lo: int, hi: int) -> list[str]:
    """n random lowercase ASCII words, lengths lo..hi."""
    letters = "abcdefghijklmnopqrstuvwxyz"
    return ["".join(rng.choices(letters, k=rng.randint(lo, hi))) for _ in range(n)]


# The demo's data (odv052/python-rust-demo, bench.py): names, queries are names with typos.
FIRST = ["Ahmet", "Ayşe", "Mehmet", "Zeynep", "Mustafa", "Elif", "Emre", "Selin",
         "Anna", "James", "María", "Lukas", "Sofia", "Noah", "Chloé", "Dmitry"]
LAST = ["Yılmaz", "Kaya", "Demir", "Şahin", "Çelik", "Öztürk", "Aydın", "Doğan",
        "Smith", "García", "Müller", "Rossi", "Novak", "Dubois", "Ivanova", "Kim"]
LETTERS = "abcdefghijklmnopqrstuvwxyzçğıöşü"


def add_typo(word, rng):
    """Insert, delete or substitute one random character."""
    i = rng.randrange(len(word))
    kind = rng.choice(["insert", "delete", "substitute"])
    if kind == "insert":
        return word[:i] + rng.choice(LETTERS) + word[i:]
    if kind == "delete":
        return word[:i] + word[i + 1:]
    return word[:i] + rng.choice(LETTERS) + word[i + 1:]


def demo_data(n_queries, n_candidates, seed=2026):
    rng = random.Random(seed)
    candidates = [f"{rng.choice(FIRST)} {rng.choice(LAST)} {rng.randint(1, 999)}" for _ in range(n_candidates)]
    queries = []
    for _ in range(n_queries):
        query = rng.choice(candidates)
        for _ in range(rng.randint(1, 3)):
            query = add_typo(query, rng)
        queries.append(query)
    return queries, candidates


LADDER = [
    ("0", "Python loop alone", "for a, b in pairs: pass"),
    ("1", "+ call, no arguments: noop()", "for a, b in pairs: rs_noop()"),
    ("2", "+ two str → &str: noop_two_str(a, b)", "for a, b in pairs: rs_noop_two_str(a, b)"),
    ("3", "+ both to Vec<char>", "for a, b in pairs: rs_lev_chars(a, b)"),
    ("4", "+ row buffer Vec<usize> of len(b) + 1", "for a, b in pairs: rs_lev_chars_row(a, b)"),
    ("5", "+ return a usize (per-pair signature, no distance)", "for a, b in pairs: rs_lev_signature(a, b)"),
    ("6", "+ the Levenshtein distance: levenshtein(a, b)", "for a, b in pairs: rs_levenshtein(a, b)"),
    ("7", "Batch: levenshtein_pairs(A, B), buffer reused", "levenshtein_pairs(A, B)"),
    ("3′", "Aside: step 3 with Vec::with_capacity(len) (increment over step 2)",
     "for a, b in pairs: rs_lev_chars_reserved(a, b)"),
]


def section_levenshtein(T: Timer):
    size = int(1_000_000 * T.scale)
    T.ns.update({f"rs_{name}": getattr(bridge, name) for name in (
        "noop", "noop_two_str", "lev_chars", "lev_chars_row", "lev_signature", "levenshtein",
        "lev_chars_reserved")})
    T.ns.update(levenshtein_pairs=bridge.levenshtein_pairs)
    print("## 5. Anatomy of one per-pair Levenshtein call\n")
    print(f"{size:,} pairs of random lowercase ASCII words, called from the same Python loop.")
    print("Each step adds exactly one thing to the previous one. Steps 6 and 7 return the")
    print("same distances as a pure Python Levenshtein for every pair (checked before timing).\n")
    for lo, hi in [(8, 12), (3, 6)]:
        rng = random.Random(lo)
        A, B = random_words(rng, size, lo, hi), random_words(rng, size, lo, hi)
        pairs = list(zip(A, B))
        T.ns.update(A=A, B=B, pairs=pairs)

        expected = [levenshtein_py(a, b) for a, b in pairs]
        if [bridge.levenshtein(a, b) for a, b in pairs] != expected:
            raise SystemExit("levenshtein: per-pair Rust differs from pure Python")
        if bridge.levenshtein_pairs(A, B) != expected:
            raise SystemExit("levenshtein: batch Rust differs from pure Python")
        if [bridge.lev_signature(a, b) for a, b in pairs] != [len(b) for b in B]:
            raise SystemExit("levenshtein: lev_signature does not return len(b)")

        rows, prev, per_step = [], None, {}
        for step, name, stmt in LADDER:
            total = T.once(stmt)
            per = per_step[step] = total / size
            if step == "7":
                inc = "—"
            elif step == "3′":
                inc = f"{per - per_step['2']:+.1f} ns"
            else:
                inc = "—" if prev is None else f"{per - prev:+.1f} ns"
                prev = per
            rows.append([step, name, fmt_ns(total), fmt_ns(per), inc])
        print(f"### Words of {lo}–{hi} letters\n")
        print(table(["Step", "What it adds", "Total", "Per pair", "Increment"], rows))
        print()

    # The demo's own loop: generator + tuple + min(key=lambda) around every distance call.
    nq, nc = max(1, int(800 * T.scale)), 1_000
    queries, candidates = demo_data(nq, nc)
    T.ns.update(queries=queries, candidates=candidates, best_matches=best_matches,
                rs_best_matches=bridge.best_matches, rs_zero_two_str=bridge.zero_two_str,
                rs_levenshtein=bridge.levenshtein, rs_lev_signature=bridge.lev_signature)
    sample = queries[:20]
    expected = best_matches(sample, candidates)
    if best_matches(sample, candidates, bridge.levenshtein) != expected or bridge.best_matches(sample, candidates) != expected:
        raise SystemExit("levenshtein: demo variants differ from pure Python")
    cases = [
        ("Demo loop, Rust zero_two_str(a, b) → 0", "best_matches(queries, candidates, rs_zero_two_str)"),
        ("Demo loop, Rust lev_signature (step 5: no distance)", "best_matches(queries, candidates, rs_lev_signature)"),
        ("Demo loop, Rust levenshtein (demo: \"Rust, per pair\")", "best_matches(queries, candidates, rs_levenshtein)"),
        ("One call best_matches (demo: \"Rust, batch\")", "rs_best_matches(queries, candidates)"),
    ]
    n_pairs = nq * nc
    totals = [T.once(stmt) for _, stmt in cases]
    batch = totals[-1]
    rows = [[name, fmt_ns(t), fmt_ns(t / n_pairs), f"{(t - batch) / n_pairs:+.1f} ns"]
            for (name, _), t in zip(cases, totals)]
    print("### The demo's per-pair loop\n")
    print(f"The demo's data and loop: {nq:,} queries × {nc:,} candidates ({n_pairs:,} pairs), names like")
    print("\"Ayşe Kaya 123\" with typos; per pair, `best_match` runs a generator step, builds a")
    print("tuple and calls `lambda pair: pair[1]` from `min`. The batch call converts the")
    print("candidates to Vec<char> once. Results checked against pure Python on 20 queries.\n")
    print(table(["Variant", "Total", "Per pair", "Per pair over batch"], rows))
    print()


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--quick", action="store_true", help="10x fewer iterations")
    p.add_argument("--repeat", type=int, default=7, help="best of N repeats")
    args = p.parse_args()

    print("# Python ↔ Rust boundary benchmark\n")
    print(f"Machine: {cpu_name()}, {os.cpu_count()} cores, {platform.system()} {platform.machine()}")
    gil = "" if getattr(sys, "_is_gil_enabled", lambda: True)() else ", free-threaded"
    abi = "abi3 (stable ABI, py312)" if bridge.ABI3 else f"version-specific ABI (cp{sys.version_info[0]}{sys.version_info[1]})"
    print(f"Python {platform.python_version()}{gil}; module built with {abi}")
    if bridge.DEBUG_BUILD:
        print("\nWARNING: bridge is a DEBUG build; run `maturin develop --release`.")
    print()

    T = Timer(repeat=args.repeat, scale=0.1 if args.quick else 1.0)
    print(f"Empty timeit loop: {T.loop_ns:.1f} ns per iteration (subtracted in section 1).\n")
    section_calls(T)
    section_fresh_str(T)
    section_callbacks(T)
    section_data(T)
    section_granularity(T)
    section_levenshtein(T)


if __name__ == "__main__":
    main()
