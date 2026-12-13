"""Binary checks that all have to remain available for an optimal policy."""

from itertools import product

from halm.adaptive import Check, Reply, plan_allocation
from halm.flow import Allocation


def family(r: int) -> tuple[Allocation, tuple[Check, ...]]:
    """Construct the instance in the retention guide, of optimum 8r + 3."""
    if type(r) is not int or r < 1:
        raise ValueError("Expected a positive bit count")
    words = tuple("".join(bits) for bits in product("01", repeat=r))
    pairs = {
        group: [(f"{group}.{i}.0", f"{group}.{i}.1") for i in range(r)]
        for group in ("prefix", "left", "right")
    }
    markers = ("left", "right")
    singles = [item for block in pairs.values() for pair in block for item in pair]
    singles.extend(markers)
    tokens = ["spare", *(f"token.{word}" for word in words)]
    model = Allocation(
        {**{f"need.{s}": 1 for s in singles}, "tokens": 2},
        dict.fromkeys(singles + tokens, 1),
        [(f"need.{s}", s) for s in singles] + [("tokens", t) for t in tokens],
        unit="piece",
    )

    checks = [
        Check(f"read.{group}.{i}", [Reply("0", [a]), Reply("1", [b])], cost=1)
        for group, block in pairs.items()
        for i, (a, b) in enumerate(block)
    ]
    for word in words:
        checks.append(
            Check(
                f"switch.{word}",
                [Reply(side, [side, f"token.{word}"]) for side in markers],
                cost=2 * r + 1,
            )
        )

    def complement(group: str, word: str) -> list[str]:
        return [
            pair[1 - int(bit)] for pair, bit in zip(pairs[group], word, strict=True)
        ]

    for active, s, t in product(markers, words, words):
        inactive = "right" if active == "left" else "left"
        units = [
            inactive,
            *(x for pair in pairs[inactive] for x in pair),
            *complement("prefix", s),
            *complement(active, t),
            "spare" if s == t else f"token.{t}",
        ]
        checks.append(
            Check(f"finish.{active}.{s}.{t}", [Reply("done", units)], cost=4 * r + 2)
        )
    return model, tuple(checks)


def main() -> None:
    model, checks = family(1)
    result = plan_allocation(model, checks)
    print("All checks", result.status, result.cost, len(result.retained))
    for check in checks:
        if check.name.startswith("switch."):
            reduced = plan_allocation(model, [c for c in checks if c != check])
            print("Without", check.name, reduced.status, reduced.cost)


if __name__ == "__main__":
    main()
