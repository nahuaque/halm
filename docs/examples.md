# Run the examples and benchmarks

Why can't two teams of two use four available slots? Which two records
disagree when a shipment arrives with twice the ordered quantity?
Run the [scheduling](https://github.com/nahuaque/halm/blob/main/examples/scheduling.py) and
[invoice reconciliation](https://github.com/nahuaque/halm/blob/main/examples/reconciliation.py) examples from the
root of a checkout or unpacked source distribution with Python 3.12+.

```sh
PYTHONPATH=src python3 -m examples.scheduling
PYTHONPATH=src python3 -m examples.tours
PYTHONPATH=src python3 -m examples.reconciliation
PYTHONPATH=src python3 -m examples.corrections
PYTHONPATH=src python3 -m examples.questions
PYTHONPATH=src python3 -m examples.broadcast
PYTHONPATH=src python3 -m examples.inspections
PYTHONPATH=src python3 -m examples.retention
PYTHONPATH=src python3 -m examples.overruns
PYTHONPATH=src python3 -m examples.observable
PYTHONPATH=src python3 -m examples.charge_bands
PYTHONPATH=src python3 -m examples.source_budgets
PYTHONPATH=src python3 -m examples.cap_exceptions
PYTHONPATH=src python3 -m examples.implicit_exceptions
PYTHONPATH=src python3 -m examples.exception_benchmark --repeat 3
PYTHONPATH=src python3 -m examples.print_run
PYTHONPATH=src python3 -m examples.workshop
PYTHONPATH=src python3 -m examples.metric
PYTHONPATH=src python3 -m examples.benchmark --repeat 30
```

The [tour booking example](https://github.com/nahuaque/halm/blob/main/examples/tours.py)
checks [single-unit transfers under fixed subtotals](allocation.md#unit-transfers-under-fixed-subtotals).
Checking each site's seat count separately suggests all plans are
reachable. Enforcing the three counts together isolates one of four plans.
The [retention example](retention.md) shows why four checks on any one
path can require thirteen checks to remain available.
The [observable charges example](observable.md) compares the costs
and menus with and without immediate feedback on retrieval costs.
The [charge bands experiment](charge-bands.md) tests when a late flag
suffices and when it helps to adjust a threshold after an earlier reply.
The [source budget experiment](source-budgets.md) compares those
policies with the same limits on available checks and prices standby fees.
The [cap exceptions experiment](cap-exceptions.md) tests whether an
old policy still obtains enough evidence when a charge exceeds its cap.
The [implicit solver and benchmark](implicit-exceptions.md) replan
without listing all combinations of checks that might exceed their caps.

For numerical examples, see the [three-sensor fit](linear.md) and the
optional [shared calibration fit](calibration.md) with `halm[robust]`.

## Comparative benchmarks

The [benchmark report](benchmarks.md) compares 12 synthetic cases with
independent arithmetic on the same inputs. Scheduling projects onto job
locations. Reconciliation projects onto the pack size for each invoice
line. Compare evidence, feasibility, multiplicity, forced values and
missing sources for each component and the whole query. A single missing
receipt can leave the global answer open while 99 other lines are settled.

Examples ship in the source distribution. The wheel check runs the
packaged tests against an isolated installation. Tests check
decisions and work counts without imposing machine-specific timing limits.
