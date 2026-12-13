# How many checks must stay available?

An [adaptive allocation policy](adaptive.md) checks one source at a time
until the verified resources can meet demand. A short investigation can
still require a large catalogue. With one hidden case and at most two
replies per check, **every optimal policy can require exponentially many
distinct checks across its branches**, even among checks with the same
price and eligibility pattern.

This page derives a general upper bound and constructs a lower bound for
the stated model. The two bounds agree on exponential growth for binary
replies with one case. The constants in the exponents differ. The
construction allows a single reply to verify many resources. If each
reply verifies at most one unit, a sharp polynomial bound holds for
fixed reply count and one case. The gap for bundles of constant size
greater than one remains open in this analysis.

## Two different costs

Let `k` be total unit demand, `h` the number of cases and `d` the maximum
number of replies to a check. A complete policy is a tree. Take the
maximum path cost when pricing it, and the union of check names across
the tree when counting the required menu. Optimize these in that order.
Any subset preserving the optimal price admits such a tree, and retaining
the union of any optimal tree's checks preserves that price.

For a hard limit on the number of checks or a fee for retaining each
one, see the [source budget experiment](source-budgets.md).

For context, [worst-case adaptive submodular cover](https://arxiv.org/abs/2210.13694)
studies the cost of reaching a target through observations. Here we also
ask how many different checks have to remain available. A case-disclosing
reply can make a previously unhelpful check useful, so diminishing returns
for the value of information cannot be assumed.

## A depth bound

For verified IDs `U`, write `r(U)` for the maximum number of demand units
they can cover. Split demands into unit copies for the argument. Matchable
resource sets form a [transversal matroid](https://bpb-us-e1.wpmucdn.com/blogs.gwu.edu/dist/3/152/files/2016/04/TransversalNotes-2ltphpb.pdf).
In particular, if adding a bundle `R` gives no increase, it cannot increase
the rank after any further additions either. One proof places an independent
indeterminate at each allowed entry of the demand-by-resource matrix and
zero elsewhere. Nonzero minors correspond to matchings because different
matchings contribute distinct monomials. Thus `r` is column rank. A bundle
already in the span stays in the span as columns are added.

Keep the surviving cases `S` and verified IDs `U`. A reply allowing cases
`A` and verifying IDs `R` is possible exactly when `S ∩ A` is nonempty
for an unopened check. Move to `(S ∩ A, U ∪ R)`.

Suppose a check has a possible reply preserving both `S` and `r(U)`.
The adversary can give that reply. We can skip the check and follow the
continuation for this reply. All later answer combinations remain possible
because checks vary independently within each case. The rank argument
guarantees that every successful continuation still reaches full demand.
Recompute the allocation using the actual verified IDs at the leaf.
This transformation can only decrease path prices and the required menu.
It also eliminates rereads, since the previously observed reply would
preserve both quantities. This is why the planner needs no opened-check
mask.

On every remaining edge either rank increases or the number of cases
decreases. A successful policy therefore needs at most `L = k + h − 1`
checks per path. The whole tree uses at most
`1 + d + ... + d^(L−1)` checks, counting internal nodes. The sum is zero
when `L=0`. With an empty catalogue the only possible success is immediate.

## A sharp bound for one unit per reply

Assume one case, positive demand, a successful strategy, and at most
one unit verified per reply. Then at most **`C(k+d−1,d)` checks** need
to remain available, where `C` denotes a binomial coefficient. In
particular two possible replies give at most `k(k+1)/2` checks.

**Price.** Scan checks in increasing price order, breaking ties by name.
Skip a check permanently if any reply would leave the current rank
unchanged. Otherwise open it. For any path of this strategy, construct
a complete reply vector by assigning each skipped check a dependent
reply at the time it was skipped. Keep the actual observed replies and
fill the unexamined suffix arbitrarily. Independence makes this vector
admissible. At every price prefix the selected units span all units in
that prefix, including any initially verified units. Thus the scan
obtains each additional rank at the earliest possible price in this
vector. It cannot run out below target rank, since that would exhibit an
impossible vector. Its path price is the minimum certificate price even
for someone who knew the answers in advance but still had to verify
the units. On the worst path this lower bound proves optimality.

**Count.** Use the matrix above, with `k` rows. For each check multiply
the linear forms `z · v` over its possible unit columns `v`, using zero
for an empty reply. Repeat a factor as needed to make the homogeneous
degree exactly `d`. Restrict `z` to the annihilator of the span already
verified. The product is a nonzero polynomial there precisely when
every reply increases rank. When a check is chosen, every earlier check
has zero restriction, because it was skipped or its actual reply is
already verified. The chosen polynomial therefore lies outside the span
of all earlier polynomials. This applies across all paths in the same
fixed price order. The space of degree-`d` homogeneous polynomials in
`k` variables has dimension `C(k+d−1,d)`. This uses the dimension argument
of [Deza and Frankl](https://www.renyi.hu/~pfrankl/j44.pdf).

**Sharpness.** Require any `k` distinct IDs among `k+d−1`. Offer one
unit-price check per `d`-subset returning an arbitrary member. With
the complete menu, choose any subset of still unseen IDs until `k`
are verified. Omit even one subset and every remaining check could
return an ID outside it. There are only `k−1` such IDs. Therefore all
checks must remain available, though each path needs only `k` of them.
The scan proves the bound. The general solver below optimizes menu
size as well.

## Why an exponential menu can be necessary

Choose an integer `r ≥ 1`. In this construction `r` counts bits. Each word
`s`, `t` or `i` is an arbitrary string of `r` bits. There is one case,
with all reply combinations allowed. All resources start unverified.

- Create three blocks called prefix, left and right. Each contains `r`
  pairs of resources labelled 0 and 1. **Both** members of every pair
  must be verified, each for its own demand.
- Require two separate marker resources, left and right.
- Require any two distinct tokens from `x_i` for every word `i` and a
  spare token. A second confirmation of the same ID contributes nothing.

Total demand is `k = 6r + 4`. The following are the only checks.

| Check | Number | Price | Reply |
| --- | ---: | ---: | --- |
| Read a pair | `3r` | 1 | Verify either member of that pair. Each pair can be read once. |
| Switch `i` | `2^r` | `2r+1` | Verify `x_i` and either marker. Call its side `b`. |
| Finish `(b,s,t)` | `2 · 4^r` | `4r+2` | One deterministic bundle, defined below. |

The finish check verifies the **opposite** marker to `b`, every resource
in the opposite block, and one resource per pair in the prefix and
`b` blocks. Those resources are the bitwise complements of `s` and `t`
respectively. It also verifies `x_t` if `s ≠ t` and the spare if `s = t`.
A predictable bundle still requires paying to verify it.

**Achievability.** Read all prefix pairs, obtaining `s`. Choose switch `s`.
Read the pairs on the side `b` returned by the switch, obtaining `t`.
Choose finish `(b,s,t)`. The marker and pair requirements are met, and
the last token always differs from `x_s`. Every path uses `2r+2` checks
costing `2r + (2r+1) + (4r+2) = 8r+3`.

**Necessity, allowing arbitrary reordering and replanning.** Consider any
policy guaranteed to succeed at that budget.

1. A finish is mandatory because the prefix reads can verify only one
   member of each pair. Two finishes exceed the budget. The other marker
   therefore requires a switch. Two switches plus a finish exceed the
   budget too. There is exactly one of each, leaving at most `2r` reads.
2. The switch reply fixes the active side. The finish must name that side
   to supply the missing marker. The prefix and active side each need all
   `r` reads. There is no room for an inactive read. Reading either side
   before the switch would let the adversary select the other side.
3. The finish must agree with every read bit. Choosing it before the
   switch risks repeating the same marker. Choosing it before any required
   read lets the adversary repeat the member it already supplies. Thus the
   finish is forced after all required reads.
4. Suppose the switch index `i` differs from the prefix `s`. The active
   reads, which are still ahead, can return `t=i`. The forced finish then
   supplies `x_i` again, leaving just one token. If any prefix bit is
   unread when choosing the switch, an adversary can force `s ≠ i`.
   Therefore every prefix must be read first and switch `s` is mandatory.

All prefix words, sides and active words can occur. Consequently **every
one of the `3r + 2^r + 2 · 4^r` checks is essential** to attain that
budget. In particular the `2^r` switches have identical prices, case
supports and ordered eligibility sets on both replies. They differ only
in a token ID. No polynomial in `k` and `h` can bound how many checks of
one such type suffice for fixed `d=2`. This is a lower bound on retaining
original checks. It does not rule out a short program that generates the
right check on demand.

**Implication for substitutions.** Consider filtering a type by keeping
a cheapest candidate that avoids a set of forbidden (reply slot, ID)
pairs, as in a [representative family](https://arxiv.org/abs/1304.4626).
At prefix `s` only switch `s` works. A forbidden set permitting it must
block each of the other `2^r−1` alternatives to force that choice under
arbitrary tie breaking. Only the token slots vary, and each forbidden
token ID blocks at most one alternative. So even this collision count
can grow exponentially. Keeping an arbitrary cheapest representative
per type loses the guarantee.

## How Halm finds the smallest menu for one instance

1. **Expand states.** Use the [allocation network](allocation.md) with
   capacity one on verified resources and zero elsewhere. A full flow
   supplies a leaf witness. Otherwise, an unverified resource increases
   the maximum flow exactly when its vertex is reachable from the source
   in the residual network. An augmenting path proves one direction.
   If a reply adds only unreachable resources, the existing minimum cut
   still has the same capacity. Use this test to skip the checks described
   in the depth argument. Keep actual verified IDs to construct witnesses.
2. **Price the policy.** Work backwards from the leaves. A leaf costs
   zero. For each check take its price plus the maximum successor cost.
   Minimize over checks for which every reachable reply can succeed.
   A state without a successful option is impossible.
3. **Propagate spending limits.** Start with the optimal root cost.
   Subtract each affordable check's price and send that allowance to
   its children if they can all succeed within it. Keep the largest
   allowance at shared states. A branch can use a locally more expensive
   plan without increasing the worst cost of its parent.
4. **Combine menus.** At each state keep pairs of worst cost and set of
   check names, with a policy for each. Combine sibling branches by taking
   the maximum price and the union of names, then add the current check.
   Discard a pair if another uses a subset of its names at no higher cost.
   Both maximum and union preserve this ordering in every continuation.
   Filter by the actual parent allowance when combining. At the root choose
   the smallest set at the optimum price, breaking ties by sorted names.

For example, after a one-unit index lookup, cases A and B can use the
same check priced at three. A alone can use a local check priced at one.
Case C requires a third check priced at three. Using the shared check in
both A and B eliminates the local check while leaving worst cost four.
Optimizing each branch separately by price can miss this saving.

## Reproduce the construction

From the checkout run `PYTHONPATH=src python3 -m examples.retention`.
The [generator](https://github.com/nahuaque/halm/blob/main/examples/retention.py)
uses independent replies, distinct physical IDs and integer prices.

| Bits | Unit demand | Checks per path | Checks needed across paths | Worst price |
| ---: | ---: | ---: | ---: | ---: |
| 1 | 10 | 4 | 13 | 11 |
| 2 | 16 | 6 | 42 | 19 |

For two bits use `plan_allocation(*family(2), max_work=5_000_000)`
after importing `family` from `examples.retention`. The example grows
quickly. The [independent budget test](https://github.com/nahuaque/halm/blob/main/tests/test_retention.py)
tracks unasked checks explicitly and tries affordable orders with and
without individual checks. The [small-model tests](https://github.com/nahuaque/halm/blob/main/tests/test_adaptive.py)
enumerate subcatalogues, reply vectors and matchings, including cases with
overlapping eligibility. These checks complement the argument above.
