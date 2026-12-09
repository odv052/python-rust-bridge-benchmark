"""The functions measured by bench.py do what they claim, and the kernels agree."""

import math
import random

import numpy as np
import pytest

import bridge
from bench import Params, cb_args, demo_data, random_words
from kernels import best_matches, kernel_np, kernel_py, levenshtein_py


def test_release_build():
    assert not bridge.DEBUG_BUILD


def test_noops_return_none():
    assert bridge.noop() is None
    assert bridge.noop_ints(1, 2) is None
    assert bridge.noop_float(1.5) is None
    assert bridge.noop_obj(object()) is None
    assert bridge.noop_struct(Params()) is None
    assert bridge.noop_detach() is None
    assert bridge.Thing().noop() is None


def test_returns():
    assert bridge.ret_float() == 1.5
    assert bridge.ret_tuple() == (1.5, 2, 3)


def test_argument_conversion_errors():
    with pytest.raises(TypeError):
        bridge.noop_ints("a", 2)
    with pytest.raises(OverflowError):
        bridge.noop_ints(2**70, 2)
    with pytest.raises(AttributeError):
        bridge.noop_struct(object())


def test_lists_round_trip():
    assert bridge.list_in_f64([1.0, 2.5]) == 2
    assert bridge.list_in_i64(list(range(10))) == 10
    assert bridge.list_out_f64(4) == [0.0, 1.0, 2.0, 3.0]
    assert bridge.list_out_i64(3) == [0, 1, 2]


def test_callbacks():
    calls = []
    bridge.call_n(lambda: calls.append(1), 5)
    assert len(calls) == 5
    assert bridge.call_n_args(cb_args, 4) == 6.0


def test_callback_exception_propagates():
    def boom():
        raise ZeroDivisionError("boom")

    with pytest.raises(ZeroDivisionError, match="boom"):
        bridge.call_n(boom, 3)


EDGE_CASES = [(100.0, 0.0), (100.0, 5.0), (100.0, -1.0), (100.0, -30.0), (10.0, -0.0), (250.0, 29.9)]


@pytest.mark.parametrize("x,y", EDGE_CASES)
def test_kernel_python_rust_numpy_agree(x, y):
    expected = kernel_py(x, y)
    assert bridge.kernel(x, y) == expected
    assert kernel_np(np.array([x]), np.array([y]))[0] == expected


def test_kernel_floor_is_hit():
    assert kernel_py(100.0, -30.0) == 0.015 * 100.0


def test_batch_and_data_agree_with_python():
    rng = np.random.default_rng(1)
    xs = rng.uniform(10.0, 300.0, 10_000).tolist()
    ys = rng.uniform(-30.0, 30.0, 10_000).tolist()
    expected = [kernel_py(x, y) for x, y in zip(xs, ys)]
    assert bridge.kernel_batch(xs, ys) == expected
    data = bridge.Data(xs, ys)
    assert len(data) == 10_000
    assert data.kernel() == expected
    # Plain left-to-right sum (Python's sum() uses compensated summation since 3.12).
    acc = 0.0
    for v in expected:
        acc += v
    assert data.kernel_sum() == acc
    assert math.isclose(data.kernel_sum(), sum(expected), rel_tol=1e-12)


def test_length_mismatch():
    with pytest.raises(ValueError):
        bridge.kernel_batch([1.0], [1.0, 2.0])
    with pytest.raises(ValueError):
        bridge.Data([1.0], [])


# ---------------------------------------------------------------- strings

NON_ASCII = ["İstanbul", "café", "naïve 🐍", "👍🏽", ""]


def test_string_stubs_return_none():
    for s in ["flaw", *NON_ASCII]:
        assert bridge.noop_str(s) is None
        assert bridge.noop_string(s) is None
        assert bridge.noop_two_str(s, s) is None


def test_string_returns():
    assert bridge.ret_str() == bridge.ret_string() == "lawn"
    assert bridge.ret_str_u() == bridge.ret_string_u() == "İstanbul"


def test_str_argument_type_errors():
    with pytest.raises(TypeError):
        bridge.noop_str(b"bytes")
    with pytest.raises(UnicodeEncodeError):
        bridge.noop_str("\ud800")  # lone surrogate: no UTF-8 form


def test_string_lists_round_trip():
    strs = ["flaw", *NON_ASCII]
    assert bridge.list_in_str(strs) == sum(len(s.encode()) for s in strs)
    assert bridge.list_in_chars(strs) == sum(len(s) for s in strs)
    assert bridge.Strings(strs).to_list() == strs
    with pytest.raises(TypeError):
        bridge.list_in_str("not a list")


# ---------------------------------------------------------------- Levenshtein

KNOWN = [("flaw", "lawn", 2), ("kitten", "sitting", 3), ("", "", 0), ("", "abc", 3), ("abc", "", 3),
         ("İstanbul", "Istanbul", 1), ("café", "cafe", 1), ("🐍a", "a🐍", 2)]


@pytest.mark.parametrize("a,b,d", KNOWN)
def test_levenshtein_known_pairs(a, b, d):
    assert levenshtein_py(a, b) == d
    assert bridge.levenshtein(a, b) == d
    assert bridge.levenshtein_pairs([a], [b]) == [d]


def test_levenshtein_random_sample():
    rng = random.Random(7)
    A, B = random_words(rng, 2_000, 0, 12), random_words(rng, 2_000, 0, 12)
    expected = [levenshtein_py(a, b) for a, b in zip(A, B)]
    assert [bridge.levenshtein(a, b) for a, b in zip(A, B)] == expected
    assert bridge.levenshtein_pairs(A, B) == expected


def test_ladder_steps():
    for a, b, _ in KNOWN:
        assert bridge.lev_chars(a, b) is None
        assert bridge.lev_chars_reserved(a, b) is None
        assert bridge.lev_chars_row(a, b) is None
        assert bridge.lev_signature(a, b) == len(b)
        assert bridge.zero_two_str(a, b) == 0


def test_levenshtein_pairs_length_mismatch():
    with pytest.raises(ValueError):
        bridge.levenshtein_pairs(["a"], [])


def test_best_matches_agree_with_demo_python():
    queries, candidates = demo_data(10, 200)
    expected = best_matches(queries, candidates)
    assert best_matches(queries, candidates, bridge.levenshtein) == expected
    assert bridge.best_matches(queries, candidates) == expected
    with pytest.raises(ValueError):
        bridge.best_matches(["a"], [])


# ---------------------------------------------------------------- sums


def test_rust_and_numpy_sums_agree():
    rng = np.random.default_rng(2)
    xa, ya = rng.uniform(10.0, 300.0, 100_000), rng.uniform(-30.0, 30.0, 100_000)
    data = bridge.Data(xa.tolist(), ya.tolist())
    assert math.isclose(data.kernel_sum(), float(kernel_np(xa, ya).sum()), rel_tol=1e-12)
