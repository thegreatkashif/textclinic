# Reproducible local benchmarks

From a repository checkout with TextClinic installed into your active Python
environment, run:

```sh
python benchmarks/benchmark.py
python benchmarks/benchmark.py --rows 10000 --repeats 5
```

This benchmark uses deterministic, synthetic ASCII, mixed multilingual and
warning-heavy strings. It compares scanning the full input, scanning a
generator of decoded chunks, and explicitly removing U+200B. Scanner detail
is capped at 100 findings. Before timing, it checks complete report equality
between full and streaming scans, and checks cleanup output against
Python's literal removal of U+200B.

The JSON output describes version, Python, platform, input code points,
UTF-8 bytes, complete findings/warnings, chunk size, and two measurements:

- Median wall-clock seconds of repeated runs (after one warm-up).
- Peak Python allocation bytes measured separately using `tracemalloc`.
  This excludes pre-existing input strings, interpreter baseline and native
  allocations. It is not total resident memory. The generator's input chunks
  are produced inside the measured operation, whereas the in-memory
  operations receive a pre-built string. Do not interpret these methods as
  end-to-end file I/O or total process-memory measurements.

Input size and repeat count are bounded. No external text, files, network
services or optional dependencies are required while running. The benchmark
is not a CI pass/fail timing threshold; compare versions on the same machine,
Python/Unicode version, input and arguments, and report the variation across
runs. Running other workloads or using a different interpreter can change
the numbers.
