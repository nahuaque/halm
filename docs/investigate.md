# Investigate a delayed sensor reading

Which float switch should you check to recover a tank's water level?
The [tank investigation](https://github.com/nahuaque/halm/blob/main/examples/investigation.py) follows one sample
from a missing gauge packet to a verified level. Once the packet arrives,
the 6 cm switch splits four possible levels evenly. A calibration correction
shifts the range down by 1 cm. The 5 cm switch now gives the even split.

The example follows the revised recommendation, checks the remaining
possibilities after each reading and replays the original analysis. See
the [outcome counts](#investigation-results) or run it
from the root of a checkout or unpacked source distribution.

```sh
PYTHONPATH=src python3 -m examples.investigation
```

## Investigation results

The [investigation](https://github.com/nahuaque/halm/blob/main/examples/investigation.py) reconstructs the level
of a tank at one sampling instant. The level is an integer from 0 to 10 cm.
Each possible level `h` predicts a gauge code `(h + offset_cm) // 4`.
A float switch reads wet when the water reaches or exceeds its height.
The query projects onto the level and all three switches. Each level gives
one distinct projected answer.

The gauge packet is required. While its coverage is open, `explain()`
names the missing packet and `rank_questions()` withholds scores.
The switches are optional observations available from archived logs at
equal cost. The next table counts possible levels for each switch outcome
after gauge code 1 arrives.

| Gauge offset | Possible levels in cm | 4 cm dry / wet | 5 cm dry / wet | 6 cm dry / wet | Best switch |
| --- | --- | --- | --- | --- | --- |
| 0 cm | 4, 5, 6, 7 | 0 / 4 | 1 / 3 | 2 / 2 | 6 cm |
| +1 cm | 3, 4, 5, 6 | 1 / 3 | 2 / 2 | 3 / 1 | 5 cm |

The late packet changes the evidence and closes a gap. Recalibration
changes only the gauge restriction map. The packet and its citation stay
fixed. `compare()` flags the first transition for open evidence and the
second for a changed model. The earlier conclusion that the 4 cm switch
must be wet no longer follows. All readings still refer to the same instant.

With the corrected calibration, a wet 5 cm switch leaves 5 and 6 cm.
A dry 6 cm switch settles the level at 5 cm. Each reading creates a new
problem under the same model. The example compares the new answer count
with the predicted count for the observed outcome and verifies the final
section. Replaying the earlier record with its original problem and
ranking the same questions recovers the 6 cm recommendation.
