"""Can a booking tool reach every seating plan by adjusting one count at a time?"""

from halm.flow import Allocation, Reachability


def bookings() -> tuple[Allocation, dict[str, str], dict[str, int]]:
    """Each request can use two consecutive tours. The last requests two seats."""
    tours = ("09", "10", "11", "12", "13", "14")
    sites = dict(zip(tours, "ABCBCA", strict=True))
    requests = {"a": 1, "b": 1, "c": 1, "d": 1, "e": 2}
    seats = Allocation(
        requests,
        dict.fromkeys(tours, 2),
        [(name, t) for i, name in enumerate(requests) for t in tours[i : i + 2]],
        unit="seat",
    )
    return seats, sites, {"A": 2, "B": 1, "C": 3}


def separate_checks(
    seats: Allocation, sites: dict[str, str], totals: dict[str, int]
) -> dict[str, Reachability]:
    """Keep the grand total and just one site's count at a time."""
    return {
        site: seats.reachability(
            {t: s if s == site else "rest" for t, s in sites.items()},
            {site: count, "rest": sum(totals.values()) - count},
        )
        for site, count in totals.items()
    }


def main() -> None:
    seats, sites, totals = bookings()
    for site, check in separate_checks(seats, sites, totals).items():
        print(site, "alone", check.connectivity, len(check.witnesses), "plans")
    joint = seats.reachability(sites, totals)
    print("All site counts", joint.connectivity)
    print("Seats by tour", joint.resources)
    for i, component in enumerate(joint.components, 1):
        print("Component", i)
        for plan in component:
            assert seats.verify(joint.witnesses[plan])
            print("  ", plan)


if __name__ == "__main__":
    main()
