"""Match invoiced cartons of tea to purchase orders and receiving counts."""

from dataclasses import dataclass

from halm import Assumption, Coverage, Problem, Sheaf

PACK_SIZES = (6, 12)


@dataclass(frozen=True)
class Line:
    ref: str
    cartons: int
    ordered_pack: int | None
    received: int | None

    @property
    def pack(self) -> str:
        return f"pack-{self.ref}"

    @property
    def receipt(self) -> str:
        return f"receipt-{self.ref}"


@dataclass(frozen=True)
class Invoice:
    lines: tuple[Line, ...]

    def build(self) -> tuple[Problem, tuple[str, ...]]:
        stalks: dict[str, tuple[int, ...]] = {}
        tables = {}
        rules = []
        evidence = []
        for line in self.lines:
            pieces = f"tins-{line.ref}"
            counts = {size: line.cartons * size for size in PACK_SIZES}
            stalks[line.pack] = PACK_SIZES
            stalks[pieces] = tuple(counts.values())
            tables[line.pack, pieces] = counts

            # An order may explicitly allow either pack. A receipt is required.
            if line.ordered_pack is not None:
                order = f"order-{line.ref}"
                rules.append(
                    Assumption(order, line.pack, [line.ordered_pack], sources=[order])
                )
            if line.received is None:
                evidence.append(Coverage(pieces, line.receipt, "open"))
            else:
                matches = [n for n in counts.values() if n == line.received]
                rules.append(
                    Assumption(line.receipt, pieces, matches, sources=[line.receipt])
                )

        model = Sheaf.from_cells(stalks, tables)
        problem = Problem(model, assumptions=rules, evidence=evidence)
        return problem, tuple(line.pack for line in self.lines)


def main() -> None:
    invoice = Invoice(
        (
            Line("green", cartons=3, ordered_pack=None, received=36),
            Line("black", cartons=3, ordered_pack=6, received=36),
            Line("mint", cartons=4, ordered_pack=12, received=None),
        )
    )
    problem, packs = invoice.build()
    result = problem.solve(project=packs)
    print("Whole invoice", result.feasibility, "with", result.evidence, "evidence")
    for group in result.components:
        print(*group.project, group.feasibility, "forced values", dict(group.forced))
    explanation = result.explain()
    for conflict in explanation.conflicts:
        print("Check together", *(rule.name for rule in conflict.assumptions))
    for gap in explanation.gaps:
        print("Request", gap.source)


if __name__ == "__main__":
    main()
