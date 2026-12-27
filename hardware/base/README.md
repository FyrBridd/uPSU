# Parked for the base board

The channel board became a plug-in module that holds only what one channel needs ([design](../../docs/superpowers/specs/2026-12-24-channel-module-design.md), section 4). The circuits that three modules can share left it. They are kept here, drawn and tested, as the start of the base board's design.

**Nothing here is built or ordered.** There is no base board yet: no top sheet, no parts list and no layout.

| Sheet | Holds | Script | Tests |
|---|---|---|---|
| `input.kicad_sch` | Fuse, suppressor, reverse protection, input current monitor, input filter, 10 V converter | `draw/input.py` | `tests/test_hw_input.py`, `tests/test_hw_input_surge.py` |
| `cooling.kicad_sch` | Fan switch and header, thermostat | `draw/cooling.py` | `tests/test_hw_cooling.py` |

The parts, values and references are the ones they had on the channel board's `input` and `primary` sheets.

## Nets that leave the sheets

`VIN`, `10V` and `GNDP` are global labels, as on the module's sheets. The rest are ports.

| Port | Sheet | What it is |
|---|---|---|
| `VIN_RAW` | input | From the input connector to the fuse. It took the place of the red socket. The return is `GNDP` |
| `3V3B` | both | The base board's own 3.3 V, in place of the module's `3V3P`. **It has no regulator yet.** The tests take it as 3.234–3.366 V, the range `3V3P` had |
| `SDA`, `SCL` | input | From the input monitor to the primary controller. They have no pull-ups here |
| `FAN` | cooling | From the primary controller. It rests high, so the fan runs without the controller |
| `FAN_TEMP` | cooling | From the thermostat to the primary controller |
| `NUC_3V3` | cooling | The primary controller's own 3.3 V, which pulls `FAN_TEMP` up |

## What the base board's design must do

- **Check the converter's loop again.** Each module adds 57 µF to `10V` (47 µF hybrid and 10 µF ceramic), through a connector. The tests here see only the converter's own output capacitors, 47 µF and 10 µF. The soft start and the current limit must charge the modules' capacitors too.
- **Check the converter's size.** It is designed for 0.3 A. The figures recorded below put one module at about 0.14 A, so three modules like it need about 0.43 A before the controller and the fan.
- **Check the whole input path again at the base board's total current and input capacitance**: the 5 A fuse, the monitor's sense resistor (R102), the reverse-protection MOSFET (Q101), the filter inductor (L101), the damping resistor (R101) and the surge simulation. The tests here use one channel's 2.6 A and one channel's input ceramics. Three modules draw more, and each adds its own ceramics to `VIN`.
- **Renumber the parts.** The references 1xx clash with the module's `inlet` sheet. The 2xx ones are kept from the old `primary` sheet.
- **Design `3V3B`**, and add its regulator's checks.
- **Pull `SDA` and `SCL` up** to the controller's own 3.3 V, not to `3V3B`, so that a controller on its USB cannot feed an unpowered `3V3B`. The old sheet used 4.7 kΩ (R201, R202).
- **Rule on a second `COM` pin.** The module's outlet has one. With it open, the isolated-side circuits of the board it plugs into lose their ground, and the test carrier ties its own to `OUT_RTN` with a resistor (R1204, `hardware/carrier/draw/carrier.py`). A second `COM` pin on a spare outlet pin (8 or 9) would make this robust without a resistor. It is the owner's decision, because it changes `hardware/channel/connectors.csv`.
- **Give the controller pins** for `FAN`, `FAN_TEMP`, `SDA` and `SCL`. `hardware/channel/pins.csv` lists the test carrier's controller, which has none of them.

## Checks that were dropped

No whole test was dropped from the moved circuits. The checks below need a socket, a regulator, a controller or a whole board, so they cannot be stated on the parked sheets alone. Those from `tests/test_hw_primary.py` went with the old `primary` sheet; the file is in git, at commit 38fbcff. The base board's design restores them all.

| What it checked | Where it was |
|---|---|
| The red socket goes to the fuse and nothing else, and the black socket is on `GNDP` | `test_socket_fuse_mosfet_filter_in_order`. The port took the red socket's place in the test; the return is not checked |
| The monitor's and the thermostat's supply comes from a regulator inside their range. The range is now assumed | `test_monitor_measures_after_fuse_and_mosfet`, `test_thermostat_is_read_by_the_nucleo` |
| `SDA` and `SCL` are pulled up to the controller's 3.3 V by 4.7 kΩ at most, with at most 5 mA in a pin | `test_i2c_is_pulled_up_to_the_nucleos_own_3v3` in `tests/test_hw_primary.py` |
| A controller on its own USB, with the board unpowered, cannot lift the 3.3 V rail through `FAN`, `FAN_TEMP`, `SDA` or `SCL`, or lift `10V` by more than 10 mV through the converter's feedback divider | `test_3v3p_and_10v_are_not_lifted_by_a_nucleo_on_its_usb` in `tests/test_hw_primary.py` |
| `FAN` has its resistor to the safe level that the controller's pin list gives | `test_safe_levels_hold_without_the_nucleo` in `tests/test_hw_primary.py` |
| `10V`, `GNDP`, the 3.3 V rails, `SDA` and `SCL` have test points | `test_every_command_has_a_test_point` in `tests/test_hw_primary.py`. `FAN` and `FAN_TEMP` keep theirs here |
| No part of these circuits runs above 80% of its voltage rating or 60% of its power rating, in steady state, from the whole board's net levels. The hand figures were C108 5.5 V, C110 29.6 V, C116 13.9 V, Q101 29.4 V; R101 0.72 W, R102 0.069 W, R109 0.1 mW. The parked tests still check the surge, Q101's gate, R101's power and the converter | `test_no_part_stands_more_than_80_percent_of_its_voltage_rating` and `test_no_part_takes_more_than_60_percent_of_its_power_rating` in `tests/test_hw_board.py`, which now cover the module only |
| Every signal between two supplies passes a part that takes it: `SDA` and `SCL` into the monitor, which takes 6 V whatever its supply | `test_every_signal_between_supplies_is_accounted_for` in `tests/test_hw_board.py`, likewise |

## Known-open items that come with these circuits

Both figures are for the single-channel board, as `tests/test_hw_board.py` recorded them.

- **The fan's share of 10 V.** 97.095 mA is left for the fan, against the 100 mA of the 1 W fan that the header is for. That is the converter's 0.3 A less the flyback's gate drive (8.4 mA), housekeeping (110.4 mA and 6.5 mA), everything on `3V3P`, and an assumed 60 mA for the Nucleo.
- **Housekeeping's draw as seen from the input.** At the board's loads, with 5% added, housekeeping takes 116.9 mA from `10V`. That is 1.1339 W at 9.7 V, against the design's 1.0 W. The converter's own loss comes on top, for each module. The draw at the module's 10 V pins stays a known-open item of the module.
