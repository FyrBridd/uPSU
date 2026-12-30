# The module's connectors

`connectors.csv` gives every pin of the module's two connectors. The module, the test carrier and later the base board are all drawn from it. `hardware/tools/connectors.py` reads it, and `tests/test_hw_connectors.py` checks it.

| Column | Meaning |
|---|---|
| `connector` | `inlet`: the input side, 2 × 13 pins, at the module's back end. `outlet`: the isolated side, 2 × 8 pins, at its front end |
| `pin` | The pin's number, by the rule below |
| `signal` | The net's name, the same on both boards. `spare`: not connected on the module |
| `direction` | As the module sees it: `power`, `in` (the module receives it), `out` (the module drives it), `both` or `spare` |
| `ground` | The ground of the connector's side: `GNDP` or `COM`. No pin of one connector is in the other's side of the isolation barrier |

Both are 2.54 mm two-row pin headers, with a pin rated at 3 A.

## Numbering

Odd pins are one row and even pins the other: pin 1 faces pin 2, pin 3 faces pin 4, and so on.

Seen from above, pin 1 of the module's header is over pin 1 of the socket. The same holds for every other pin.

Both halves are drawn as seen from above. The module's header is fitted through the board with its pins down, so its footprint is not mirrored: the hole for pin 1 is where pin 1 of the socket is below it. The header's footprint and the socket's footprint therefore have the same pin positions, on the top of their own boards. A header footprint that was moved to the underside of the module and so mirrored would swap the odd and even rows.

## Names that need explaining

- `BUTTON` is the debounced button line. The switch, its series resistor and its capacitor are on the carrier. The pull-up to 3V3P, and the buffer that makes `BUTTON_N`, are on the module.
- `TEST_FITTED_IN` is the controller's side of the module's 1 MΩ. It lets the controller read the test jumper and not select the test mode. `TEST_FITTED` itself, and `3V3P`, do not leave the module.
- `RUN` and `TX_P` leave the module through 470 Ω each. Behind the resistors the nets are `RUN_Q` and `TX_P_OUT`.
- `OUT_SENSE` joins `OUT` at the output socket, on the carrier or the base.

## Pin order

- Each `VIN` pin faces a `GNDP` pin, and each `OUT` pin an `OUT_RTN` pin.
- `VIN` and `10V` have only spares, `GNDP` and their own kind beside them, facing or diagonal, so a solder bridge between two pins cannot put either on a controller's signal, or join them.
- `OUT_SENSE` has only `OUT`, `OUT_RTN`, `COM` and a spare beside it, for the same reason.
- `+5V` has only `COM`, `SWCLK`, `SWDIO` and `NRST` beside it. `3V3`, and `LOAD_STEP`, whose controller pin takes at most 3.6 V (`pins.md`), are further away.

If one pin of a group that carries power does not make contact, the others stay inside their rating.

`COM` has two pins, 9 and 10. It returns what the board takes from `+5V` and `3V3`, a few milliamps; either pin alone could carry all that the module's budget gives the two rails, 0.11 A. With one open the other keeps the board's isolated-side ground, so the board needs no part from `COM` to `OUT_RTN`. With both open nothing holds that ground, and a load step may turn on. The output's current returns by `OUT_RTN`, and the two meet on the module.

## Positions

The layout fixes the positions of the two connectors and of the four M3 holes. This table does not give them.
