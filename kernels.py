"""The element-wise kernel in pure Python and numpy, and Levenshtein in pure Python.

Same formula and order of operations as `kernel` in src/lib.rs, so all three
versions return bit-identical results.
"""

import numpy as np


def kernel_py(x: float, y: float) -> float:
    e = 0.15 * x + (y * 5.177 if y >= 0.0 else y * 3.106)
    floor = 0.015 * x
    return e if e > floor else floor


def kernel_np(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    e = 0.15 * x + np.where(y >= 0.0, y * 5.177, y * 3.106)
    floor = 0.015 * x
    return np.where(e > floor, e, floor)


# ---------------------------------------------------------------- Levenshtein
# Same code as `py_impl.py` in the demo repo (odv052/python-rust-demo).


def levenshtein_py(a: str, b: str) -> int:
    """Levenshtein distance over Unicode characters"""
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        curr = [i]
        for j, cb in enumerate(b, start=1):
            cost = ca != cb
            curr.append(min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost))
        prev = curr
    return prev[-1]


def best_match(query, candidates, distance):
    """Closest candidate to `query`; the first one wins on ties"""
    scored = ((c, distance(query, c)) for c in candidates)
    return min(scored, key=lambda pair: pair[1])


def best_matches(queries, candidates, distance=levenshtein_py):
    """For each query, return (best_match, distance)"""
    return [best_match(q, candidates, distance) for q in queries]
