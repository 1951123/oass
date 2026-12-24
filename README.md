# OASS

Order-Aware Statistics Selection for Cardinality Estimation

OASS studies how to select overlapping two-column statistics when an advisor
can choose the deployment priority, knows a fixed priority, or cannot predict
which shared priority will apply across the workload.

## Quick check

Run from the repository root with Python 3.12 and the standard library.

```sh
python3 -m unittest discover -s tests -v
```

The [reference scorer](oass/reference.py) exhaustively enumerates priorities
for small fixed sets. It accepts synthetic task losses indexed by the matching
of objects consumed by a greedy estimator. It checks the mathematical semantics
independently of any database integration. The tests include two tasks whose
preferred orders cannot be realized together.

## Implementation plan

1. Pin public data and engine inputs and implement reproducible database builds.
2. Collect training observations and verify native estimator replay.
3. Implement selection and check optimized scoring against exhaustive enumeration.
4. Freeze selections and deployment orders, then collect physical measurements.
5. Generate reports from recorded observations with a reproducible analysis command.

See the [experiment protocol](PROTOCOL.md). Database integration and benchmark
measurements are pending.
