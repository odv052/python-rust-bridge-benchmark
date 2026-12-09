# Python ↔ Rust: what the boundary costs

## Mission

Measure what it costs to go from Python to Rust and back when the Rust code is a Python module built with PyO3.

When a Python bottleneck is rewritten in Rust, the speedup depends not only on how fast Rust is. It also depends on how often the code crosses the boundary, what crosses it and where the data lives. This project takes the boundary apart and measures each piece. The goal is to understand when the boundary is free, when it eats the whole win, and why.

The results are material for the talk «Turning a Python Bottleneck into a Rust Module».

## What is measured

The `bridge` module deliberately does almost nothing: what is measured is the cost of crossing the boundary and converting values, not useful work.

1. **Python → Rust.** What does one call cost, and what do arguments (numbers, objects, strings), the result and releasing the GIL add?
2. **Rust → Python.** What does one callback of a Python function from Rust cost?
3. **Data.** What does copying a list of numbers or strings across the boundary cost, per element?
4. **Granularity.** The same element-wise work: one call per element, one call for everything, with data already in Rust, and with numpy.
5. **One Levenshtein call.** Where the time of a per-pair call goes: the Python loop, the call, string arguments, `Vec<char>`, allocation, the distance itself.

Results and conclusions are in [REPORT.md](REPORT.md).

## Setup and running

```
uv venv --python 3.14 .venv
uv pip install --python .venv/bin/python maturin numpy pytest
source .venv/bin/activate
maturin develop --release
pytest -q
python bench.py            # full run, ~45 s
python bench.py --quick    # 10x fewer iterations
```

Always build the module with `--release` before measuring; with a debug build `bench.py` prints a warning.

By default the module is built with the stable ABI (`abi3-py312`): one wheel works for every Python ≥ 3.12. To build for a specific Python version instead, for comparison:

```
maturin develop --release --no-default-features
```

## Layout

```
.
├── README.md         # mission, running
├── REPORT.md         # results and conclusions
├── Cargo.toml        # bridge crate (cdylib): pyo3, abi3 feature on by default
├── pyproject.toml    # maturin, module-name = "bridge"
├── src/lib.rs        # bridge module: stub functions, callbacks, conversions, kernel
├── bench.py          # benchmarks, Markdown output
├── kernels.py        # the same kernel in Python and numpy; Levenshtein in Python
├── results/          # raw bench.py output (abi3.md, cp314.md)
└── tests/            # checks that the measured functions do what they claim
```
