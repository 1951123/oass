# Historical indexed studies

These inputs and code predate the current three-table Join RQ4. They are retained
without entering the current default outputs or validation. Historical table
numbers below belong to that earlier manuscript.

Run their focused checks with:

```sh
python3 -m unittest discover -s historical/tests -v
```

Implementation: `oass/indexed.py`; inputs: `inputs/indexed.json.gz` and
`inputs/task-sample.json.gz`; former outputs: `expected/historical/`.

## RQ4 · Indexed paths

The indexed runs used a B-tree per candidate attribute. OFF multiplies
BitmapAnd child selectivities. ON uses applicable multivariate statistics
to estimate heap fetches. The planner chooses a plan first. True cardinality
plan cost (TCPC) then prices that fixed plan using exact counts with the hook
disabled and no reoptimization. All costs use planner units.

### Four workloads (Tables 9 and 10)

`indexed.json.gz` contains numerical summaries for 10,000 Test occurrences
per dataset and setting. [indexed.py](../oass/indexed.py) checks set IDs against
the RQ1 B8 deployments. Use the indexed root measurements here, since these
came from separate planner runs. These inputs do not include individual plans
or the full cost ledger for the original 176 logical cases (160 unique
configurations, 1.6 million measurements, 167,523 distinct pricing keys).

* `primary` has 136 rows (NoExt plus eight reference and eight reversed
  deployments on four datasets with two hook settings). Table 9 uses ON.
  Savings are 100 times one minus the ratio of each mean to the same dataset
  and setting's NoExt mean. Average reference percentages and MALE equally
  across datasets. The 64 `reverse` rows give paired reference versus reverse
  counts. Sum changes over 40,000 pairs per selector and setting.
* `switches` has 68 paired OFF versus ON counts, including NoExt. These
  compare hook settings while holding the deployment fixed.
* `priority` contains 16 matched Train-Min/Train-Max summaries for
  Joint-Greedy and Global-Min sets. For both metrics in Table 10, divide
  the Train-Min test mean by the Train-Max test mean before computing the
  percentage saving. Average four percentages and sum plan switches.
  For paired costs, `wtl` counts lower, equal and higher costs for the
  first order (reference or Train-Min).

### DMV11 training tasks (Table 11)

All three Global-Min B8 treatments used 55 candidates and the same 10,000
sampled Train parents. Root was refit on this sample. Subsets used three
uniformly sampled strict subsets of at least two attribute groups for each
of 8,175 eligible parents. Hybrid weighted the two mean losses equally
under one priority. The primary comparison is Hybrid versus Root.

`task-sample.json.gz` has one record per Test occurrence in occurrence ID
order. Each record contains [truth, Root, Hybrid, Subsets, scopes]. Each
treatment stores [estimated rows, TCPC]. Each scope stores [truth, Root rows,
Hybrid rows, Subsets rows]. Only numerical fields are distributed. Test uses
injection ON and common BitmapAnd candidate subsets, up to three per parent.
For each of 8,226 covered parents average absolute log error over its scopes
before averaging across parents (24,506 scopes total). Floor truths at one.
Root MALE and cost use all 10,000 parents. Costs in tasks.csv are relative
to the separate Root control for savings and paired counts. The concentration
share divides the sum of the largest 100 absolute cost differences by the
total absolute difference. A blank share means no differences.

During subset truth collection, the first 7,294 of 8,714 new COUNT tasks
did not explicitly disable parallel workers. The remaining 1,420 did.
All succeeded on the fixed snapshot. These records support accuracy and
cost analysis only. Changes in selected objects preclude isolating a causal
effect of subset accuracy on cost.
