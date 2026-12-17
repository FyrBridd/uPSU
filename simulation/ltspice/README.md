# LTspice reference for the linear stage

These schematics use Analog Devices' own LT3081 and LTC2057HV models. The
ngspice model in `../models/linear.inc` has the same parts and values, and
`tests/test_linear.py` compares the two, to within 10%. Where LTspice itself is
more than 10% from the LT3081's datasheet, the datasheet is used instead. That turned
out to be every case, because LTspice's LT3081 is idealised. These files are kept as
the evidence.

1. Open `linear_ref.asc` in LTspice and run it. It steps through four cases, so
   it may take several minutes.
2. Open the log (Ctrl+L) and save it here as `linear_ref.log`.
3. Do the same with `linear_noise.asc`, and save its log as `linear_noise.log`.
4. Run `lt3081_check.asc` too, and save `lt3081_check.log`. It tests the LT3081 alone,
   at the datasheet's conditions, to show how far its LTspice model can be trusted.
5. Remove the folder paths from each log. They can contain your name.
6. Run `.venv/bin/pytest tests/test_linear.py`.

`linear_noise.asc` is slow to find its operating point. It took 8 minutes here.

| Case | Conditions | Result to read |
|---|---|---|
| 1 | 30 V, 0.75 to 1.5 A in 1 µs | `ls_dev`, `ls_settle` |
| 2 | 5 V, 1.5 A, input falling | `dropout` |
| 3 | 30 V, then a 10 mΩ short | `isc`, 1 ms after the short |
| 4 | 12 V, 1 A limit, then a 6 Ω load | `cc_overshoot` |

The log lists every measurement for every case. Only the pairs above mean
anything, and some of the others report a failure, which is expected.

If a part value changes in `linear.inc`, change it here too. The output capacitor
there is now 22 µF with 40 mΩ, but these schematics still have the earlier 27 µF
part with 30 mΩ. The fail-safe load is not in them.
