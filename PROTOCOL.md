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
