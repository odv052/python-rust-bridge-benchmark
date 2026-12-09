# Python ↔ Rust boundary benchmark

Machine: Apple M4 Pro, 14 cores, Darwin arm64
Python 3.14.2; module built with abi3 (stable ABI, py312)

Empty timeit loop: 2.3 ns per iteration (subtracted in section 1).

## 1. Python → Rust: one call

Time per call, empty timeit loop subtracted. The Python column is a pure Python
function doing the same nothing, for reference.

| Call                                                       | Python function | Rust function (PyO3) |
|------------------------------------------------------------|-----------------|----------------------|
| No arguments, returns None                                 | 7.6 ns          | 8.2 ns               |
| Two ints                                                   | 9.7 ns          | 17.2 ns              |
| One float                                                  | 8.5 ns          | 12.9 ns              |
| Any object, no conversion                                  | 9.1 ns          | 12.9 ns              |
| Object with 10 float attributes: Python reads only         | 42.7 ns         | —                    |
| Object with 10 float attributes: read and convert to float | 114 ns          | 115 ns               |
| Method on an instance                                      | 8.8 ns          | 7.0 ns               |
| Returns a float                                            | 7.6 ns          | 12.9 ns              |
| Returns a tuple (float, int, int)                          | 7.7 ns          | 27.0 ns              |
| Release and retake the GIL (py.detach)                     | —               | 30.0 ns              |
| kernel(x, y): two floats in, float out (section 4 kernel)  | 41.6 ns         | 20.3 ns              |
| One str → &str, ASCII 'flaw'                               | 9.0 ns          | 16.1 ns              |
| One str → &str, non-ASCII 'İstanbul' (UTF-8 cached)        | 8.9 ns          | 16.5 ns              |
| Two str → &str, &str, ASCII                                | 10.5 ns         | 19.8 ns              |
| Two str → &str, &str, non-ASCII (UTF-8 cached)             | 10.4 ns         | 20.9 ns              |
| One str → String (owned, allocates), ASCII                 | —               | 23.7 ns              |
| One str → String (owned, allocates), non-ASCII (cached)    | —               | 23.8 ns              |
| Returns a str: &'static str, ASCII                         | 7.8 ns          | 21.8 ns              |
| Returns a str: &'static str, non-ASCII                     | 7.7 ns          | 28.7 ns              |
| Returns a str: String, ASCII                               | 7.8 ns          | 27.4 ns              |
| Returns a str: String, non-ASCII                           | 7.9 ns          | 35.2 ns              |

A Python function that returns a str literal returns the same constant object;
Rust builds a new Python str from UTF-8 on every call.

### 1b. str argument: first call on a new str object vs UTF-8 already cached

Time per call over a list of 200,000 new str objects, an empty loop over the same
list subtracted. "Fresh": each object is passed to Rust for the first time.
"Cached": every object was passed once before timing.

| Argument             | Python function | &str, fresh | &str, cached | String, fresh | String, cached |
|----------------------|-----------------|-------------|--------------|---------------|----------------|
| ASCII 'flaw'         | 9.7 ns          | 15.0 ns     | 15.6 ns      | 23.6 ns       | 22.4 ns        |
| non-ASCII 'İstanbul' | 9.7 ns          | 25.8 ns     | 15.1 ns      | 33.7 ns       | 22.3 ns        |

## 2. Rust → Python: one callback

Time per call of a Python callable, 1,000,000 calls in a loop. Left: the loop is in
Python. Right: the loop is in Rust (PyO3 `call0` / `call1` + `extract`).

| Callback                     | Loop in Python | Loop in Rust |
|------------------------------|----------------|--------------|
| f() → None                   | 13.6 ns        | 16.4 ns      |
| f(1.5, i) → float, summed    | 21.1 ns        | 30.6 ns      |
| f = float builtin, f() → 0.0 | 15.3 ns        | 7.6 ns       |

## 3. Data across the boundary

Time per element for a list of 100,000 elements, best of 7.

| Conversion                                                 | Per element |
|------------------------------------------------------------|-------------|
| list[float] → Vec<f64>                                     | 3.3 ns      |
| list[int] → Vec<i64>                                       | 4.6 ns      |
| Vec<f64> → list[float]                                     | 10.8 ns     |
| Vec<i64> → list[int]                                       | 11.2 ns     |
| Reference: list(fl) in Python (copy of pointers)           | 1.0 ns      |
| Reference: [float(i) for i in range(n)] in Python          | 24.2 ns     |
| list[str] → Vec<String>, ASCII 8–12 chars                  | 20.2 ns     |
| list[str] → Vec<String> → Vec<Vec<char>> (in Rust)         | 80.1 ns     |
| Vec<String> → list[str] (held in Rust, no Rust allocation) | 20.6 ns     |
| Reference: list(strs) in Python (copy of pointers)         | 1.5 ns      |

## 4. Granularity: where the boundary eats the win

The same element-wise kernel (a few flops, one branch) on 1,000,000 elements.
All list and array variants return bit-identical results; the Rust and numpy sums
agree within rel_tol=1e-12 (numpy sums pairwise, Rust left to right). Checked
before timing.

| Variant                                  | Total    | Per element | Speedup |
|------------------------------------------|----------|-------------|---------|
| Pure Python loop                         | 64.7 ms  | 64.7 ns     | 1.0×    |
| Python loop, Rust kernel per element     | 32.5 ms  | 32.5 ns     | 2.0×    |
| One Rust call: lists in, list out        | 19.1 ms  | 19.1 ns     | 3.4×    |
| Data already in Rust, list out           | 11.4 ms  | 11.4 ns     | 5.7×    |
| Data already in Rust, compute only (sum) | 522.7 µs | 0.5 ns      | 123.9×  |
| numpy: lists in, list out                | 40.4 ms  | 40.4 ns     | 1.6×    |
| numpy: arrays already built, array out   | 1.5 ms   | 1.5 ns      | 43.5×   |
| numpy: arrays already built, sum         | 1.6 ms   | 1.6 ns      | 41.7×   |

## 5. Anatomy of one per-pair Levenshtein call

1,000,000 pairs of random lowercase ASCII words, called from the same Python loop.
Each step adds exactly one thing to the previous one. Steps 6 and 7 return the
same distances as a pure Python Levenshtein for every pair (checked before timing).

### Words of 8–12 letters

| Step | What it adds                                                       | Total    | Per pair | Increment |
|------|--------------------------------------------------------------------|----------|----------|-----------|
| 0    | Python loop alone                                                  | 5.1 ms   | 5.1 ns   | —         |
| 1    | + call, no arguments: noop()                                       | 12.3 ms  | 12.3 ns  | +7.1 ns   |
| 2    | + two str → &str: noop_two_str(a, b)                               | 22.1 ms  | 22.1 ns  | +9.8 ns   |
| 3    | + both to Vec<char>                                                | 137.5 ms | 138 ns   | +115.4 ns |
| 4    | + row buffer Vec<usize> of len(b) + 1                              | 146.5 ms | 147 ns   | +9.0 ns   |
| 5    | + return a usize (per-pair signature, no distance)                 | 146.1 ms | 146 ns   | -0.4 ns   |
| 6    | + the Levenshtein distance: levenshtein(a, b)                      | 230.6 ms | 231 ns   | +84.5 ns  |
| 7    | Batch: levenshtein_pairs(A, B), buffer reused                      | 227.3 ms | 227 ns   | —         |
| 3′   | Aside: step 3 with Vec::with_capacity(len) (increment over step 2) | 54.1 ms  | 54.1 ns  | +32.0 ns  |

### Words of 3–6 letters

| Step | What it adds                                                       | Total    | Per pair | Increment |
|------|--------------------------------------------------------------------|----------|----------|-----------|
| 0    | Python loop alone                                                  | 4.8 ms   | 4.8 ns   | —         |
| 1    | + call, no arguments: noop()                                       | 11.9 ms  | 11.9 ns  | +7.1 ns   |
| 2    | + two str → &str: noop_two_str(a, b)                               | 22.2 ms  | 22.2 ns  | +10.3 ns  |
| 3    | + both to Vec<char>                                                | 72.0 ms  | 72.0 ns  | +49.8 ns  |
| 4    | + row buffer Vec<usize> of len(b) + 1                              | 81.8 ms  | 81.8 ns  | +9.8 ns   |
| 5    | + return a usize (per-pair signature, no distance)                 | 81.6 ms  | 81.6 ns  | -0.2 ns   |
| 6    | + the Levenshtein distance: levenshtein(a, b)                      | 103.8 ms | 104 ns   | +22.2 ns  |
| 7    | Batch: levenshtein_pairs(A, B), buffer reused                      | 104.5 ms | 105 ns   | —         |
| 3′   | Aside: step 3 with Vec::with_capacity(len) (increment over step 2) | 47.7 ms  | 47.7 ns  | +25.5 ns  |

### The demo's per-pair loop

The demo's data and loop: 800 queries × 1,000 candidates (800,000 pairs), names like
"Ayşe Kaya 123" with typos; per pair, `best_match` runs a generator step, builds a
tuple and calls `lambda pair: pair[1]` from `min`. The batch call converts the
candidates to Vec<char> once. Results checked against pure Python on 20 queries.

| Variant                                              | Total    | Per pair | Per pair over batch |
|------------------------------------------------------|----------|----------|---------------------|
| Demo loop, Rust zero_two_str(a, b) → 0               | 51.5 ms  | 64.4 ns  | -119.6 ns           |
| Demo loop, Rust lev_signature (step 5: no distance)  | 170.7 ms | 213 ns   | +29.4 ns            |
| Demo loop, Rust levenshtein (demo: "Rust, per pair") | 323.4 ms | 404 ns   | +220.3 ns           |
| One call best_matches (demo: "Rust, batch")          | 147.1 ms | 184 ns   | +0.0 ns             |

