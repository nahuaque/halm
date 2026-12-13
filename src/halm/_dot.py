"""Graphviz export. Only generated IDs enter the graph syntax."""

import json

from ._diagnosis import Explanation
from ._search import Problem


def draw(problem: Problem, diagnosis: Explanation | None = None) -> str:
    lines = ["digraph halm {", "  rankdir=LR;"]
    nodes: dict[tuple[str, str], str] = {}

    def node(kind: str, key: str, label: str, shape: str, color: str = "") -> str:
        identifier = f"n{len(nodes)}"
        nodes[kind, key] = identifier
        style = f", color={color}, penwidth=2" if color else ""
        lines.append(
            f"  {identifier} [label={json.dumps(label, ensure_ascii=False)}, shape={shape}{style}];"
        )
        return identifier

    def edge(a: str, b: str, label: str = "") -> None:
        style = (
            f" [label={json.dumps(label, ensure_ascii=False)}, style=dashed]"
            if label
            else ""
        )
        lines.append(f"  {a} -> {b}{style};")

    conflicts = diagnosis.conflicts if diagnosis else ()
    blocked = {c for conflict in conflicts for c in conflict.cells}
    involved = {r.name for conflict in conflicts for r in conflict.assumptions}
    for cell in problem.model.base.cells:
        node("cell", cell, cell, "ellipse", "firebrick" if cell in blocked else "")
    for a, b in problem.model.base.covers:
        edge(nodes["cell", a], nodes["cell", b])
    for rule in problem.assumptions:
        identifier = node(
            "rule",
            rule.name,
            rule.name,
            "note",
            "firebrick" if rule.name in involved else "",
        )
        edge(identifier, nodes["cell", rule.cell], "restricts")
    link = problem.allocation
    if link:
        base = link.base
        for label, amounts in (("demand", base.demands), ("capacity", base.capacities)):
            for key, quantity in amounts.items():
                amount = (
                    "controlled"
                    if key in link.quantities
                    else "unknown"
                    if quantity is None
                    else str(quantity)
                )
                node("pool", key, f"{key}\n{label} {amount} {base.unit}", "box")
        for d, r in base.eligible:
            edge(
                nodes["pool", d],
                nodes["pool", r],
                f"fixed {base.fixed[d, r]}" if (d, r) in base.fixed else "",
            )
        for (d, r), (cell, v) in link.when.items():
            edge(nodes["cell", cell], nodes["pool", d], f"{r} when {v!r}")
        for key, (cell, _) in link.quantities.items():
            edge(nodes["cell", cell], nodes["pool", key], "quantity")
        for i, failure in enumerate(diagnosis.cuts if diagnosis else ()):
            cut = failure.cut
            label = f"Short by {cut.shortfall} {cut.unit}"
            if failure.choices:
                label += f"\nwhen {dict(failure.choices)!r}"
            marker = node("cut", str(i), label, "octagon", "darkorange")
            for key in (*cut.demands, *cut.resources):
                edge(marker, nodes["pool", key], "cut")
    return "\n".join([*lines, "}", ""])
