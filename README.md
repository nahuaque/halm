# Halm

[![CI](https://github.com/nahuaque/halm/actions/workflows/ci.yml/badge.svg)](https://github.com/nahuaque/halm/actions/workflows/ci.yml)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue)](https://github.com/nahuaque/halm/blob/main/pyproject.toml)
[![MIT license](https://img.shields.io/badge/license-MIT-green)](https://github.com/nahuaque/halm/blob/main/LICENSE)

**Computational sheaf theory for Python**

Halm models how local descriptions of a system fit together. An observation
can be projected into different representations. If two routes lead to the
same representation, they must give the same answer for every input.

Halm builds finite sheaves from cells or relations, checks partial
observations, searches for compatible completions and explains conflicts.
Across two versions it can [test which revisions matter together](#which-revisions-matter-together).
When several conflicts overlap, it can [plan the least costly set of checks](#plan-which-records-to-inspect).
When several answers fit, it can rank the next observations to collect.
With finite bounds on missing evidence, it can identify what holds in
every case and [which check would settle a decision](#which-check-will-settle-a-decision).
Its allocation solver checks whether eligible resources can cover demand
and quantifies shortages exactly. Finite choices can control eligibility,
[demand and capacity](#let-choices-set-demand-and-capacity) within one allocation graph.
For measurements, Halm can report local distances and check several
tolerances against the same observations.

The core requires Python 3.12 or later and has no runtime dependencies.
The optional [linear graph module](#fit-a-linear-sheaf-on-a-graph) uses
NumPy and SciPy. See the [design and roadmap](https://github.com/nahuaque/halm/blob/main/docs/design.md) for the
algorithms and their limits.

## Installation

Install the core package with `python -m pip install halm`. For sparse
linear sheaves, use `python -m pip install 'halm[linear]'`. The runnable
examples live in the source distribution and the
[GitHub repository](https://github.com/nahuaque/halm).

## A commuting diamond

A sensor records a temperature in two units. Either unit should lead to
the same classification. Each cell has a finite set of possible values
(its *stalk*). Each directed cover has a lookup table (its *restriction*).

```python
from halm import Sheaf

model = Sheaf.from_cells(
    stalks={
        "reading": ["low", "high"],
        "celsius": [5, 20],
        "fahrenheit": [41, 68],
        "band": ["cool", "warm"],
    },
    restrictions={
        ("reading", "celsius"): {"low": 5, "high": 20},
        ("reading", "fahrenheit"): {"low": 41, "high": 68},
        ("celsius", "band"): {5: "cool", 20: "warm"},
        ("fahrenheit", "band"): {41: "cool", 68: "warm"},
    },
)

assert model.restrict("reading", "band", "high") == "warm"
```

Changing the last table to classify 68 as `"cool"` raises `PathConflict` at
construction. Its `input_value`, `paths` and `images` show exactly where the
routes disagree. All model validation errors derive from `ModelError`.

`Sheaf.from_cells` infers the base from the two mappings. To reuse a topology
or detect omitted covers, construct `Base(cells, covers)` explicitly and pass
it to `Sheaf(base, stalks, restrictions)`. Supply only immediate covers.
Identity and longer restrictions are implicit. Each lookup table must have
exactly the keys in its source stalk and values in its target stalk.

Use nonempty string IDs and distinct stalk values made of strings, integers
or tuples of those values. Empty stalks are valid. Halm copies the inputs
into an immutable model.

## Check observations

Two probes report the same level in different units. Project both readings
to millimetres and keep the source of each reading attached.

```python
from halm import Assignment, Observation, Sheaf

probes = Sheaf.from_cells(
    stalks={"cm": [2, 3], "mm": [20, 30], "level_mm": [20, 30]},
    restrictions={
        ("cm", "level_mm"): {2: 20, 3: 30},
        ("mm", "level_mm"): {20: 20, 30: 30},
    },
)
readings = Assignment([
    Observation("cm", 2, sources=["probe-a:7"]),
    Observation("mm", 30, sources=["probe-b:9"]),
])
report = probes.check(readings)
assert report.missing == ("level_mm",)
conflict, = report.mismatches
assert conflict.target == "level_mm"
assert {p.value: p.observation.sources for p in conflict.projections} == {
    20: ("probe-a:7",),
    30: ("probe-b:9",),
}
```

Each comparison reports `agree`, `mismatch` or `unevaluated`. Halm compares
the projections even when nobody supplied a value at the target. That cell
stays in `missing`, and covers with an absent endpoint stay in
`unevaluated_covers`. A single projected reading leaves the comparison
unevaluated. Multiple paths carrying that same observation count once.

## Measure local disagreement

A probe and a display differ by 4 mm. If one step of tolerance allows
2 mm, how many steps cover that gap?

```python
from halm import Assignment, Metric, Sheaf

levels = Sheaf.from_cells(
    {"probe": [20, 24], "display": [20, 24]},
    {("probe", "display"): {20: 20, 24: 24}},
)
observed = Assignment({"probe": 20, "display": 24})
report = levels.measure(observed, Metric("mm", scale=2))
gap = report.observed["display"]
assert gap.distance == 4 and gap.scaled_distance == 2
tight, boundary = report.sweep([1, 2])
assert tight.outside == ("display",)
assert boundary.status == "within"
assert not levels.check(observed).is_section
```

The boundary is inclusive. A missing reading can leave the result
`undetermined` even when every measured distance is within tolerance.
The [relay example](https://github.com/nahuaque/halm/blob/main/examples/metric.py) shows how a proposed reading
can change the apparent gaps. Pass it via `estimates=` to keep those
comparisons separate. See the [metric contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl12-metric-assignments)
for vector distances, categorical data and comparisons with different units.

## Build a model from relations

A relation supplies allowed tuples over ordered field IDs. Halm turns each
row into a possible value at the relation cell, with one projection per field.
Use `section` when you already have a complete choice of rows and field values.

```python
from halm import Assignment, Sheaf
from halm.finite import Relation

jobs = ("job_1", "job_2")
schedule = Sheaf.from_relations(
    domains={job: ("A", "B") for job in jobs},
    relations=[
        Relation("together", jobs, rows=[("A", "A"), ("B", "B")]),
        Relation("slots", jobs, rows=[("A", "A"), ("A", "B"), ("B", "A")]),
    ],
)
choice = Assignment({
    "together": ("A", "A"), "slots": ("A", "A"),
    "job_1": "A", "job_2": "A",
})
section = schedule.section(choice)
assert section.values["job_2"] == "A"
```

`section` raises `ModelError` if a cell is missing or any comparison fails.
For partial data, `check` reports what can already be compared. It leaves
the question of whether an assignment can be completed open.

## Solve for the fields that matter

Two machines can run a job at site A. A third machine at B is unavailable.
Can we commit to a site before choosing a machine?

```python
from halm import Assignment, Limits, Problem, Sheaf

machines = Sheaf.from_cells(
    stalks={"machine": [1, 2, 3], "site": ["A", "B"], "available": [0, 1]},
    restrictions={
        ("machine", "site"): {1: "A", 2: "A", 3: "B"},
        ("machine", "available"): {1: 1, 2: 1, 3: 0},
    },
)
problem = Problem(machines, observed=Assignment({"available": 1}))
sites = problem.solve(project=["site"])
assert sites.multiplicity == "one"
assert sites.forced == {"site": "A"}
assert problem.verify(sites.witnesses[0])

choices = problem.solve(project=["machine"])
assert choices.multiplicity == "multiple"
assert choices.answers == ({"machine": 1}, {"machine": 2})

partial = problem.solve(project=["machine"], limits=Limits(nodes=2))
assert partial.computation == "limited"
assert partial.feasibility == "feasible"
assert partial.multiplicity == "undetermined"
```

By default Halm treats the alternatives as complete. Omit `project` to
consider all cells, or pass `project=()` to ask only about feasibility.
`witnesses` contains checked sections and `answers` shows their requested
fields. Use `multiplicity` to distinguish zero, one, multiple and undetermined
answers. `Limits(examples=1)` keeps just one example while still searching
for evidence of ambiguity.

## Explain a conflict or a missing input

Two jobs must run together and each site has one slot. To find out which
rules are necessary for the conflict, start with all possible pairs and
give each restriction a name. Halm can then test each relaxation without
changing the model or the observations.

```python
from itertools import product

from halm import Assumption, Coverage, Problem, Sheaf
from halm.finite import Relation

jobs = ("job_1", "job_2")
sites = ("A", "B")
pairs = tuple(product(sites, repeat=2))
model = Sheaf.from_relations(
    {job: sites for job in jobs}, [Relation("plan", jobs, pairs)]
)
together = Assumption("together", "plan", [("A", "A"), ("B", "B")])
one_a = Assumption("one-A", "plan", [p for p in pairs if p != ("A", "A")],
                   sources=["slots:A"])
one_b = Assumption("one-B", "plan", [p for p in pairs if p != ("B", "B")],
                   sources=["slots:B"])

problem = Problem(model, assumptions=[together, one_a, one_b])
result = problem.solve(project=jobs)
assert result.feasibility == "infeasible"
conflict, = result.explain().conflicts
assert conflict.minimal is True
assert [rule.name for rule in conflict.assumptions] == ["one-A", "one-B", "together"]

missing = Coverage("plan", "slots:B", "open")
partial = Problem(model, assumptions=[together, one_a], evidence=[missing])
pending = partial.solve(project=jobs)
assert pending.feasibility == "undetermined"
assert pending.explain().gaps == (missing,)

# A second slot at A makes the pair feasible. Replay with the same inputs.
expanded = Problem(model, assumptions=[together, one_b])
record = expanded.solve(project=jobs).to_json()
restored = expanded.replay(record)
assert restored.forced == {"job_1": "A", "job_2": "A"}
assert expanded.verify(restored.witnesses[0])
```

`minimal=True` means removing any remaining assumption permits a solution
in that component. A limited or cancelled diagnosis can leave `minimal=None`.
Missing or incomparable sources leave the affected component undecided.
Independent components still report their own conclusions.

Keep the original problem alongside the JSON record. Replay checks the
input digests, repeats the bounded search and verifies the witnesses.
See the [replay contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#replaying-an-analysis) for limits
and version requirements.

## Plan which records to inspect

A sculpture needs an indoor gallery, but the booking lists the courtyard.
Checking the booking alone leaves a second difficulty. The north gallery's
ceiling is too low and the south gallery's door is too narrow.

```python
from halm import Assumption, Inspection, Problem, Sheaf

rooms = Sheaf.from_cells({"room": ("north", "south", "courtyard")}, {})
result = Problem(rooms, assumptions=[
    Assumption("ceiling", "room", ["south", "courtyard"]),
    Assumption("door", "room", ["north", "courtyard"]),
    Assumption("indoors", "room", ["north", "south"], sources=["loan-terms"]),
    Assumption("reservation", "room", ["courtyard"]),
]).solve()

report = result.plan_inspections([
    Inspection("Read loan terms", "indoors", cost=3),
    Inspection("Check calendar", "reservation", cost=2),
    Inspection("Check both measurements", ["ceiling", "door"], cost=2),
])
assert report.status == "optimal" and report.cost == 3
plan, = report.plans
assert [item.name for item in plan.inspections] == ["Read loan terms"]
assert plan.problem.verify(plan.witness)
assert plan.witness.values["room"] == "courtyard"
assert result.feasibility == "infeasible"
```

The indoor requirement belongs to both conflicts. Reading the loan terms
costs three units. Checking the calendar and both measurements costs four.
The witness shows what would fit if the indoor requirement were set aside.
The lender may confirm that requirement, leaving the original conflict intact.

The [exhibition example](https://github.com/nahuaque/halm/blob/main/examples/inspections.py)
prices the measurements separately and shows how three plans can tie.
See the [inspection contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl15-least-cost-inspections)
for cost units, search limits and cases where no plan is available.

## Compare a correction with the original result

Three cartons were first recorded as 18 tins. The corrected receipt says
36. The green tea pack size changes from six to twelve. The independent
black tea count stays fixed.

```python
from halm import Assignment, Problem, Sheaf

goods = Sheaf.from_cells(
    {"green-pack": (6, 12), "green-tins": (18, 36), "black-tins": (24,)},
    {("green-pack", "green-tins"): {6: 18, 12: 36}},
)
fields = ("green-pack", "black-tins")
initial = Problem(goods, Assignment({"green-tins": 18}))
before = initial.solve(project=fields)
record = before.to_json()

corrected = Problem(goods, Assignment({"green-tins": 36}))
after = corrected.solve(project=fields, reuse=before)
change = initial.replay(record).compare(after)
assert change.comparable
assert change.changed_inputs == ("evidence",)
assert change.forced_changes == {"green-pack": (6, 12)}
assert [after.components[i].cells for i in after.reused_indices] == [("black-tins",)]
assert after.version == corrected.solve(project=fields).version
```

`before.compare(after)` also works on two independent solves. Check
`incomparable_reasons` when the model, query or limits change, evidence
is missing or a search stops early. See the [comparison contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl08-comparing-versions)
and the [100-line correction example](https://github.com/nahuaque/halm/blob/main/examples/corrections.py).

## Which revisions matter together?

A rehearsal schedule says Monday and the room booking says Tuesday.
Both records are revised and they still disagree. Would either revision
alone have resolved the conflict?

```python
from halm import Assignment, Problem, Sheaf

days = ("Mon", "Tue")
model = Sheaf.from_cells(
    {"schedule": days, "booking": days},
    {("schedule", "booking"): {day: day for day in days}},
)
before = Problem(model, Assignment({"schedule": "Mon", "booking": "Tue"}))
after = Problem(model, Assignment({"schedule": "Tue", "booking": "Mon"}))
report = before.solve(project=()).counterfactuals(after.solve(project=()))
assert report.status == "complete"
assert [row.feasible for row in report.rows] == [False, True, True, False]
assert report.feasibility.offsets == (("cell:booking",), ("cell:schedule",))
```

Either revision alone would have worked. The two middle rows are
hypothetical. Each row keeps the exact problem, all distinct projected
answers, sample witnesses and every minimal assumption conflict.
Use `groups={"reschedule": ["cell:booking", "cell:schedule"]}` if the
two records must always change together.

The [workshop example](https://github.com/nahuaque/halm/blob/main/examples/workshop.py)
shows how either of two changes can make a booking feasible while both
are needed to offer the full choice of rooms. See the
[counterfactual contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl17-counterfactual-comparisons)
for evidence keys, effect summaries and search limits.

## Choose the next observation

A parcel is in one of four bins. Asking which aisle it occupies leaves
two possible bins either way. Asking whether it is in bin 1 can leave
three. At equal cost, the aisle check gives the better worst case.

```python
from halm import Limits, Problem, Question, Sheaf

bins = Sheaf.from_cells({"bin": (1, 2, 3, 4)}, {})
result = Problem(bins).solve(limits=Limits(examples=1))
questions = [
    Question("aisle", "bin", outcomes={1: "A", 2: "A", 3: "B", 4: "B"}),
    Question("bin 1?", "bin", outcomes={1: "yes", 2: "no", 3: "no", 4: "no"}),
]
ranking = result.rank_questions(questions, max_answers=4)
assert len(result.answers) == 1
assert ranking.answer_count == 4
assert [s.question.name for s in ranking.best] == ["aisle"]
assert ranking.best[0].counts == {"A": 2, "B": 2}
assert [s.worst_case for s in ranking.scores] == [2, 3]
```

Ranking runs its own bounded search. Only a complete count supports a
recommendation. If `best` is empty, check `status`. The question may
already be settled, no candidate may distinguish the answers, or the
evidence or search may be incomplete. See the [ranking contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl09-next-observation-ranking)
and [schedule example](https://github.com/nahuaque/halm/blob/main/examples/questions.py) for ties and observation costs.

## Which check will settle a decision?

A live show needs three uninterrupted hours in one studio. The main
studio has two, three or four hours free. The loft has zero or two.
Can we book the show before both calendars arrive?

```python
from halm import AllocationRelation, Problem, Question, Sheaf
from halm.flow import Allocation

rooms = ("main", "loft")
hours = Allocation(
    {"show": 3}, {"main": None, "loft": None},
    [("show", room) for room in rooms], unit="hour",
)
problem = Problem(
    Sheaf.from_cells({"studio": rooms}, {}),
    allocation=AllocationRelation(
        hours, when={("show", room): ("studio", room) for room in rooms}
    ),
)
assert problem.solve().evidence == "open"
report = problem.completions(
    quantities={"main": (2, 3, 4), "loft": (0, 2)}, project=["studio"]
)
assert report.feasibility == "some"
assert report.if_feasible == {"studio": "main"}
assert not report.invariant

ranking = report.rank_for_decision([
    Question("Loft open?", "loft", outcomes={0: "no", 2: "yes"}),
    Question("Three hours in main?", "main", outcomes={2: "no", 3: "yes", 4: "yes"}),
])
check, = ranking.best
assert check.possibilities == {"no": {"infeasible"}, "yes": {"feasible"}}
```

Four of six calendars allow the show. Asking about the loft splits them
evenly, but either reply leaves the booking undecided. Asking about the
main studio settles feasibility either way.

The [broadcast example](https://github.com/nahuaque/halm/blob/main/examples/broadcast.py)
also covers a day when one studio is guaranteed to be free. It uses
`target=Question("Where?", "studio")` to decide which room to book.
See the [bounded evidence contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl13-bounded-evidence-completions)
for correlated inputs, limits and counterexamples.

## Investigate a delayed sensor reading

Which float switch should you check to recover a tank's water level?
The [tank investigation](https://github.com/nahuaque/halm/blob/main/examples/investigation.py) follows one sample
from a missing gauge packet to a verified level. Once the packet arrives,
the 6 cm switch splits four possible levels evenly. A calibration correction
shifts the range down by 1 cm. The 5 cm switch now gives the even split.

The example follows the revised recommendation, checks the remaining
possibilities after each reading and replays the original analysis. See
the [outcome counts](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl10-tank-investigation) or run it
from the root of a checkout or unpacked source distribution.

```sh
PYTHONPATH=src python3 -m examples.investigation
```

## Allocate shared capacity

Two workshops need three teaching hours each. Only Ada can cover the lab.
Even with six hours available overall, the lab is one hour short.

```python
from halm.flow import Allocation

hours = {"lab": 3, "seminar": 3}
eligible = [("lab", "Ada"), ("seminar", "Ada"), ("seminar", "Ben")]
week = Allocation(hours, {"Ada": 2, "Ben": 4}, eligible, unit="hour")
cut, = week.solve().cuts
assert cut.demands == ("lab",)
assert cut.resources == ("Ada",)
assert cut.shortfall == 1
assert week.verify_cut(cut)

revised = Allocation(hours, {"Ada": 3, "Ben": 3}, eligible, unit="hour")
result = revised.solve()
assert result.witness is not None and revised.verify(result.witness)
assert result.forced["seminar", "Ben"] == 3
assert result.forced["seminar", "Ada"] == 0
```

Use `fixed={("lab", "Ada"): 2}` to commit exactly two hours on that arc.
The default integer mode permits splitting whole hours across teachers.
For fractional hours choose `mode="rational"` and use `fractions.Fraction`.
Give every demand and resource a distinct ID. `None` marks an unknown
quantity and leaves that connected group undecided. See the
[allocation contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl05-exact-allocation) for evidence,
verification and work limits.

## Combine choices with capacity

Two jobs each need one slot at their chosen site. Each site has one free
slot. Can both jobs run at the same site?

```python
from itertools import product

from halm import AllocatedSection, AllocationRelation, Problem, Sheaf
from halm.finite import Relation
from halm.flow import Allocation

jobs = ("first", "second")
sites = ("A", "B")
domains = {job: sites for job in jobs}
slots = Allocation(
    demands={job: 1 for job in jobs},
    capacities={"A": 1, "B": 1},
    eligible=product(jobs, sites),
    unit="slot",
)
# Each (job, site) arc is enabled exactly when that job chooses that site.
locations = AllocationRelation(
    slots, when={(job, site): (job, site) for job, site in slots.eligible}
)
together = Sheaf.from_relations(
    domains, [Relation("together", jobs, [(site, site) for site in sites])]
)
blocked = Problem(together, allocation=locations).solve(project=jobs)
assert blocked.feasibility == "infeasible"
failures = blocked.explain().cuts
assert len(failures) == 2
assert all(locations.verify_cut(f) and f.cut.shortfall == 1 for f in failures)

# Remove the co-location rule. The jobs still draw on the same two slots.
separate = Problem(Sheaf.from_cells(domains, {}), allocation=locations)
result = separate.solve(project=jobs)
assert result.multiplicity == "multiple"
for witness in result.witnesses:
    assert isinstance(witness, AllocatedSection) and separate.verify(witness)
    assert witness.values["first"] != witness.values["second"]
    assert sum(witness.allocation.values()) == 2
```

`when` maps an eligible arc to a `(cell, value)` condition. Other arcs
remain available. Several jobs can depend on one cell, and multiple
resources can satisfy the same choice. `multiplicity` counts distinct
answers on the requested finite fields. Each witness includes one checked
allocation. See the [composition contract](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl06-composed-search)
for partial choices, evidence and work limits.

## Let choices set demand and capacity

A print shop needs the same number of maps and tickets. Each sheet
holds two copies of one design. A regular carton contains 90 sheets
and a large one contains 120. Which carton must the shop use for
120 copies of each design?

```python
from halm import AllocationRelation, Assignment, Problem, Sheaf
from halm.flow import Allocation

choices = Sheaf.from_cells({"copies": (80, 120), "carton": ("regular", "large")}, {})
stock = Allocation(
    {"map": None, "ticket": None}, {"paper": None},
    [("map", "paper"), ("ticket", "paper")], unit="sheet",
)
sheets = {80: 40, 120: 60}
run = AllocationRelation(stock, quantities={
    "map": ("copies", sheets),
    "ticket": ("copies", sheets),
    "paper": ("carton", {"regular": 90, "large": 120}),
})
order = Problem(choices, Assignment({"copies": 120}), allocation=run)
assert order.solve(project=["carton"]).forced == {"carton": "large"}

small = run.bind({"copies": 120, "carton": "regular"})
cut, = small.solve().cuts
assert small.verify_cut(cut) and cut.shortfall == 30
```

Set each controlled amount to `None` in the base allocation. Its table
must give an exact quantity for every value of the controlling cell.
An endpoint with neither an amount nor a table stays unknown.

The [print run example](https://github.com/nahuaque/halm/blob/main/examples/print_run.py)
combines these tables with paper eligibility and ranks questions about
the order. See [conditional quantities](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl16-conditional-quantities)
for fixed commitments, conversion tables and partial choices.

## Fit a linear sheaf on a graph

Two endpoints of a path have fixed readings of 2 and 8. Which reading at
the middle vertex minimizes the sum of squared differences on the edges?
This example requires the `linear` extra.

```python
from math import isclose, sqrt

from halm import Metric
from halm.linear import LinearSheaf

path = LinearSheaf.constant(
    ["left", "middle", "right"],
    {"first": ("left", "middle"), "second": ("middle", "right")},
)
assert path.coboundary().shape == (2, 3)
assert path.laplacian().shape == (3, 3)
assert path.section_space().dimension == 1

fit = path.least_squares({"left": 2, "right": 8})
assert fit.status == "converged"
assert isclose(fit.values["middle"][0], 5.0)
assert isclose(fit.residual_norm, sqrt(18))

gaps = path.measure(fit.anchors, Metric("mm"), estimates=fit.estimates)
assert gaps.largest_observed() is None
assert gaps.estimated["first"].estimated_cells == ("middle",)
```

The endpoints stay fixed. Even the best fit leaves a difference of three
on each edge. `fit.anchors` records the supplied readings and `fit.residuals`
shows each signed difference. Both edges need the estimated middle reading,
so neither contributes to the largest observed distance.

For vector-valued vertices and rectangular maps, run
`python3 -m examples.linear` after installing the extra. The
[sensor example](https://github.com/nahuaque/halm/blob/main/examples/linear.py) estimates a point from three
inconsistent readings. The operators and fitting algorithm are sparse.
The optional [full section basis](https://github.com/nahuaque/halm/blob/main/docs/design.md#hl11-linear-sheaves-on-graphs)
uses a size-limited dense calculation.

## Worked examples and benchmarks

Why can't two teams of two use four available slots? Which two records
disagree when a shipment arrives with twice the ordered quantity?
Run the [scheduling](https://github.com/nahuaque/halm/blob/main/examples/scheduling.py) and
[invoice reconciliation](https://github.com/nahuaque/halm/blob/main/examples/reconciliation.py) examples from the
root of a checkout or unpacked source distribution with Python 3.12+.

```sh
PYTHONPATH=src python3 -m examples.scheduling
PYTHONPATH=src python3 -m examples.reconciliation
PYTHONPATH=src python3 -m examples.corrections
PYTHONPATH=src python3 -m examples.questions
PYTHONPATH=src python3 -m examples.broadcast
PYTHONPATH=src python3 -m examples.inspections
PYTHONPATH=src python3 -m examples.print_run
PYTHONPATH=src python3 -m examples.workshop
PYTHONPATH=src python3 -m examples.metric
PYTHONPATH=src python3 -m examples.benchmark --repeat 30
```

The [benchmark report](https://github.com/nahuaque/halm/blob/main/docs/benchmarks.md) compares Halm with direct
calculations on 12 synthetic cases. It shows how sharing capacity across
100 jobs changes the cost of search and how a missing receipt affects
one line of a 100-line invoice. The wheel contains only the library.

## Development

From a checkout, run the wheel check with Python 3.12+ and uv 0.13.13.
It builds both distributions offline, checks the archives, installs the wheel
into a temporary environment and runs the tests there.

```sh
python3 scripts/verify_wheel.py
```

Run `python3 scripts/verify_wheel.py --linear` to install the wheel's
numerical extra and run the full suite. This option can fetch dependencies.
Set `UV_OFFLINE=1` to use a populated uv cache. The numerical tests are
skipped in the core-only environment.

## Publishing

Run [Publish to PyPI](https://github.com/nahuaque/halm/actions/workflows/publish.yml)
manually on `main` with the package version and full reviewed commit SHA.
The workflow builds once and passes `--dist dist` to the wheel checker
for both installations. Only the upload job uses the `pypi` environment
and PyPI Trusted Publishing.
