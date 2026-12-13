# Scheduling and invoice reconciliation

For the numerical experiment, see [robust fits on sensor networks](calibration-benchmark.md).

Halm and the direct calculations agreed on all 12 synthetic cases, both
overall and within each component. The direct calculations were faster
in every case. The largest difference came from 100 jobs sharing a single
pool of slots. Halm solved the same number of jobs in 50 independent
pairs in about 1/32 of the time.

## Reproduce the comparison

Run from the root of a checkout or unpacked source distribution with
Python 3.12 or later. No downloads or extra packages are needed.

```sh
PYTHONPATH=src python3 -m examples.scheduling
PYTHONPATH=src python3 -m examples.reconciliation
PYTHONPATH=src python3 -m examples.benchmark --repeat 30
PYTHONPATH=src python3 -m examples.benchmark --case cartons-100 --json
```

The [runner](https://github.com/nahuaque/halm/blob/main/examples/benchmark.py) checks the projected field IDs,
evidence status, feasibility, multiplicity, forced values and missing
sources. It compares each component separately so a global unknown
cannot hide a local disagreement. It exits with status 1 on a difference
or unfinished search. Missing evidence can be a valid, completed result.
Use `--json` to see both decisions for every component.

## What the two calculations do

**[Scheduling](https://github.com/nahuaque/halm/blob/main/examples/scheduling.py).** Each simultaneous job uses
one slot at A or B. All members of a team must choose the same site.
Halm combines those rules with a shared allocation and can show a
verified shortage for a rejected choice. The direct calculation divides
each site's slots by team size, rounds down at each site and adds the
numbers of whole teams that fit. If there is enough room, any team can
use any site that fits at least one team. This shortcut depends on equal
team sizes and identical eligibility.

- The four `same-` cases put two jobs together. With capacities (1, 1)
  neither site fits the team. With (2, 1) only A works. With (2, 2)
  either works. With (1, unknown) we need B's capacity.
- `split` removes the grouping rule for (1, 1). Both ways of assigning
  one job per site work. In `two-teams`, four jobs form two pairs. The
  (3, 1) split strands a slot at each site once the first pair is placed.
- `shared-100` has 100 individual jobs and one (50, 50) pool.
  `pairs-50` has 50 independent windows with two individual jobs and
  (1, 1) capacity each. No slots can move between windows.

**[Invoice reconciliation](https://github.com/nahuaque/halm/blob/main/examples/reconciliation.py).** Cartons
contain six or twelve tins. Halm maps each pack size to a total and
applies the order and receipt as named assumptions. The direct calculation
tests each size against the order and multiplies by the carton count.
An order can explicitly allow either size. A required receipt can be missing.

- In `carton-match`, three cartons and 36 received tins force twelve per
  carton. In `carton-conflict` the order specifies six. The worked example
  identifies the order and receipt as a minimal conflicting pair.
- In `carton-open`, an order for packs of twelve still needs a receipt.
  The worked example combines all three lines. The conflict rules out a
  consistent invoice even though the third receipt is outstanding.
- In `cartons-100`, 99 lines match and one lacks a receipt. The 99 local
  conclusions survive. There is no global witness yet.

## Verdicts and work

Answers count distinct assignments to the requested fields, with
`multiple` meaning at least two. `zero` means infeasible. In these cases
`undetermined` always means that required evidence is missing. The
“Local fixed” column counts fields forced inside individual groups.

| Case | Answers | Groups | Local fixed | Direct tests | Halm nodes / revisions / calls / searches |
| --- | --- | ---: | ---: | ---: | ---: |
| `same-conflict` | zero | 1 | 0 | 2 | 3 / 6 / 3 / 6 |
| `same-forced` | one | 1 | 2 | 2 | 4 / 9 / 3 / 6 |
| `same-either` | multiple | 1 | 0 | 2 | 3 / 6 / 2 / 4 |
| `same-open` | undetermined | 1 | 0 | 0 | 0 / 0 / 0 / 0 |
| `split` | multiple | 1 | 0 | 2 | 6 / 0 / 3 / 6 |
| `two-teams` | zero | 1 | 0 | 2 | 5 / 12 / 4 / 16 |
| `shared-100` | multiple | 1 | 0 | 2 | 251 / 0 / 101 / 10100 |
| `pairs-50` | multiple | 50 | 0 | 100 | 300 / 0 / 150 / 300 |
| `carton-match` | one | 1 | 1 | 2 | 1 / 1 / 0 / 0 |
| `carton-conflict` | zero | 1 | 0 | 2 | 1 / 1 / 0 / 0 |
| `carton-open` | undetermined | 1 | 0 | 0 | 0 / 0 / 0 / 0 |
| `cartons-100` | undetermined | 100 | 99 | 198 | 99 / 99 / 0 / 0 |

A direct test checks a site or pack size for a group with complete
evidence. Halm counts finite search nodes, visits to covers during
propagation, allocation calls and breadth-first residual searches.
These counters describe different operations. Neither includes model
construction, so a row with zero search work still takes time.

## Time and memory

One run of Halm 0.1.0 on CPython 3.12.8, macOS arm64, with 30 timed
calls per case per method. Times are in microseconds. Peaks are in KiB.

| Case | Direct p50 / p95 (µs) | Halm p50 / p95 (µs) | Peak direct / Halm (KiB) |
| --- | ---: | ---: | ---: |
| `same-conflict` | 3.3 / 6.5 | 137.8 / 154.1 | 2.6 / 19.3 |
| `same-forced` | 3.5 / 6.6 | 169.9 / 187.5 | 2.3 / 20.1 |
| `same-either` | 3.2 / 4.5 | 140.1 / 165.1 | 2.1 / 18.7 |
| `same-open` | 2.6 / 3.2 | 42.9 / 53.9 | 1.8 / 10.3 |
| `split` | 2.9 / 4.0 | 135.1 / 151.4 | 2.1 / 18.6 |
| `two-teams` | 3.4 / 4.3 | 226.0 / 251.9 | 2.8 / 26.5 |
| `shared-100` | 19.5 / 21.5 | 185998.3 / 210285.2 | 8.9 / 323.8 |
| `pairs-50` | 92.4 / 102.4 | 5731.7 / 6051.9 | 20.2 / 396.1 |
| `carton-match` | 2.1 / 4.2 | 38.8 / 48.2 | 1.5 / 8.8 |
| `carton-conflict` | 1.9 / 2.5 | 25.4 / 29.5 | 1.8 / 8.8 |
| `carton-open` | 1.5 / 2.8 | 19.5 / 27.6 | 1.4 / 7.1 |
| `cartons-100` | 69.7 / 90.8 | 1350.7 / 1487.2 | 42.6 / 251.9 |

Both methods start with the same in-memory records and build comparable
decision reports. Halm also constructs the model, solves it and checks
witnesses. The runner excludes imports, input generation, separate
diagnosis with `explain()`, report comparison and output formatting.

After one warm-up per method and case, the runner collects garbage and
times calls with `perf_counter_ns`. It reports the median and nearest-rank
95th percentile. A separate call after garbage collection measures peak
Python allocations with `tracemalloc` while retaining the result. This
excludes pre-existing objects and does not measure total process memory.
The runner checks decisions and work counts against the warm-up on every
call. Times and peaks vary by machine, interpreter and load.

## Choosing an approach

The shared pool took about 186 ms at the median. Its 101 allocation calls
needed 10,100 residual searches. The independent pairs took 5.7 ms despite
150 calls because those calls needed only 300 searches on much smaller
graphs. Keeping 50 component results also carries overhead. Peak traced
memory was higher for the pairs. Split a model only where the underlying
resources really are independent.

For interchangeable teams or a fixed carton conversion, direct arithmetic
is a good fit. Halm earns its extra work when rules interact and callers
need checked assignments, shortage certificates or named conflicting
records. The comparison checks decisions common to both methods. The
direct calculations do not produce those additional diagnostics.
