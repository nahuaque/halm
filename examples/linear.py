"""Estimate a point from three fixed readings and inspect their disagreement."""

from halm.linear import Edge, LinearSheaf


def sensor_graph() -> LinearSheaf:
    # Each sensor is a scalar. Its restriction from the point selects a
    # coordinate or their sum. The two maps on each edge land in R.
    return LinearSheaf(
        {"point": 2, "horizontal": 1, "vertical": 1, "total": 1},
        [
            Edge("x", "horizontal", "point", [[1]], [[1, 0]]),
            Edge("y", "vertical", "point", [[1]], [[0, 1]]),
            Edge("sum", "total", "point", [[1]], [[1, 1]]),
        ],
    )


def main() -> None:
    network = sensor_graph()
    sections = network.section_space()
    print("Unanchored section dimension", sections.dimension)
    print("Singular value threshold", sections.threshold)
    print("Basis residual norm", sections.residual_norm)

    # The two coordinate readings add to five. The third instrument reads six.
    fit = network.least_squares({"horizontal": 2, "vertical": 3, "total": 6})
    print("Solver status", fit.status, "after", fit.iterations, "iterations")
    print("Tolerances", fit.atol, fit.btol)
    print("Fixed readings", dict(fit.anchors))
    print("Estimated point", fit.values["point"])
    print("Signed edge residuals", dict(fit.residuals))
    print("Residual norm", fit.residual_norm)
    print("Free-coordinate normal residual norm", fit.normal_residual_norm)


if __name__ == "__main__":
    main()
