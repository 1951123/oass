# Experiment protocol

## Inputs and identity

Target PostgreSQL 16.14 and the official AreCEL Census13, Forest10, DMV11
and Power7 workloads. Record the source archive, build flags, instrumentation
patches, dataset checksums, statistics snapshots and planner settings.
Regenerate all coefficients and observations from the declared inputs.

Preserve the original 100,000 Train and 10,000 Test occurrences per dataset.
Keep occurrence IDs even for repeated SQL. Preserve quoted literals exactly.
Use one authoritative eligibility record per occurrence and candidate.
Audit coverage before scoring. Preserve zero selectivities and verify the final
row estimates against physical planner observations.

## Selection

Use only Train for selection. Track object membership, insertion sequence
and deployment priority separately. Freeze the tie rule, stopping rule,
budget, actual object count and any priority witnesses before Test evaluation.
Budget caps range from 1 to 8. Greedy addition stops when no candidate
strictly improves the objective.

For a fixed set, compare the sum of task minima, the minimum shared loss,
the fixed-order loss, the maximum shared loss and the sum of task maxima.
Only the three middle values use one order across all tasks. Exact scoring
of a candidate set gives no guarantee of optimal set selection.

## Evaluation

Report Test cardinality error and order sensitivity separately. Label sampled
extrema and exact extrema explicitly. A Test extremum is a diagnostic and
must never determine the deployed order. Report coefficient collection,
loading and selection times separately, alongside hardware and run counts.
For indexed paths, record the engine configuration, selected plan and fixed-plan
recosting separately. TCPC measures modeled cost. Latency requires execution.

Each run should capture its source revision, input hashes, environment, command,
seed where applicable, expected matrix, completion status and output hashes.
Reject incomplete matrices when generating formal summaries.

## Current-paper Join study

RQ4 uses the archived three-table DMV11 experiment only. Train is split into
nonempty base-table filters, with unit occurrence weight and one shared B8
budget among 17 two-column MCV candidates. No join or execution outcome tunes
selection. Freeze NoExt/A/B/C/D/R1–R8 before the Test natural-plan census.

Record all 10,000 Test occurrences under all 13 deployments. Then freeze the
512-occurrence stratified sample using any-arm physical plan change, before
warmup or timing. Each query/arm receives one COUNT warmup and three serial
EXPLAIN ANALYZE executions (TIMING OFF); original bounds are 60 seconds per
statement and 12 hours for the timing stage. Actual completion is 6,656 warmups
and 19,968 measurements, no failed or missing cells, in the archived run.

The default Quick entry is offline. The separate fresh-measurement entry uses
a dedicated database and user-supplied inputs.
It preserves all three timings and computes paired weighted results without
new selection, sampling, SQL reconstruction or timing. Existing Test exposure
is disclosed as retrospective. Negative and nonsignificant findings remain:
A→D's 2.06% point reduction has a confidence interval crossing zero; C→D's
4.55% is a fixed-set ordering comparison, not a universal selector advantage.
Historical TCPC experiments are outside current RQ4 outputs.
