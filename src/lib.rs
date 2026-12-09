//! Micro-benchmarks of the Python <-> Rust boundary (PyO3).
//!
//! Every function here does (almost) no work on purpose: what is measured is the
//! cost of crossing the boundary and converting values, not the work itself.

use pyo3::prelude::*;

/// The element-wise kernel for the granularity experiment: a few flops and one
/// branch. `bench.py` has the same formula in Python and numpy, in the same order,
/// so all versions return bit-identical results.
pub fn kernel(x: f64, y: f64) -> f64 {
    let e = 0.15 * x + if y >= 0.0 { y * 5.177 } else { y * 3.106 };
    let floor = 0.015 * x;
    if e > floor { e } else { floor }
}

/// Levenshtein distance over chars, the standard two-row algorithm (same code as
/// the demo repo). `row` is a scratch buffer the caller can reuse.
pub fn distance(a: &[char], b: &[char], row: &mut Vec<usize>) -> usize {
    row.clear();
    row.extend(0..=b.len());
    for (i, ca) in a.iter().enumerate() {
        let mut diag = row[0]; // row[j] from the previous iteration of `i`
        row[0] = i + 1;
        for (j, cb) in b.iter().enumerate() {
            let above = row[j + 1];
            let cost = usize::from(ca != cb);
            row[j + 1] = (above + 1).min(row[j] + 1).min(diag + cost);
            diag = above;
        }
    }
    row[b.len()]
}

pub fn to_chars(s: &str) -> Vec<char> {
    s.chars().collect()
}

#[pymodule]
mod bridge {
    use pyo3::exceptions::PyValueError;
    use pyo3::prelude::*;
    use pyo3::types::PyList;
    use std::hint::black_box;

    /// True when built with the stable ABI (`abi3-py312`).
    #[pymodule_export]
    const ABI3: bool = cfg!(feature = "abi3");

    /// True when built without `--release`.
    #[pymodule_export]
    const DEBUG_BUILD: bool = cfg!(debug_assertions);

    // ---------------------------------------------------------------- Python -> Rust

    /// No arguments, returns None.
    #[pyfunction]
    fn noop() {}

    /// Two Python ints converted to i64.
    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_ints(a: i64, b: i64) {}

    /// One Python float converted to f64.
    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_float(x: f64) {}

    /// Any object, borrowed without conversion.
    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_obj(o: &Bound<'_, PyAny>) {}

    /// One Python str borrowed as UTF-8 (`PyUnicode_AsUTF8AndSize`), no copy.
    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_str(s: &str) {}

    /// Two Python strs borrowed as UTF-8, like `levenshtein(a, b)`.
    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_two_str(a: &str, b: &str) {}

    /// One Python str copied into an owned Rust `String` (allocates).
    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_string(s: String) {}

    /// An object with ten float attributes (e.g. a dataclass), read by attribute.
    #[derive(FromPyObject)]
    #[allow(dead_code)]
    struct Params {
        p0: f64,
        p1: f64,
        p2: f64,
        p3: f64,
        p4: f64,
        p5: f64,
        p6: f64,
        p7: f64,
        p8: f64,
        p9: f64,
    }

    #[pyfunction]
    #[allow(unused_variables)]
    fn noop_struct(p: Params) {}

    /// Releases the GIL and takes it back, doing nothing in between.
    #[pyfunction]
    fn noop_detach(py: Python<'_>) {
        py.detach(|| ())
    }

    /// Returns a float.
    #[pyfunction]
    fn ret_float() -> f64 {
        1.5
    }

    /// Returns a small tuple, like a search result header.
    #[pyfunction]
    fn ret_tuple() -> (f64, i64, i64) {
        (1.5, 2, 3)
    }

    /// Returns a static ASCII str: a new Python str is built from UTF-8 on every call.
    #[pyfunction]
    fn ret_str() -> &'static str {
        "lawn"
    }

    /// Returns a static non-ASCII str.
    #[pyfunction]
    fn ret_str_u() -> &'static str {
        "İstanbul"
    }

    /// Returns an owned ASCII `String`: one Rust allocation plus the Python str.
    #[pyfunction]
    fn ret_string() -> String {
        String::from("lawn")
    }

    /// Returns an owned non-ASCII `String`.
    #[pyfunction]
    fn ret_string_u() -> String {
        String::from("İstanbul")
    }

    /// A frozen pyclass, to compare a method call with a function call.
    #[pyclass(frozen)]
    struct Thing {}

    #[pymethods]
    impl Thing {
        #[new]
        fn new() -> Self {
            Thing {}
        }

        fn noop(&self) {}
    }

    // ---------------------------------------------------------------- data in and out

    #[pyfunction]
    fn list_in_f64(xs: Vec<f64>) -> usize {
        xs.len()
    }

    #[pyfunction]
    fn list_in_i64(xs: Vec<i64>) -> usize {
        xs.len()
    }

    #[pyfunction]
    fn list_out_f64(n: usize) -> Vec<f64> {
        (0..n).map(|i| i as f64).collect()
    }

    #[pyfunction]
    fn list_out_i64(n: usize) -> Vec<i64> {
        (0..n).map(|i| i as i64).collect()
    }

    /// `list[str]` -> `Vec<String>`; returns the total number of bytes.
    #[pyfunction]
    fn list_in_str(xs: Vec<String>) -> usize {
        xs.iter().map(String::len).sum()
    }

    /// `list[str]` -> `Vec<String>`, then each to `Vec<char>` inside Rust (what the
    /// Levenshtein demo does with `to_chars`); returns the total number of chars.
    #[pyfunction]
    fn list_in_chars(xs: Vec<String>) -> usize {
        let chars: Vec<Vec<char>> = xs.iter().map(|s| crate::to_chars(s)).collect();
        chars.iter().map(Vec::len).sum()
    }

    /// Strings held in Rust, to time only the `Vec<String>` -> `list[str]` direction.
    #[pyclass(frozen)]
    struct Strings {
        xs: Vec<String>,
    }

    #[pymethods]
    impl Strings {
        #[new]
        fn new(xs: Vec<String>) -> Self {
            Strings { xs }
        }

        /// A new `list[str]`: one Python str per element, no Rust allocation.
        fn to_list<'py>(&self, py: Python<'py>) -> PyResult<Bound<'py, PyList>> {
            PyList::new(py, self.xs.iter().map(String::as_str))
        }
    }

    // ---------------------------------------------------------------- Rust -> Python

    /// Calls `f()` n times.
    #[pyfunction]
    fn call_n(f: &Bound<'_, PyAny>, n: usize) -> PyResult<()> {
        for _ in 0..n {
            f.call0()?;
        }
        Ok(())
    }

    /// Calls `f(1.5, i)` n times and sums the float results.
    #[pyfunction]
    fn call_n_args(f: &Bound<'_, PyAny>, n: usize) -> PyResult<f64> {
        let mut acc = 0.0;
        for i in 0..n {
            acc += f.call1((1.5f64, i as i64))?.extract::<f64>()?;
        }
        Ok(acc)
    }

    // ---------------------------------------------------------------- granularity

    /// One element per call.
    #[pyfunction]
    fn kernel(x: f64, y: f64) -> f64 {
        crate::kernel(x, y)
    }

    fn check_len(xs: &[f64], ys: &[f64]) -> PyResult<()> {
        if xs.len() != ys.len() {
            return Err(PyValueError::new_err("xs and ys must have the same length"));
        }
        Ok(())
    }

    /// All elements in one call: lists in, list out.
    #[pyfunction]
    fn kernel_batch(xs: Vec<f64>, ys: Vec<f64>) -> PyResult<Vec<f64>> {
        check_len(&xs, &ys)?;
        Ok(xs.iter().zip(&ys).map(|(&x, &y)| crate::kernel(x, y)).collect())
    }

    /// Data copied into Rust once; later calls only compute.
    #[pyclass(frozen)]
    struct Data {
        xs: Vec<f64>,
        ys: Vec<f64>,
    }

    #[pymethods]
    impl Data {
        #[new]
        fn new(xs: Vec<f64>, ys: Vec<f64>) -> PyResult<Self> {
            check_len(&xs, &ys)?;
            Ok(Data { xs, ys })
        }

        fn __len__(&self) -> usize {
            self.xs.len()
        }

        /// Sum of the kernel over all elements, GIL released: compute only.
        fn kernel_sum(&self, py: Python<'_>) -> f64 {
            let (xs, ys) = (&self.xs, &self.ys);
            py.detach(|| xs.iter().zip(ys).map(|(&x, &y)| crate::kernel(x, y)).sum())
        }

        /// The kernel over all elements as a new list.
        fn kernel(&self) -> Vec<f64> {
            self.xs.iter().zip(&self.ys).map(|(&x, &y)| crate::kernel(x, y)).collect()
        }
    }

    // ---------------------------------------------------------------- one Levenshtein call
    // Steps of the per-pair call: each function adds exactly one thing to the previous
    // one. Step 1 is `noop`, step 2 is `noop_two_str`.

    /// Two `&str` in, a constant `usize` out: the cheapest function the demo's
    /// `min(..., key=...)` loop can use as a distance.
    #[pyfunction]
    #[allow(unused_variables)]
    fn zero_two_str(a: &str, b: &str) -> usize {
        0
    }

    /// Step 3: two `&str` + both converted to `Vec<char>`.
    #[pyfunction]
    fn lev_chars(a: &str, b: &str) {
        black_box((crate::to_chars(a), crate::to_chars(b)));
    }

    /// Step 3, aside: the same conversion with the capacity reserved up front.
    /// `chars().collect()` starts from `Chars::size_hint`'s lower bound, (bytes + 3) / 4,
    /// so the vector grows several times; here it is allocated once.
    #[pyfunction]
    fn lev_chars_reserved(a: &str, b: &str) {
        fn chars(s: &str) -> Vec<char> {
            let mut v = Vec::with_capacity(s.len());
            v.extend(s.chars());
            v
        }
        black_box((chars(a), chars(b)));
    }

    /// Step 4: + the row buffer `Vec<usize>` of `len(b) + 1`, filled with 0..=len(b).
    #[pyfunction]
    fn lev_chars_row(a: &str, b: &str) {
        let (a, b) = (crate::to_chars(a), crate::to_chars(b));
        let row: Vec<usize> = (0..=b.len()).collect();
        black_box((a, b, row));
    }

    /// Step 5: + returns a `usize`: `row[len(b)]`, i.e. `len(b)`; no distance computed.
    #[pyfunction]
    fn lev_signature(a: &str, b: &str) -> usize {
        let (a, b) = (crate::to_chars(a), crate::to_chars(b));
        let row: Vec<usize> = (0..=b.len()).collect();
        let (_, _, row) = black_box((a, b, row));
        row[row.len() - 1]
    }

    /// Step 6: the real per-pair function, as in the demo.
    #[pyfunction]
    fn levenshtein(a: &str, b: &str) -> usize {
        crate::distance(&crate::to_chars(a), &crate::to_chars(b), &mut Vec::new())
    }

    /// Step 7: all pairs in one call, the row buffer reused.
    #[pyfunction]
    fn levenshtein_pairs(a: Vec<String>, b: Vec<String>) -> PyResult<Vec<usize>> {
        if a.len() != b.len() {
            return Err(PyValueError::new_err("a and b must have the same length"));
        }
        let mut row = Vec::new();
        Ok(a.iter()
            .zip(&b)
            .map(|(a, b)| crate::distance(&crate::to_chars(a), &crate::to_chars(b), &mut row))
            .collect())
    }

    /// The demo's batch call (`best_matches`): candidates converted to `Vec<char>`
    /// once, the row buffer reused; for each query the closest candidate, first wins.
    #[pyfunction]
    fn best_matches(queries: Vec<String>, candidates: Vec<String>) -> PyResult<Vec<(String, usize)>> {
        if candidates.is_empty() {
            return Err(PyValueError::new_err("candidates must not be empty"));
        }
        let chars: Vec<Vec<char>> = candidates.iter().map(|c| crate::to_chars(c)).collect();
        let mut row = Vec::new();
        Ok(queries
            .iter()
            .map(|q| {
                let q = crate::to_chars(q);
                let (i, d) = chars
                    .iter()
                    .map(|c| crate::distance(&q, c, &mut row))
                    .enumerate()
                    .min_by_key(|&(_, d)| d)
                    .expect("candidates are not empty");
                (candidates[i].clone(), d)
            })
            .collect())
    }
}
