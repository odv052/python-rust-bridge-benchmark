# Report: the cost of the Python ↔ Rust boundary

`bench.py` results and conclusions drawn from them. How to run it is in the [README](README.md).

## Method

- **Section 1:** `timeit`, 2 million calls, best of 7 repeats, cost of the empty `timeit` loop (~2–3 ns) subtracted. Rust functions are bound to global names, like the Python references, so the module attribute lookup is not part of the measurement.
- **Section 1b:** each repeat builds a list of 200 thousand new `str` objects in `setup` (`head + tail`, so every object is new and has no cached UTF-8 form); one pass `for s in fresh: f(s)` is timed and an empty pass over the same list is subtracted. "Cached" passes every object to Rust once in `setup` before timing.
- **Sections 2–5:** one call containing a loop of 1 million iterations (section 3: a list of 100 thousand elements; the demo table in section 5: 800 thousand pairs); best of 7 repeats; result divided by the number of iterations. With 1 million iterations, the total in milliseconds equals the per-element time in nanoseconds.
- **Checked before timing:** all list and array variants in section 4 return bit-identical results; the Rust and numpy sums agree within `rel_tol=1e-12` (numpy sums pairwise, Rust left to right, so the last bits may differ). In section 5, the per-pair and batch Levenshtein return the same distance as pure Python for every one of the 1 million pairs; the demo variants match pure Python on 20 queries × 1000 candidates. The formulas in Python, numpy and Rust are written in the same order.

## Results

Apple M4 Pro, 14 cores, macOS arm64, Python 3.14.2 (with GIL), PyO3 0.30.1, release build with LTO.
Raw script output: [`results/abi3.md`](results/abi3.md) (stable ABI) and [`results/cp314.md`](results/cp314.md) (built for 3.14). The Python columns come from the abi3 run; in the cp314 run they are within ~1 ns.

### 1. Python → Rust: one call

| Call | Python function | Rust, abi3 | Rust, cp314 |
|---|---|---|---|
| [No arguments, returns None](src/lib.rs#L56-L58) | 7.6 ns | 8.2 ns | 6.9 ns |
| [Two `int`s](src/lib.rs#L60-L63) | 9.7 ns | 17.2 ns | 16.1 ns |
| [One `float`](src/lib.rs#L65-L68) | 8.5 ns | 12.9 ns | 11.4 ns |
| [Any object, no conversion](src/lib.rs#L70-L73) | 9.1 ns | 12.9 ns | 11.4 ns |
| Object with 10 float attributes: Python reads only | 42.7 ns | — | — |
| [Object with 10 float attributes: read and convert to `float`](src/lib.rs#L90-L108) | 114 ns | 115 ns | 99.9 ns |
| [Method on an instance](src/lib.rs#L152-L164) | 8.8 ns | 7.0 ns | 6.0 ns |
| [Returns a `float`](src/lib.rs#L116-L120) | 7.6 ns | 12.9 ns | 12.6 ns |
| [Returns a tuple `(float, int, int)`](src/lib.rs#L122-L126) | 7.7 ns | 27.0 ns | 23.4 ns |
| [Release and retake the GIL (`py.detach`)](src/lib.rs#L110-L114) | — | 30.0 ns | 29.5 ns |
| [`kernel(x, y)`: two `float`s in, `float` out](src/lib.rs#L244-L248) (section 4 kernel; Python: [`kernel_py`](kernels.py#L10-L13)) | 41.6 ns | 20.3 ns | 19.0 ns |
| [One `str` → `&str`](src/lib.rs#L75-L78), ASCII `'flaw'` | 9.0 ns | 16.1 ns | 12.8 ns |
| [One `str` → `&str`](src/lib.rs#L75-L78), non-ASCII `'İstanbul'` (UTF-8 cached) | 8.9 ns | 16.5 ns | 13.4 ns |
| [Two `str` → `&str, &str`](src/lib.rs#L80-L83), ASCII | 10.5 ns | 19.8 ns | 16.9 ns |
| [Two `str` → `&str, &str`](src/lib.rs#L80-L83), non-ASCII (UTF-8 cached) | 10.4 ns | 20.9 ns | 17.8 ns |
| [One `str` → `String`](src/lib.rs#L85-L88) (owned, allocates), ASCII | — | 23.7 ns | 21.5 ns |
| [One `str` → `String`](src/lib.rs#L85-L88) (owned, allocates), non-ASCII (cached) | — | 23.8 ns | 21.3 ns |
| [Returns a `str`: `&'static str`, ASCII](src/lib.rs#L128-L132) | 7.8 ns | 21.8 ns | 20.6 ns |
| [Returns a `str`: `&'static str`, non-ASCII](src/lib.rs#L134-L138) | 7.7 ns | 28.7 ns | 28.5 ns |
| [Returns a `str`: `String`, ASCII](src/lib.rs#L140-L144) | 7.8 ns | 27.4 ns | 26.3 ns |
| [Returns a `str`: `String`, non-ASCII](src/lib.rs#L146-L150) | 7.9 ns | 35.2 ns | 34.3 ns |

A Python function that returns a `str` literal returns the same constant object; Rust builds a new Python `str` from UTF-8 on every call.

### 1b. `str` argument: first call on a new object vs UTF-8 already cached

| Argument | Python function | `&str`, fresh | `&str`, cached | `String`, fresh | `String`, cached |
|---|---|---|---|---|---|
| ASCII `'flaw'`, abi3 | 9.7 ns | 15.0 ns | 15.6 ns | 23.6 ns | 22.4 ns |
| ASCII `'flaw'`, cp314 | 8.5 ns | 12.9 ns | 12.6 ns | 19.9 ns | 20.8 ns |
| non-ASCII `'İstanbul'`, abi3 | 9.7 ns | 25.8 ns | 15.1 ns | 33.7 ns | 22.3 ns |
| non-ASCII `'İstanbul'`, cp314 | 9.1 ns | 22.7 ns | 12.9 ns | 31.2 ns | 20.9 ns |

### 2. Rust → Python: one callback

| Callback | Loop in Python | Loop in Rust, abi3 | Loop in Rust, cp314 |
|---|---|---|---|
| [`f()` → None](src/lib.rs#L223-L230) | 13.6 ns | 16.4 ns | 15.3 ns |
| [`f(1.5, i)` → float, summed](src/lib.rs#L232-L240) | 21.1 ns | 30.6 ns | 27.0 ns |
| [`f = float` (builtin), `f()` → 0.0](src/lib.rs#L223-L230) | 15.3 ns | 7.6 ns | 6.4 ns |

### 3. Data across the boundary (per element, list of 100 thousand)

| Conversion | abi3 | cp314 |
|---|---|---|
| [`list[float]` → `Vec<f64>`](src/lib.rs#L168-L171) | 3.3 ns | 2.0 ns |
| [`list[int]` → `Vec<i64>`](src/lib.rs#L173-L176) | 4.6 ns | 3.8 ns |
| [`Vec<f64>` → `list[float]`](src/lib.rs#L178-L181) | 10.8 ns | 8.6 ns |
| [`Vec<i64>` → `list[int]`](src/lib.rs#L183-L186) | 11.2 ns | 9.5 ns |
| Reference: `list(fl)` in Python (copy of pointers) | 1.0 ns | 1.0 ns |
| Reference: `[float(i) for i in range(n)]` in Python | 24.2 ns | 23.3 ns |
| [`list[str]` → `Vec<String>`](src/lib.rs#L188-L192), ASCII, 8–12 chars | 20.2 ns | 18.7 ns |
| [`list[str]` → `Vec<String>` → `Vec<Vec<char>>`](src/lib.rs#L194-L200) (`to_chars` inside Rust) | 80.1 ns | 78.0 ns |
| [`Vec<String>` → `list[str]`](src/lib.rs#L202-L219) (strings held in Rust, no Rust allocation) | 20.6 ns | 19.1 ns |
| Reference: `list(strs)` in Python (copy of pointers) | 1.5 ns | 1.5 ns |

### 4. Granularity: where the boundary eats the win

[Kernel](src/lib.rs#L8-L15): a few floating-point operations and one branch; 1 million elements. Speedup is against the pure Python loop of the same run.

| Variant | Per element, abi3 | Speedup, abi3 | Per element, cp314 | Speedup, cp314 |
|---|---|---|---|---|
| [Pure Python loop](kernels.py#L10-L13) | 64.7 ns | 1.0× | 63.2 ns | 1.0× |
| [Python loop, Rust kernel per element](src/lib.rs#L244-L248) | 32.5 ns | 2.0× | 31.7 ns | 2.0× |
| [One Rust call: lists in, list out](src/lib.rs#L257-L262) | 19.1 ns | 3.4× | 15.3 ns | 4.1× |
| [Data already in Rust, list out](src/lib.rs#L289-L292) | 11.4 ns | 5.7× | 10.8 ns | 5.9× |
| [Data already in Rust, sum](src/lib.rs#L283-L287) | 0.52 ns | 124× | 0.53 ns | 120× |
| [numpy: lists in, list out](kernels.py#L16-L19) | 40.4 ns | 1.6× | 39.1 ns | 1.6× |
| [numpy: arrays already built, array out](kernels.py#L16-L19) | 1.5 ns | 44× | 1.6 ns | 40× |
| [numpy: arrays already built, sum](kernels.py#L16-L19) | 1.6 ns | 42× | 1.7 ns | 37× |

### 5. Anatomy of one per-pair Levenshtein call

1 million pairs of random lowercase ASCII words, called from the same Python loop. Each step adds exactly one thing to the previous one. Total time in ms equals per pair in ns.

**Words of 8–12 letters**

| Step | What it adds | Per pair, abi3 | Increment | Per pair, cp314 | Increment |
|---|---|---|---|---|---|
| 0 | Python loop alone: `for a, b in pairs: pass` | 5.1 ns | — | 5.1 ns | — |
| 1 | + [call, no arguments](src/lib.rs#L56-L58): `noop()` | 12.3 ns | +7.1 ns | 11.1 ns | +6.0 ns |
| 2 | + [two `str` → `&str`](src/lib.rs#L80-L83): `noop_two_str(a, b)` | 22.1 ns | +9.8 ns | 20.1 ns | +9.0 ns |
| 3 | + [both to `Vec<char>`](src/lib.rs#L307-L311) | 138 ns | +115 ns | 131 ns | +111 ns |
| 4 | + [row buffer `Vec<usize>` of `len(b) + 1`](src/lib.rs#L326-L332) | 147 ns | +9.0 ns | 141 ns | +10.5 ns |
| 5 | + [return a `usize`](src/lib.rs#L334-L341) (per-pair signature, no distance) | 146 ns | −0.4 ns | 143 ns | +2.0 ns |
| 6 | + [the Levenshtein distance](src/lib.rs#L343-L347): `levenshtein(a, b)` | 231 ns | +85 ns | 223 ns | +80 ns |
| 7 | [Batch: `levenshtein_pairs(A, B)`](src/lib.rs#L349-L360), buffer reused | 227 ns | — | 217 ns | — |
| 3′ | Aside: [step 3 with `Vec::with_capacity(len)`](src/lib.rs#L313-L324) (increment over step 2) | 54.1 ns | +32 ns | 52.5 ns | +32 ns |

**Words of 3–6 letters** (the demo's `--short` mode)

| Step | What it adds | Per pair, abi3 | Increment | Per pair, cp314 | Increment |
|---|---|---|---|---|---|
| 0 | Python loop alone | 4.8 ns | — | 4.8 ns | — |
| 1 | + call, no arguments | 11.9 ns | +7.1 ns | 11.3 ns | +6.5 ns |
| 2 | + two `str` → `&str` | 22.2 ns | +10.3 ns | 20.4 ns | +9.1 ns |
| 3 | + both to `Vec<char>` | 72.0 ns | +49.8 ns | 69.4 ns | +49.0 ns |
| 4 | + row buffer | 81.8 ns | +9.8 ns | 78.5 ns | +9.1 ns |
| 5 | + return a `usize` | 81.6 ns | −0.2 ns | 79.7 ns | +1.2 ns |
| 6 | + the Levenshtein distance | 104 ns | +22 ns | 101 ns | +22 ns |
| 7 | Batch, buffer reused | 105 ns | — | 102 ns | — |
| 3′ | Aside: step 3 with `Vec::with_capacity(len)` | 47.7 ns | +26 ns | 46.8 ns | +27 ns |

**The demo's per-pair loop.** The demo's data (800 queries × 1000 candidates = 800 thousand pairs, names like `"Ayşe Kaya 123"` with typos) and its own loop: per pair, [`best_match`](kernels.py#L38-L41) runs a generator step, builds a tuple and calls `lambda pair: pair[1]` from `min`. The [batch call](src/lib.rs#L362-L384) converts the candidates to `Vec<char>` once and reuses the row buffer.

| Variant | Total, abi3 | Per pair, abi3 | Over batch, abi3 | Per pair, cp314 | Over batch, cp314 |
|---|---|---|---|---|---|
| Demo loop, [`zero_two_str(a, b)` → 0](src/lib.rs#L299-L305) | 51.5 ms | 64.4 ns | −120 ns | 62.2 ns | −117 ns |
| Demo loop, [`lev_signature`](src/lib.rs#L334-L341) (step 5: no distance) | 171 ms | 213 ns | +29 ns | 207 ns | +28 ns |
| Demo loop, [`levenshtein`](src/lib.rs#L343-L347) (demo: "Rust, per pair") | 323 ms | 404 ns | +220 ns | 393 ns | +214 ns |
| One call [`best_matches`](src/lib.rs#L362-L384) (demo: "Rust, batch") | 147 ms | 184 ns | 0 | 179 ns | 0 |

This reproduces the demo: 0.323 s vs 0.147 s here, 0.321 s vs 0.147 s in the demo's README.

## Conclusions

1. **Calling a Rust function from Python costs the same as calling a Python function: ~7 ns.** PyO3 registers functions with CPython's fast calling convention (`METH_FASTCALL`), without building an argument tuple. What is expensive is not the boundary but converting what crosses it.
2. **Conversion is the main cost.** Each simple argument adds ~3–5 ns, a tuple in the result ~15–20 ns. Reading an object by attribute (the way `#[derive(FromPyObject)]` reads a dataclass) costs 100–115 ns for 10 fields, the same as Python doing `float(p.p0), …, float(p.p9)` (114 ns): attribute access is expensive on both sides, not the boundary. If such an object is passed to every small call, reading it costs ~15 times more than the call itself.
3. **Strings in are cheap, strings out are not.** A `&str` argument borrows the UTF-8 that CPython keeps inside the `str`, no copy: +6–8 ns over a call without arguments, the same for ASCII and non-ASCII once cached. `String` copies it: another ~8 ns (malloc + memcpy + free). The first time a non-ASCII `str` is passed, CPython encodes it to UTF-8 and caches it inside the object: +10–11 ns for `'İstanbul'` (section 1b); ASCII strings are their own UTF-8 and never pay this. Returning a `str` builds a new Python object on every call: 21 ns for ASCII, 29 ns for non-ASCII (UTF-8 is decoded), plus ~6 ns more if the Rust side returns an owned `String`.
4. **A callback from Rust into Python costs as much as a call from a Python loop:** ~15–30 ns. A callback is expensive not because of the boundary but because Python code runs inside it. An empty callback is almost free, and a callback with a real formula costs as much as that formula in Python.
5. **Releasing and retaking the GIL costs ~30 ns.** That is nothing for a call that works for milliseconds, but it shows when the call does tens of nanoseconds of work.
6. **Data:** `list[float]` → `Vec<f64>` costs 2–3 ns per element, the other way ~10 ns (a new Python `float` is created). A list of short strings costs ~20 ns per string each way (one Rust allocation per string in, one Python object per string out). Turning each string into `Vec<char>` as well costs another ~60 ns per string: more than the boundary itself. Copying data into Rust once and keeping it there (`Data`, like the graph in a real module) is the main way to avoid paying for this on every call.
7. **Granularity decides everything.** The same work gives a speedup from 2× to 124× depending on where the data lives and how many times the boundary is crossed. The work itself takes 0.5 ns per element; everything else is conversion and calls. Calling Rust per element from a Python loop is still 2 times faster than pure Python, because the kernel as a Python function costs 41.6 ns per call and the Rust `kernel(x, y)` with two `float`s 20.3 ns (both measured in section 1). But that is far from what is possible.
8. **numpy needs arrays, and Rust still wins on a single pass.** With the list → array → list conversion numpy is only 1.6 times faster than pure Python; with prebuilt arrays, 40–44 times. Like for like: summing the kernel over prebuilt data takes 0.5 ns per element in Rust and 1.6 ns in numpy, so Rust is ~3 times faster. Producing an array instead of a sum costs numpy almost nothing extra (1.5 vs 1.6 ns): its cost is the temporary arrays for each sub-expression (`0.15 * x`, `y * 5.177`, `np.where`, …), not the result. Rust has no array-out variant here; its list-out row (11.4 ns) pays for 1 million Python `float`s, so it is not comparable with numpy's array out.
9. **The per-pair "toll" is mostly not the boundary.** In the demo, calling Rust per pair costs 220 ns more than the batch call (abi3; 214 ns cp314). Measured: the demo's Python loop with a Rust call that does nothing (`zero_two_str`) costs 64 ns per pair; of that, the call and two `&str` arguments are ~17 ns (steps 1–2), and the rest, ~47 ns, is the generator, tuple and `min(key=lambda)` around it (inferred as the difference). Converting both names to `Vec<char>` and allocating the row costs 149 ns per pair (`lev_signature` minus `zero_two_str`); the batch call converts each candidate once, not 800 times. The distance itself costs the same in both (191 vs 184 ns per pair). So 220 ≈ 64 (Python loop and call) + 149 (per-pair `Vec<char>` and allocation) + 7.
10. **Batching only helps when it removes per-pair work.** With pairs that are all different (section 5, step 7), one batch call is no faster than a call per pair (227 vs 231 ns): it saves the Python loop and call (~17 ns per pair, steps 1–2) but has to convert two lists of strings to `Vec<String>` (~20 ns per string in section 3) and the list of results back. Measured separately these parts would make the batch slower, not 2% faster, so they do not add up exactly here; what is measured is that the two are within 2%. The per-pair `Vec<char>` conversion (~115 ns) stays in both. The demo's batch wins because the candidates are reused and converted to `Vec<char>` once.
11. **`chars().collect()` reallocates.** `Chars` only promises a lower bound of (bytes + 3) / 4 elements, so `collect()` grows the vector several times: 115 ns for two 8–12-letter words. Reserving `len()` up front (step 3′) makes it 32 ns. This is a cost of the demo's Rust code, not of the boundary, but it is the single largest item in the per-pair toll.
12. **abi3 versus a version-specific build.** Measured, abi3 vs cp314:

    | What | abi3 | cp314 | abi3 slower by |
    |---|---|---|---|
    | Call, no arguments | 8.2 ns | 6.9 ns | 19% |
    | Two `&str` arguments | 19.8 ns | 16.9 ns | 17% |
    | Object with 10 float attributes | 115 ns | 99.9 ns | 15% |
    | `list[float]` → `Vec<f64>`, per element | 3.3 ns | 2.0 ns | 65% |
    | `list[int]` → `Vec<i64>`, per element | 4.6 ns | 3.8 ns | 21% |
    | `Vec<f64>` → `list[float]`, per element | 10.8 ns | 8.6 ns | 26% |
    | `list[str]` → `Vec<String>`, per element | 20.2 ns | 18.7 ns | 8% |
    | One Rust call over 1 M floats, lists in and out | 19.1 ms | 15.3 ms | 25% |
    | Levenshtein per pair, 8–12 letters | 231 ns | 223 ns | 4% |
    | Demo, "Rust, per pair" | 323 ms | 314 ms | 3% |

    Why, from the PyO3 0.30.1 source: list extraction is the same in both builds — [`extract_sequence`](https://github.com/PyO3/pyo3/blob/f168538672f2c32e32f7c1b702a502ee92de1edf/src/conversions/std/vec.rs#L83-L99) iterates the list with `PyIter_NextItem`, it does not index list items directly in either build. The difference is in what is done per item. Under `abi3`, every reference-count change is a function call into libpython ([`Py_INCREF`](https://github.com/PyO3/pyo3/blob/f168538672f2c32e32f7c1b702a502ee92de1edf/pyo3-ffi/src/refcount.rs#L191-L258) calls `_Py_IncRef` under `Py_LIMITED_API`; the version-specific build edits `ob_refcnt` inline), every type check reads the flags through `PyType_GetFlags` ([`PyType_HasFeature`](https://github.com/PyO3/pyo3/blob/f168538672f2c32e32f7c1b702a502ee92de1edf/pyo3-ffi/src/object.rs#L722-L734)), and [`f64` extraction](https://github.com/PyO3/pyo3/blob/f168538672f2c32e32f7c1b702a502ee92de1edf/src/types/float.rs#L135-L153) calls `PyFloat_AsDouble` instead of the inline exact-type check and `PyFloat_AS_DOUBLE`. That is a few nanoseconds per item, so it is largest relative to the cheapest conversion (`float`: +65%) and small next to anything that allocates (`str`: +8%). Strings take the same path in both builds: [`&str`](https://github.com/PyO3/pyo3/blob/f168538672f2c32e32f7c1b702a502ee92de1edf/src/types/string.rs#L381-L395) uses `PyUnicode_AsUTF8AndSize`, which is in the stable ABI since 3.10, and `str` results are built with `PyUnicode_FromStringAndSize`; only the refcounting and type checks around them differ. Which of these explains how many nanoseconds is inferred from the source, not measured separately. For a call that does real work (Levenshtein, the demo) the difference is 3–5%.
