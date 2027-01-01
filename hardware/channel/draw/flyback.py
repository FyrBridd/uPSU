# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws flyback.kicad_sch: T1, the primary MOSFET and its driver, the rectifier and its driver, the clamp, the
snubber, the MID capacitors, the bleed with its time limiter and the ripple filter (design section 4.3).

    .venv/bin/python hardware/channel/draw/flyback.py

tests/test_hw_flyback.py checks the values and wiring below; tests/test_hw_flyback_bleed.py simulates the bleed's
limiter from the drawn netlist. Resistors drift by their temperature coefficient over 65 K: 200 ppm/K is assumed
for the 1% thick film, so each is within ±2.3%.

Primary: T1 (6:10, 20 µH, section 5), BSC070N10NS5 (Infineon Rev 2.3) with a UCC27517A (TI SLUSBQ0C) on 10V
    JP401 is the T1 primary link (section 7.1): an open solder jumper from VIN to P1, closed with solder once the
    rest of the board has been tested. T1's dots are at P1 and S1: while the MOSFET is on, S1, the rectifier's
    drain, is MID + 1.667 x VIN above COM, so the rectifier's body diode is reversed and it blocks.
    R401, 10 mOhm 3 W (TA-I RLP25FEGR010, 3 W on 3 cm² of pad and trace copper, p. 2), in the source. Its land
    (TRLP-250S008F p. 3) has a sensing trace from the inner edge of each pad: here a small pad of its own, so the
    sense connections are separate nets on the sheet. Pin 2 is ISENSE (10 mV/A), pin 3 its own return ISENSE_RTN,
    which the trips sheet joins to GNDP where it chooses, not here (Ruling AD). Pads 2 and 3 take no paste.
    Clamp: D401 (ES1D, 200 V) and D402, D403 (SMCJ20A, 22.2-24.5 V each, Littelfuse p. 2) from the drain to VIN.
    One of the two may take 52.5% of the clamp's heat, over 60% of its rating at a leakage of 0.43 µH (known open,
    tests/test_hw_board.py). D405, not fitted, is the position for a third SMCJ20A in series: JP402, a jumper bridged
    in the copper, joins its pads; cut JP402 and fit D405. As drawn JP402 is one net with VIN and no part. The clamp's
    pulse current runs through its bridge: the layout gives it copper as wide as the path's.
    Gate: R402 = 2.2 Ohm from the driver (ROH 5 Ohm typical, ROL 0.5 Ohm, p. 6), R404 = 10k gate to source.
    D404 (ES1D, the clamp's type, Vishay 88586, 1 April 2020) from the gate to 10V. With VIN alone the driver has no
    supply and its datasheet promises nothing; VIN rising at 5.5 V/µs pushes current through the MOSFET's Crss, and D404
    takes it into 10V's capacitors: the gate stays at 0.865 V (VF at most at 0.6 A, 25 °C, p. 2) and 0.05 V for the cold
    (assumed, 2 mV/K), under half the 2.2 V threshold. The current is 4.9 mA by an estimate from the typical curve, 120
    times under the 0.6 A. With 10V up D404 is never forward biased, since U401 runs from the same 10V, and its leakage,
    100 µA at most at 200 V and 100 °C (p. 2), lifts the gate by 1.02 V in R404, 0.08 V under the same limit: do not
    raise R404. Two small diodes fail: the BAT46WJ leaks 600 µA at most at 85 °C, the hottest it is given at, and the
    BAS116's 1.0 V is given at 10 mA only, twice the estimated current. D404 adds 10 pF (typical, at 4 V) to the gate,
    against Qg 38 nC at 10 V, 3.8 nF. With 10V part of the way up, below where U401 starts to work, the gate is held
    only to 10V plus D404's drop. Sums in tests/test_hw_supplies.py.
    R402 and R406 (below) are Vishay CRCW12062R20FKEAHP, pulse proof 1206 (doc 20043): with the driver's resistance
    taken as none each takes all its gate's energy, 38 nC x 10.3 V x 200 kHz = 78 mW and 40.7 nC x 10.2 V x 200 kHz
    = 83 mW, against 0.25 W, and 4.7 A peaks (49 W for about 8 ns) against the continuous-pulse curve's 400 W at
    1 µs (p. 5; tests/test_hw_board.py).
    U401 VDD on 10V (9.7-10.3 V, inside 4.5-18 V, p. 5), C406 = 100 nF and C407 = 1 µF (p. 20). IN+ is GATE_DRV
    with R403 = 100k to GNDP; IN- at GNDP. VIN_H 2.4 V at most, VIN_L 1.0 V at least (p. 6).
    VIN ceramics C401-C405, 5 x 10 µF 50 V X5R 1210 (Samsung CL32A106KBJNNNE): 10 µF x 0.9 (tolerance) x
    0.4281 (DC bias at 29.4 V, Samsung's typical curve) x 0.85 (X5R, -55 to 85 °C, specification p. 2)
    = 3.27 µF each, 16.4 µF in all, at least the 15 µF of section 4.1. The 1206 CL31A106KBHNNNE keeps only 10.1%
    at 29.4 V and is not used here.

Rectifier: BSC093N15NS5 (Infineon Rev 2.2) in the secondary's return, with a UCC27517A on +9V3
    +9V3 is 7.5-10.2 V (housekeeping): inside the driver's 4.5-18 V. The gate gets at least 7.5 - 0.13 V (VOH at
    10 mA, p. 6) = 7.37 V, 0.63 V short of the 8 V at which the datasheet gives its lowest maximum RDS(on),
    10.5 mOhm (p. 3; tests/test_hw_flyback.py records the shortfall). Scaled by the typical curve (p. 6) it would be
    about 11.7 mOhm at 7.37 V, against 10 mOhm in the simulation's model. R406 = 2.2 Ohm, R408 = 100k gate to
    source (COM), R407 = 100k on RECT_DRV.
    IN- is on V3_BAD (trips_output), high while 3V3 is bad: the gate is then low whatever RECT_DRV does. R436 = 1k
    beside R437 = 3.01k (751 Ohm) hold it low, here because the driver pulls the pin up itself: 200 kOhm to VDD (p. 12),
    typical. No limit is given; at the strongest its supply current allows (p. 6: 145 µA with both inputs low, less 20
    µA with IN+ low and IN- at VDD, at 3.4 V) it is 27.2 kOhm: 0.27 V from 10.2 V, under the 1.0 V the pin reads as low
    at least. The pull-up is taken as a plain resistor. High, the comparator gives 4 mA at least: 2.99 V, over the 2.4 V
    the pin needs. C409 = 100 nF and C410 = 1 µF at VDD. Snubber C408 = 680 pF (NP0, 630 V) from VSW and R405 = 68 Ohm
    (TE CRGP2512F68R, 2 W at 70 °C, p. 1) to COM: 0.94 W at most at 29.4 V in (tests/test_power_stage.py).

MID: C411-C413, three EEHZA1H101P (300 µF, 28 mOhm each). Ceramics C414-C418, 5 x 10 µF 1210: 10 x 0.9 x 0.3878
    (32 V) x 0.85 = 2.97 µF each, 14.8 µF, at least 12 µF.

Bleed: R409 and R425, 2 x 27 Ohm in series, 54 Ohm (TE CRGP2512F27R, pulse withstanding; 2 W at 70 °C, p. 3;
    ±200 ppm/K, p. 6), switched by Q403 (NTMFS5C628NL, onsemi NTMFS5C628NL/D Rev. 3, January 2026: 60 V, p. 1;
    VGS(th) 1.2-2.0 V at 135 µA and -5 mV/K, so 0.98 V at least at 70 °C, RDS(on) 3.3 mOhm at most at VGS 4.5 V,
    p. 2). At 35.5 V (the highest MID the trips allow), each part 1% and 65 K x 200 ppm/K low:
    35.5^2 / (54 x 0.977) = 23.9 W, 11.9 W in each part; at 32 V nominal 19.0 W. The pulse curves (p. 5, read into
    parts.csv): one pulse, 30 W at 0.25 s; one pulse every 10 s, 12.7 W for 0.50 s and 17.6 W for 0.23 s.
    The gate is driven only fully on or fully off, by its own driver, U407 (UCC27517A on +5V, TI SLUSBQ0C), through
    R410 = 100 Ohm: on, it sits at +5V, 4.83 V or more, so the MOSFET is at most 3.3 mOhm (1.4 mW at 0.66 A). Each edge
    draws at most 5.17 V / 97.7 Ohm = 53 mA, which C439 = 100 nF beside U407 gives. R411 = 100k gate to source.
    U407's IN+ is U404's output, BLEED_DRV, and IN- is at COM. +5V, 4.83 V at least, is over its highest turn-on,
    4.65 V (p. 6). R438 = 100k holds IN+ low if nothing drives it, at 73 mV at most: the driver's own pull-down has
    only a typical value (230 kOhm, p. 12).
    With +5V lost and at rest (0.111 V, back-powering below) the gate is at 0.12 V at most, against 0.875 V. After a
    housekeeping stop +5V may rest near 1.4 V (known open, tests/test_hw_board.py): then only the datasheet's word
    holds the gate, that the output is low below the lockout (p. 12), with no least supply given, and R411.
    Turn-off, by hand: U407 follows its input within 26 ns (p. 7) and sinks through 1.2 Ohm at most (p. 6, given at
    10 mA); the MOSFET at 90 °C, the board's hottest, its threshold then 0.875 V at least; its charges the datasheet's
    typical ones (pp. 2 and 4; no maximum is given): 5.07 nF while on (figure 8), QGD 4.5 nC at 48 V, Ciss 3.6 nF. The
    plateau at 0.66 A is 0.24 V above VGS(th) (the simulation's model). The MOSFET is half on, from the plateau's start
    until it stops conducting, for 0.49 µs, and 0.73 µs with 50% more charge than typical, an allowance. The tests
    allow 1 µs per transition (T_LIN). At turn-on the gate has (4.83 - 2.24) V to drive it, over twice as much.
    Energy in the MOSFET per transition at most 35.5 V x 0.67 A / 2 x 0.73 µs = 8.8 µJ. The SOA (p. 4, figure 11,
    single pulse, 25 °C) allows about 1.2 A at 35.5 V for 10 ms, 0.68 A taken down to 90 °C of TJ's 175 °C: 0.67 A for
    0.73 µs is inside it, for a time thousands of times shorter.

Bleed limiter: one pulse of 160-231 ms per request, then a rest of 13 s or more; on average the bleed on 2.7% of
the time at most, whatever the request does (design section 4.3; Rulings AE and AG)
    BLEED_CMD: from the controller (PB6, pins.md), held low by R414 = 10k (100k at most).
    The request first passes a low-pass and a decision with hysteresis (U404, below), whose output BLEED_DRV drives
    both the bleed's gate, through U407, and, through U406, the timer's switch: so the switch counts every moment the
    gate is driven, and the gate only ever goes fully on or fully off, whatever the request: any frequency, any duty,
    a steady level or a ramp.
    Timer BLEED_T: C428-C432 = 5 x 100 nF C0G (5%) to COM. It is charged through R426 = 432k from 3V3 by U405
    (TMUX1102, on while SEL = BLEED_DRV_N is low; U406 makes BLEED_DRV_N as not BLEED_DRV), that is only while the
    bleed is driven, and to or from the request through R415, R429 and R430 = 3 x 10M = 30M (Yageo RC0603FR-0710ML; RC_L V.12, August 2022, p. 5 covers 1% to
    10 MOhm, ±100 ppm/K; no 1% part's datasheet found covers 30 MOhm). So it counts the bleed's drive, and
    forgets it slowly.
    U403 (TLV3201 on 3V3) compares BLEED_T, through R416 = 10k, with BLEED_HYS: R417 + R432 = 2 x 100k from 3V3,
    R418 = 100k to COM and R419 = 100k from its output BLEED_OK. With BLEED_OK high the trip level is
        h = (1/200k + 1/100k) / (1/200k + 1/100k + 1/100k) = 0.6 of 3V3,
    and once it has fallen, the release level is l = (1/200k) / (same) = 0.2 of 3V3. Everything charges from 3V3
    or from the request, which is at 3V3 too, so the times do not depend on 3V3:
        pulse = C x (R415 || R426) x ln(1 / (1 - h)) = 0.5 µF x 426k x 0.916 = 195 ms;
        rest (the request falling as the pulse ends) = C x R415 x ln(h / l) = 15 s x 1.10 = 16.5 s;
        a request held on and off at duty D is never stopped while the timer settles below h, that is while
        D < (h / R415) / ((1 - h) / R426 + 1 / R415) = 2.09%.
    Worst cases (R415, R429, R430, R426, R417-R419, R432 ±2.3% each way, C ±5.2% (5% and C0G's ±30 ppm/K), U403's offset
    ±4 mV (p. 5) and hysteresis 1.2 mV, the comparators' input bias ±5 nA (p. 5) through R415, U405's leakage ±0.9 nA to
    125 °C (TI SCDS410D p. 6), 3V3 3.248-3.377 V, the request 20 mV below 3V3, and the timer starting from the
    driven-low request or from the open pin's 39 mV (below), each plus the bias through R415, up to 0.18 V):
        pulse 160-229 ms (simulated 161-231 ms); a 126 ms request ends 0.25 V or more below the trip level: it
        is served whole; rest 13.0 s or more; the timer settles at 0.18 V at most with the request low, 0.45 V
        or more below the release level, so the bleed is always given back; BLEED_T stays above -0.18 V, inside
        U403's input range (-0.2 V, p. 5); the switch is on 2.46% of the time at most on average if the
        request's duty matches the drive's, and 2.56% if the request were to add nothing to the timer (the drive
        held on much longer than the request: thresholds() in the test, at any stretch);
        released and asked again the moment the limiter allows, 132-165 ms every 13.1 s or more.
    U406, the inverter, is a TLV3201 on +5V with BLEED_DRV on IN- and BLEED_REF (2.26-2.43 V, below) on IN+: a type
    the board already has. BLEED_DRV meets only inputs and resistors, under 0.1 mA, so each edge is one step from near
    one rail to near the other and passes BLEED_REF by 1.9 V or more (test_the_timer_switch_follows_the_drive). U406's
    output is 0.23 V at most low and 4.66 V at least high, against SEL's 0.8 V and 1.35 V (SCDS410D p. 7); its bias, 5 nA
    through BLEED_REF's 62 kOhm, moves BLEED_REF by 0.3 mV.
    With +5V absent U406 leaves SEL low and the switch on: the timer fills, and the bleed, whose gate then has no
    driver, is refused until it has emptied, up to 15 s x ln(5) = 24 s after +5V returns. The refusal needs +5V
    missing for about 0.2 s. At a start with 3V3 first the timer fills only while +5V is below U406's 2.7 V (SBOS561C
    p. 4), about 8 ms typical, and the first pulse is shorter by as much. The test holds how long that may last before
    the first pulse falls below 150 ms.
    The bleed conducts a little longer than the switch counts. After BLEED_DRV falls the switch opens within 77 ns
    (U406's 55 ns, SBOS561C p. 5, and tTRAN, 22 ns, SCDS410D p. 7), with no stated minimum, so none is credited. The
    bleed stops after 1.32 µs: 26 ns in U407, the gate's fall from 5.17 V to the plateau, and the 0.49 µs above. With
    50% more gate charge than typical it is 1.97 µs. The tests allow 2 µs (MISMATCH). At turn-on the switch closes within
    the same 77 ns, about as long as the gate takes to reach the threshold: 69 ns at typical charge, more with more, so
    nothing is added to the 1.97 µs. Each on-interval of the drive lasts 61 µs or more
    (below), so the bleed conducts at most 2 / 61 = 3.3% longer than the switch counts: 2.56% x 1.033 = 2.64% of
    the time on average. (The one shorter interval, 17 µs, comes when the request and BLEED_OK fall together,
    once per limiter cycle, and adds one more 2 µs.)
    So in any 10 s the bleed is on at most 0.229 s + 2.64% x 9.77 s = 0.49 s: 11.9 W in each part against the
    repeated-pulse curve's 12.7 W for 0.50 s (any 10 s taken as one pulse every 10 s, the curve's own period);
    0.58 W on average over those 10 s and 0.32 W over a long time, against 2 W; the longest pulse, 229 ms,
    against 31 W in the one-pulse curve. The MOSFET takes 8.8 µJ per transition: at the fastest the drive allows,
    a transition every 43 µs at least, that is 0.20 W, only for a pulse's length; over any 10 s at most
    2 x 2.64% / 61 µs x 8.8 µJ = 8 mW plus the first pulse's 0.05 J, 0.02 W in all.
    tests/test_hw_flyback_bleed.py simulates the held, short, toggled, modulated (10 Hz to 10 MHz), steady-level,
    ramped and re-asked requests at the corners, with the bias and the leakage.
    U404 (TLV3201 on +5V) is the AND, with a low-pass and hysteresis. BLEED_SUM = (BLEED_CMD + BLEED_OK) / 2 through
    R420 and R421 = 432k each, with C436 = 1 nF NP0 to COM: tau 0.19-0.22 ms. It reaches IN+ (BLEED_IN) through
    R427 + R433 = 2 x 100k, and R428 = 4.7M feeds the output BLEED_DRV back to IN+: as the output switches, IN+ jumps by
    5 V x 200k / 4.9M = 0.19-0.22 V at once, and by about twice that once C436 has followed. IN- is BLEED_REF,
    mostly from 3V3 and a little from +5V: R422 = 100k from 3V3, R424 = 1M from +5V and R423 + (R434 || R435) =
    100k + (100k || 1M) = 190.9k to COM, with C437 = 3.9 nF NP0 to COM (tau 0.22-0.26 ms). In conductances per kOhm,
    1/100 + 1/1000 + 1/190.9 = 0.01624: nominal (3.3 x 0.01 + 5 x 0.001) / 0.01624 = 2.34 V; 2.26-2.43 V with every
    tolerance, 3V3 3.248-3.377 V and +5V 4.83-5.17 V; 1.97 V at least with +5V absent or rising from 0 (U404 then has no
    supply). Worst cases (calc in the report: every corner of R ±2.3%, C ±5.2%, 3V3 and +5V; BLEED_OK 5 mV and the
    request 20 mV below 3V3):
        the request's level (a steady level, or the average of a modulation faster than tau) that turns the drive
        on is 1.64-1.97 V, and the level that turns it off again is 0.74-1.09 V (BLEED_OK high);
        both inputs high put IN+ 0.61 V or more above BLEED_REF; the request low or open with BLEED_OK high leave
        it 0.72 V or more below; the request high with BLEED_OK low (a pulse ending) 0.33 V or more below, with
        the drive on, so the drive goes off;
        the drive goes on 0.20 ms at most after the request rises and off 0.32 ms at most after it falls, or after
        BLEED_OK falls: the request reaches the bleed 0.5 ms or less late;
        each on-interval of the drive lasts 61 µs or more and each off-interval 43 µs or more: IN+ must move back
        by the 0.19 V jump at the fastest C436 allows; so the drive makes at most one transition every 43 µs;
        from about 11 kHz up the ripple on BLEED_SUM, at most 0.40 V / (f x tau), is below the jump, so the drive
        is held on or off as by a steady level.
    When 3V3 falls, BLEED_REF falls behind it by tau_REF and BLEED_SUM by tau_SUM. BLEED_REF stays above BLEED_SUM
    while 0.62 x tau_REF >= 0.5 x tau_SUM (their shares of 3V3, the request open or low): tau_REF / tau_SUM is
    1.0-1.35, at least the 0.81 needed. When 3V3 rises, the order is not guaranteed. If +5V is up, it holds BLEED_REF
    0.3 V up. 3V3 is probably first: it soft-starts in 1.8 ms typical (TPS560430X, SLVSE22B p. 6), and +5V, slowed by
    C613, takes about 15 ms typical (inferred from a sister part, the LT1761, 1761sff p. 15; the LT3032's own
    datasheet gives no figure). U404 then has no supply while BLEED_REF and BLEED_SUM settle.
    One input high is highest with the controller's pin open (in reset) and BLEED_OK high: BLEED_OK then feeds
    R414 through R421 and R420, which lifts the open BLEED_CMD to 3.377 V x 10.2k / 874k = 39 mV at most, counted
    above as the open pin's start. With 100k pull-down and summing resistors the open pin sat at 1.1 V and the
    limiter oscillated.
    So BLEED_REF does not fall with +5V: it stays above one input whatever +5V does while 3V3 is up. With 3V3
    absent, BLEED_SUM is 0 V (both its inputs come from 3V3) and BLEED_REF is +5V x 1/1000 / (1/1000 + 1/190.9) =
    0.16 x +5V, above it. With +5V absent U404 and U407 are off, and R438 and R411 hold U407's input and the gate. U403 comes up with BLEED_T
    near 0 V, so BLEED_OK rises as soon as it runs: no pulse at power-up. tests/test_hw_flyback_bleed.py runs each
    case, supplies rising and falling in either order.
    Board leakage at BLEED_T (the sheet's layout note): the timer sits near 0 V between pulses and at most 2 V,
    and only the 30M string ties it down at rest. Leakage to COM moves it little: 100 MOhm to COM lengthens the
    pulse by 1 ms. A current into it shortens the pulse: 7 nA brings the short pulse to 150 ms (0.47 GOhm from
    3V3, 5 GOhm from MID), and 16 nA would hold it above the release level. A current out of it (a negative rail)
    pushes it below 0 V: 0.6 nA takes it to U403's -0.2 V input limit (15 GOhm from -9V3), 10 nA lengthens the
    long pulse to about 249 ms. A guard ring at COM around BLEED_T and the R415, R429, R430 string takes any
    leakage from other nets to COM, the harmless direction; no clamp is needed.
    C433 and C434 = 100 nF at U403's and U404's VCC (0.1 µF, SBOS561C p. 18), C438 = 100 nF at U406's,
    C435 = 100 nF at U405's VDD (0.1-10 µF, SCDS410D p. 3), C439 = 100 nF at U407's. R431 = 2.2k from +5V to COM: see back-powering.
    Timer memory with 3V3 absent: the timer empties through R426 into U405's ESD diode to its VDD in about 0.2 s,
    and through R416 into U403's input clamp. Keeping it 10 s would need both paths blocked, so the limiter starts
    afresh after 3V3 returns (two faulty firmwares would be needed to exploit it).

Back-powering, by hand (models.inc has no input clamps):
    BLEED_CMD (controller, 3V3) into U404 (+5V) through R420, R427 and R433, 632k: with +5V absent at most
    3.377 V / 632k = 5.3 µA into its input clamp, inside 10 mA (SBOS561C p. 4). BLEED_OK (U403, 3V3) through R421, R427
    and R433: the same. 3V3 into U404's IN- through R422, 100k: 34 µA at most, the same.
    BLEED_DRV (U404, +5V) back into BLEED_SUM and the 3V3 side through R428, R433 and R427: 5.17 V / 4.9M = 1.1 µA.
    BLEED_T into U403 (3V3) through R416, 10k: if 3V3 falls while C428-C432 hold 3.3 V, at most 0.34 mA.
    BLEED_T into U405's D (3V3) through R426, 432k: at most 7.8 µA into its clamp, inside 30 mA (SCDS410D p. 4).
    U405's SEL from U406 (+5V), at most 5.17 V: inside 5.5 V whatever VDD is (pp. 4 and 17; its logic is
    fail-safe). With 3V3 absent the timer empties through those clamps: the limiter starts afresh.
    A lost +5V held up: with 3V3 up, the input clamps of U404 and U406 pass about 38 µA into +5V (from R422 by
    BLEED_REF, and from R420/R421, R427 and R433), and the bench's U1001 and R424 a little more. KILL
    (trips_output) rises only if Q703, on +5V, is off: below 0.146 V at its gate (tests/test_hw_board.py,
    test_kill_rises_with_a_rail_lost). Without a load the clamps held +5V at 0.67 V. R431 = 2.2k holds it at
    0.111 V, Q703's gate at 0.101 V (near-nominal: every resistor 1% low together; 0.104 V with each at its worst), with
    what U402's pull-up and U729 (trips_output) add through V3_BAD and U729's inputs, which is why R436 and R437 are as
    low as they are; it takes 2.37 mA and 12 mW from +5V in use. The bleed's comparator is unchanged: R431 only loads
    the rail. GATE_DRV and RECT_DRV may arrive before 10V or +9V3: the UCC27517A's inputs take -6 to 20 V whatever VDD
    is (SLUSBQ0C p. 4), and its output is held low below its turn-on (p. 12); R404 and R408 hold the gates too. The
    controller's PB6 sees the request's own load only: R414, R415 and R420, 0.34 mA at most.

Ripple filter: L401 = 1 µH (FNR5020S1R0MT) with R412 = 100 Ohm across, from MID to MID_F. Ceramics C419-C426,
    8 x 10 µF 1210: 8 x 2.97 = 23.8 µF, at least 22 µF at 32 V. C427 = 47 µF (EEHZC1H470P) in series with
    R413 = 0.2 Ohm, a real part, to COM (simulation/models/linear.inc). MID_F is not named in the channel plan:
    the linear sheet takes it as the LT3081's input (linear.inc's fin).

Loads, worst case, at the 200 kHz the flyback is simulated at (simulation/cosim/fixed_duty_shim.c):
    10V: Qg 38 nC at most (BSC070N10NS5 p. 4) x 200 kHz = 7.6 mA, the driver's own 0.2 mA (assumed; p. 6 gives
    only its start-up current, 160 µA at most), R404 10.3 V / 10k at 60% on: 0.62 mA. 8.4 mA.
    +9V3: 40.7 nC (BSC093N15NS5 p. 4) x 200 kHz = 8.14 mA, 0.2 mA, R408 0.06 mA: 8.4 mA.
    +5V: U404 and U406 65 µA each (p. 5), R424 5 µA, the gate's R411 51 µA, R438 53 µA, R428 1 µA, R431 2.37 mA, U407's
        own 0.5 mA (SLUSBQ0C figure 7, typical, at 12 V) and its gate, 41 nC every 86 µs at most, 0.48 mA: 3.6 mA.
    V3_BAD, from the trips' comparator on +5V: 6.9 mA at most into R436 and R437, only while 3V3 is bad.
    3V3: U403 65 µA, R417, R432 and R418 11 µA, R419 21 µA, U405 1 µA, R426 8 µA while the bleed is on, R421 8 µA,
    R422 33 µA, BLEED_CMD high into R414 and R420 0.34 mA: 0.49 mA. -9V3, -5V and 3V3P: none.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Flyback: T1, MOSFETs, MID, bleed, ripple filter", paper="A2")


def gnd(at, rot=270):
    s.power("GNDP", at, rot=rot)


def com(at, rot=270):
    s.local("COM", at, rot=rot)


def path(*points, dots=()):
    """A wire through the points, with a junction at each of dots."""
    s.wire(*points)
    for at in dots:
        s.junction(at)


def line(y, xs):
    """A horizontal wire through x positions, a junction at each inner one."""
    xs = sorted(xs)
    for a, b in zip(xs, xs[1:]):
        s.wire((a, y), (b, y))
    for x in xs[1:-1]:
        s.junction((x, y))


def column(x, ys):
    """A vertical wire through y positions, a junction at each inner one."""
    ys = sorted(ys)
    for a, b in zip(ys, ys[1:]):
        s.wire((x, a), (x, b))
    for y in ys[1:-1]:
        s.junction((x, y))


def bank(refs, value, key, xs, top, bottom, y, lib="Device:C"):
    """Vertical capacitors centred on y, one at each x, each wired up to the rail at top and down to bottom."""
    placed = [s.part(lib, ref, value, (x, y), part=key) for ref, x in zip(refs, xs)]
    for c in placed:
        path(c["1"], (c["1"][0], top))
        path(c["2"], (c["2"][0], bottom))
    return placed


# ---------------------------------------------------------------------------------------- primary
s.note("Primary", (15.24, 22.86), size=2)
VIN_Y, CER_GND = 38.1, 60.96
cin_x = [25.4 + 12.7 * i for i in range(5)]
bank([f"C40{i}" for i in range(1, 6)], "10u", "c10u_1210", cin_x, VIN_Y, CER_GND, 50.8)
s.power("VIN", (17.78, VIN_Y), rot=180)
link = s.part("Jumper:SolderJumper_2_Open", "JP401", "T1 link", (99.06, VIN_Y), part="sj_open")
CLAMP_X = 86.36
line(VIN_Y, [17.78, *cin_x, CLAMP_X, link["A"][0]])
line(CER_GND, [20.32, *cin_x])
gnd((20.32, CER_GND), rot=180)

t1 = s.part("upsu:T1", "T401", "T1", (124.46, 43.18), part="t1")
path(link["B"], (111.76, VIN_Y), (111.76, t1["P1"][1]), t1["P1"])
DRAIN_X, CLAMP_Y = 114.3, 63.5
prim = s.part("upsu:BSC070N10NS5", "Q401", "BSC070N10NS5", (111.76, 83.82), part="bsc070n10ns5")
path(t1["P2"], (DRAIN_X, t1["P2"][1]))
column(DRAIN_X, [t1["P2"][1], CLAMP_Y, prim["D"][1]])
es1d = s.part("Device:D", "D401", "ES1D", (110.49, CLAMP_Y), part="es1d")
tvs1 = s.part("Device:D_Zener", "D402", "SMCJ20A", (100.33, CLAMP_Y), rot=180, part="smcj20a")
tvs2 = s.part("Device:D_Zener", "D403", "SMCJ20A", (90.17, CLAMP_Y), rot=180, part="smcj20a")
path(es1d["K"], tvs1["K"])
path(tvs1["A"], tvs2["K"])
# the position for a third TVS: cut JP402 and fit D405 across it
clamp_link = s.part("Jumper:SolderJumper_2_Bridged", "JP402", "bridged", (CLAMP_X, 50.8), rot=90, part="sj_bridged")
tvs3 = s.part("Device:D_Zener", "D405", "SMCJ20A", (99.06, 50.8), rot=90, part="smcj20a", dnp=True)
path(tvs2["A"], (CLAMP_X, CLAMP_Y), clamp_link["A"])
path(clamp_link["B"], (CLAMP_X, VIN_Y))
path(clamp_link["A"], (tvs3["K"][0], clamp_link["A"][1]), tvs3["K"])
path(clamp_link["B"], (tvs3["A"][0], clamp_link["B"][1]), tvs3["A"])
s.junction(clamp_link["A"])
s.junction(clamp_link["B"])
s.note("Clamp: about 48 V\nabove VIN", (88.9, 68.58))

# gate and current resistor
GATE_Y = prim["G"][1]
r_gate = s.part("Device:R", "R402", "2.2", (96.52, GATE_Y), rot=90, part="r2r2_1206_hp")
r_gs = s.part("Device:R", "R404", "10k", (101.6, 92.71), part="r10k_0603")
path(r_gate["2"], prim["G"], dots=[(101.6, GATE_Y)])
path((101.6, GATE_Y), r_gs["1"])
s.local("PRI_GATE", (101.6, 87.63), rot=180)
d_gate = s.part("Device:D", "D404", "ES1D", (101.6, GATE_Y - 6.35), rot=270, part="es1d")
path((101.6, GATE_Y), d_gate["A"])
path(d_gate["K"], (99.06, d_gate["K"][1]))
s.power("10V", (99.06, d_gate["K"][1]), rot=180)
shunt = s.part("Device:R_Shunt", "R401", "10m", (DRAIN_X, 106.68), part="r10m_kelvin_2512")
column(DRAIN_X, [prim["S"][1], r_gs["2"][1], shunt["1"][1]])
path(r_gs["2"], (DRAIN_X, r_gs["2"][1]))
path(shunt["2"], (127.0, shunt["2"][1]))
s.port("ISENSE", (127.0, shunt["2"][1]), shape="output")
path(shunt["3"], (121.92, shunt["3"][1]))
s.port("ISENSE_RTN", (121.92, shunt["3"][1]), shape="passive")
gnd(shunt["4"])
s.note("R401: pads 1 and 4 carry the current;\n2 and 3 are its own sense pads. Pad 3\n"
       "returns to the trips sheet as ISENSE_RTN.", (121.92, 119.38))

# driver
drv = s.part("upsu:UCC27517A", "U401", "UCC27517A", (68.58, 86.36), part="ucc27517a")
path(drv["OUT"], r_gate["1"])
V10_Y, DEC_GND = 71.12, 78.74
s.part("Device:C", "C406", "100n", (35.56, 74.93), part="c100n_0603")
s.part("Device:C", "C407", "1u", (48.26, 74.93), part="c1u_0603")
s.power("10V", (22.86, V10_Y), rot=180)
line(V10_Y, [22.86, 35.56, 48.26, drv["VDD"][0]])
path(drv["VDD"], (drv["VDD"][0], V10_Y))
line(DEC_GND, [30.48, 35.56, 48.26])
gnd((30.48, DEC_GND), rot=180)
r_in = s.part("Device:R", "R403", "100k", (38.1, 90.17), part="r100k_0603")
s.port("GATE_DRV", (25.4, drv["IN+"][1]), rot=180, shape="input")
line(drv["IN+"][1], [25.4, 38.1, drv["IN+"][0]])
path((38.1, drv["IN+"][1]), r_in["1"])
gnd(r_in["2"])
GND_Y = 99.06
path(drv["IN-"], (53.34, drv["IN-"][1]), (53.34, GND_Y))
path(drv["GND"], (drv["GND"][0], GND_Y))
line(GND_Y, [53.34, drv["GND"][0], 76.2])
gnd((76.2, GND_Y), rot=0)
s.note("JP401, the T1 primary link, is open: close it\nwith solder once the rest of the board is tested.",
       (17.78, 119.38))

# ---------------------------------------------------------------------------------------- rectifier
s.note("Rectifier and snubber", (137.16, 22.86), size=2)
VSW_X, SNUB_X, COM_Y = 170.18, 142.24, 60.96
rect = s.part("upsu:BSC093N15NS5", "Q402", "BSC093N15NS5", (172.72, 50.8), mirror="y", part="bsc093n15ns5")
path(t1["S1"], (VSW_X, t1["S1"][1]), rect["D"], dots=[(SNUB_X, t1["S1"][1]), (VSW_X, t1["S1"][1])])
path((VSW_X, t1["S1"][1]), (VSW_X, 30.48))
s.port("VSW", (VSW_X, 30.48), rot=90, shape="output")
c_snub = s.part("Device:C", "C408", "680p", (SNUB_X, 44.45), part="c680p_630v_1206")
r_snub = s.part("Device:R", "R405", "68", (SNUB_X, 52.07), part="r68_2512_pulse")
path((SNUB_X, t1["S1"][1]), c_snub["1"])
path(c_snub["2"], r_snub["1"])
path(t1["S2"], (134.62, t1["S2"][1]), (134.62, 53.34))
s.local("MID", (134.62, 53.34), rot=270)
RG_X = 180.34
r_rg = s.part("Device:R", "R406", "2.2", (198.12, 50.8), rot=90, part="r2r2_1206_hp")
r_rgs = s.part("Device:R", "R408", "100k", (RG_X, 57.15), part="r100k_0603")
path(rect["G"], r_rg["1"], dots=[(RG_X, 50.8)])
path((RG_X, 50.8), r_rgs["1"])
s.local("RECT_GATE", (RG_X, 50.8))
rdrv = s.part("upsu:UCC27517A", "U402", "UCC27517A", (215.9, 53.34), mirror="y", part="ucc27517a")
path(rdrv["OUT"], r_rg["2"])
path(rect["S"], (VSW_X, COM_Y))
path(rdrv["GND"], (rdrv["GND"][0], COM_Y))
path(r_snub["2"], (SNUB_X, COM_Y))
line(COM_Y, [137.16, SNUB_X, VSW_X, RG_X, rdrv["GND"][0]])
s.port("COM", (137.16, COM_Y), rot=180)
P9_Y, P9_PORT = 38.1, 254.0
s.part("Device:C", "C409", "100n", (238.76, 41.91), part="c100n_0603")
s.part("Device:C", "C410", "1u", (251.46, 41.91), part="c1u_0603")
path(rdrv["VDD"], (rdrv["VDD"][0], P9_Y))
line(P9_Y, [rdrv["VDD"][0], 238.76, 251.46, P9_PORT])
s.port("+9V3", (P9_PORT, P9_Y), shape="input")
line(45.72, [238.76, 251.46, 259.08])
com((259.08, 45.72), rot=0)
r_rin = s.part("Device:R", "R407", "100k", (236.22, 57.15), part="r100k_0603")
line(rdrv["IN+"][1], [rdrv["IN+"][0], 236.22, P9_PORT + 5.08])
path((236.22, rdrv["IN+"][1]), r_rin["1"])
com(r_rin["2"])
s.port("RECT_DRV", (P9_PORT + 5.08, rdrv["IN+"][1]), shape="input")
# V3_BAD, high while 3V3 is bad, at IN-; its two pull-down resistors are here, beside the pin that pulls it up
BAD_X, BAD_Y = 228.6, 71.12
path(rdrv["IN-"], (BAD_X, rdrv["IN-"][1]), (BAD_X, BAD_Y))
line(BAD_Y, [208.28, 218.44, BAD_X, 243.84])
for ref, value, key, x in (("R436", "1k", "r1k_01_0603", 208.28), ("R437", "3.01k", "r3k01_01_0603", 218.44)):
    r_bad = s.part("Device:R", ref, value, (x, BAD_Y + 3.81), part=key)
    com(r_bad["2"])
s.port("V3_BAD", (243.84, BAD_Y), shape="input")

# ---------------------------------------------------------------------------------------- MID and bleed
s.note("MID capacitors and bleed", (276.86, 22.86), size=2)
MID_Y, RAIL_Y = 38.1, 66.04
s.port("MID", (274.32, MID_Y), rot=180)
hyb_x = [281.94 + 12.7 * i for i in range(3)]
cer_x = [320.04 + 12.7 * i for i in range(5)]
bank([f"C41{i}" for i in (1, 2, 3)], "100u", "eehza1h101p", hyb_x, MID_Y, RAIL_Y, 50.8, lib="Device:C_Polarized")
bank([f"C41{i}" for i in (4, 5, 6, 7, 8)], "10u", "c10u_1210", cer_x, MID_Y, RAIL_Y, 50.8)
BG_X = 396.24
r_bleed = s.part("Device:R", "R409", "27", (BG_X + 10.16, 41.91), part="r27_2512_pulse")
r_bleed2 = s.part("Device:R", "R425", "27", (BG_X + 10.16, 49.53), part="r27_2512_pulse")
bleed = s.part("Transistor_FET:NTMFS016N06CT1G", "Q403", "NTMFS5C628NL", (BG_X + 7.62, 58.42), part="ntmfs5c628nl")
path(r_bleed["2"], r_bleed2["1"])
path(r_bleed2["2"], bleed["D"])
path(bleed["S"], (bleed["S"][0], RAIL_Y))
r_bgs = s.part("Device:R", "R411", "100k", (BG_X, 62.23), part="r100k_0603")
path(bleed["G"], r_bgs["1"], dots=[r_bgs["1"]])
path(r_bgs["1"], (BG_X - 5.08, r_bgs["1"][1]))
s.local("BLEED_GATE", (BG_X - 5.08, r_bgs["1"][1]), rot=180)
path(r_bgs["2"], (r_bgs["2"][0], RAIL_Y))

# ---------------------------------------------------------------------------------------- ripple filter
s.note("Ripple filter", (424.18, 22.86), size=2)
coil = s.part("Device:L", "L401", "1u", (429.26, MID_Y), rot=90, part="fnr5020s1r0")
r_across = s.part("Device:R", "R412", "100", (429.26, 30.48), rot=90, part="r100r_0603")
column(coil["1"][0], [r_across["1"][1], MID_Y])
column(coil["2"][0], [r_across["2"][1], MID_Y])
line(MID_Y, [274.32, *hyb_x, *cer_x, r_bleed["1"][0], coil["1"][0]])
path(r_bleed["1"], (r_bleed["1"][0], MID_Y))
filt_x = [444.5 + 12.7 * i for i in range(8)]
bank([f"C4{19 + i}" for i in range(8)], "10u", "c10u_1210", filt_x, MID_Y, RAIL_Y, 50.8)
DAMP_X = 546.1
damp_c = s.part("Device:C_Polarized", "C427", "47u", (DAMP_X, 44.45), part="eehzc1h470p")
damp_r = s.part("Device:R", "R413", "0.2", (DAMP_X, 54.61), part="r0r2_1206")
path(damp_c["1"], (DAMP_X, MID_Y))
path(damp_c["2"], damp_r["1"])
path(damp_r["2"], (DAMP_X, RAIL_Y))
line(MID_Y, [coil["2"][0], *filt_x, DAMP_X, 558.8])
s.port("MID_F", (558.8, MID_Y), shape="output")
line(RAIL_Y, [276.86, *hyb_x, *cer_x, r_bgs["2"][0], bleed["S"][0], *filt_x, DAMP_X])
com((276.86, RAIL_Y), rot=180)
s.note("MID_F feeds the LT3081 on the linear sheet.", (490.22, 73.66))

# ---------------------------------------------------------------------------------------- bleed limiter
s.note("Bleed limiter: one pulse of 160-231 ms per request, a rest of 13 s or more,\n"
       "and on average the bleed on 2.7% of the time at most, whatever the request", (233.68, 76.2), size=2)
REQ_Y = 119.38
s.port("BLEED_CMD", (233.68, REQ_Y), rot=180, shape="input")
r_pd = s.part("Device:R", "R414", "10k", (238.76, REQ_Y + 6.35), part="r10k_0603")
# R415, R429 and R430: 30M in three 10M parts (a 1% part's datasheet covers 10M at most)
r_t = [s.part("Device:R", ref, "10M", (246.38 + 8.89 * i, REQ_Y), rot=90, part="r10m_0603")
       for i, ref in enumerate(("R415", "R429", "R430"))]
line(REQ_Y, [233.68, 238.76, r_t[0]["1"][0]])
path((238.76, REQ_Y), r_pd["1"])
com(r_pd["2"])
for a, b in zip(r_t, r_t[1:]):
    path(a["2"], b["1"])
r_ti = s.part("Device:R", "R416", "10k", (304.8, REQ_Y), rot=90, part="r10k_0603")
CT_X = 269.24
line(REQ_Y, [r_t[-1]["2"][0], CT_X, r_ti["1"][0]])
s.local("BLEED_T", (273.05, REQ_Y))
# the timer's capacitors and its charging path: 3V3 through U405 and R426 while BLEED_DRV is high (BLEED_DRV_N low)
CT_Y = REQ_Y + 30.48
CT_GND = CT_Y + 15.24
t_x = [CT_X + 12.7 * i for i in range(5)]
ct = [s.part("Device:C", f"C4{28 + i}", "100n", (x, CT_Y + 6.35), part="c100n_c0g_1206") for i, x in enumerate(t_x)]
for c in ct:
    path(c["1"], (c["1"][0], CT_Y))
    path(c["2"], (c["2"][0], CT_GND))
path((CT_X, REQ_Y), (CT_X, CT_Y))
s.junction((CT_X, CT_Y))
line(CT_GND, [*t_x, 322.58])
com((322.58, CT_GND), rot=0)
r_c = s.part("Device:R", "R426", "432k", (330.2, CT_Y), rot=90, part="r432k_0603")
line(CT_Y, [*t_x, r_c["1"][0]])
u_sw = s.part("Analog_Switch:TMUX1102DBV", "U405", "TMUX1102", (345.44, CT_Y), mirror="y", part="tmux1102")
path(r_c["2"], u_sw["1"])
path(u_sw["2"], (358.14, u_sw["2"][1]))
s.local("3V3", (358.14, u_sw["2"][1]))
path(u_sw["4"], (355.6, u_sw["4"][1]), (355.6, u_sw["4"][1] + 5.08), (360.68, u_sw["4"][1] + 5.08))
s.local("BLEED_DRV_N", (360.68, u_sw["4"][1] + 5.08))
s.local("3V3", u_sw["5"], rot=90)
com(u_sw["3"])
u_t = s.part("upsu:TLV3201", "U403", "TLV3201", (337.82, REQ_Y), part="tlv3201")
path(r_ti["2"], u_t["IN-"])
HYS_X, HYS_Y = 312.42, REQ_Y - 17.78
r_up2 = s.part("Device:R", "R432", "100k", (HYS_X, HYS_Y - 7.62), part="r100k_0603")
r_up = s.part("Device:R", "R417", "100k", (HYS_X, HYS_Y - 15.24), part="r100k_0603")
path(r_up["2"], r_up2["1"])
r_dn = s.part("Device:R", "R418", "100k", (HYS_X - 7.62, HYS_Y), rot=90, part="r100k_0603")
r_fb = s.part("Device:R", "R419", "100k", (HYS_X + 11.43, HYS_Y), rot=90, part="r100k_0603")
path(u_t["IN+"], (HYS_X, u_t["IN+"][1]))
column(HYS_X, [r_up2["2"][1], HYS_Y, u_t["IN+"][1]])
path(r_dn["2"], (HYS_X, HYS_Y), r_fb["1"])
s.local("3V3", r_up["1"], rot=90)
com(r_dn["1"], rot=180)
s.local("BLEED_HYS", (HYS_X, u_t["IN+"][1]))
OK_Y, FB_X = u_t["OUT"][1], 360.68
path(r_fb["2"], (FB_X, HYS_Y), (FB_X, OK_Y))
s.local("3V3", u_t["VCC"], rot=90)
com(u_t["GND"])

u_and = s.part("upsu:TLV3201", "U404", "TLV3201", (436.88, REQ_Y), part="tlv3201")
SUM_X = 388.62
r_ok = s.part("Device:R", "R421", "432k", (378.46, OK_Y), rot=90, part="r432k_0603")
r_req = s.part("Device:R", "R420", "432k", (SUM_X, OK_Y - 11.43), part="r432k_0603")
line(OK_Y, [u_t["OUT"][0], FB_X, r_ok["1"][0]])
# the low-pass on BLEED_SUM (C436) and the AND's hysteresis: R427 + R433 into IN+, R428 back from its output
c_sum = s.part("Device:C", "C436", "1n", (396.24, OK_Y + 6.35), part="c1n_np0_0603")
r_in = s.part("Device:R", "R427", "100k", (403.86, OK_Y), rot=90, part="r100k_0603")
r_in2 = s.part("Device:R", "R433", "100k", (412.75, OK_Y), rot=90, part="r100k_0603")
path(r_in["2"], r_in2["1"])
IN_X, HYST_Y, DRV_X = 421.64, OK_Y - 17.78, 449.58
line(OK_Y, [r_ok["2"][0], SUM_X, c_sum["1"][0], r_in["1"][0]])
path(c_sum["1"], (c_sum["1"][0], OK_Y))
com(c_sum["2"])
line(OK_Y, [r_in2["2"][0], IN_X, u_and["IN+"][0]])
r_hys = s.part("Device:R", "R428", "4.7M", (434.34, HYST_Y), rot=90, part="r4m7_0603")
path((IN_X, OK_Y), (IN_X, HYST_Y), r_hys["1"])
path(r_hys["2"], (DRV_X, HYST_Y), (DRV_X, OK_Y))
path(r_req["2"], (SUM_X, OK_Y))
s.local("BLEED_CMD", r_req["1"], rot=90)
s.local("BLEED_OK", (FB_X, OK_Y))
s.local("BLEED_SUM", (SUM_X, OK_Y))
s.local("BLEED_IN", (417.83, OK_Y), rot=90)
REF_X, REF_Y, REF5_Y = 424.18, REQ_Y + 15.24, REQ_Y + 22.86
r_ref_up = s.part("Device:R", "R422", "100k", (383.54, REF_Y), rot=90, part="r100k_0603")
r_ref_5 = s.part("Device:R", "R424", "1M", (383.54, REF5_Y), rot=90, part="r1m_0603")
# to COM: R423 + (R434 || R435), 100k + (100k || 1M) = 190.9k
r_ref_dn = s.part("Device:R", "R423", "100k", (REF_X, REF5_Y + 7.62), part="r100k_0603")
r_ref_dn2 = s.part("Device:R", "R434", "100k", (REF_X, REF5_Y + 15.24), part="r100k_0603")
r_ref_dn3 = s.part("Device:R", "R435", "1M", (REF_X + 10.16, REF5_Y + 15.24), part="r1m_0603")
path(r_ref_dn["2"], r_ref_dn2["1"])
path(r_ref_dn2["1"], r_ref_dn3["1"])
path(r_ref_dn2["2"], r_ref_dn3["2"])
s.junction(r_ref_dn2["1"])
s.junction(r_ref_dn2["2"])
path(u_and["IN-"], (REF_X, u_and["IN-"][1]))
column(REF_X, [u_and["IN-"][1], REF_Y, REF5_Y, r_ref_dn["1"][1]])
path(r_ref_up["2"], (REF_X, REF_Y))
c_ref = s.part("Device:C", "C437", "3.9n", (REF_X - 12.7, REF5_Y + 7.62), part="c3n9_np0_0603")
line(REF5_Y, [r_ref_5["2"][0], c_ref["1"][0], REF_X])
path(c_ref["1"], (c_ref["1"][0], REF5_Y))
com(c_ref["2"])
s.local("3V3", r_ref_up["1"], rot=180)
s.local("+5V", r_ref_5["1"], rot=180)
com(r_ref_dn2["2"])
s.local("BLEED_REF", (SUM_X, REF_Y))
s.local("+5V", u_and["VCC"], rot=90)
com(u_and["GND"])
# the gate's own driver, U407; R438 holds its input low if nothing drives it, and its spare input is at COM
u_drv = s.part("upsu:UCC27517A", "U407", "UCC27517A", (474.98, OK_Y + 2.54), part="ucc27517a")
r_dpd = s.part("Device:R", "R438", "100k", (454.66, OK_Y + 3.81), part="r100k_0603")
line(OK_Y, [u_and["OUT"][0], DRV_X, r_dpd["1"][0], u_drv["IN+"][0]])
com(r_dpd["2"])
path(u_drv["IN-"], (462.28, u_drv["IN-"][1]), (462.28, u_drv["GND"][1]), u_drv["GND"])
s.junction(u_drv["GND"])
com(u_drv["GND"])
s.local("+5V", u_drv["VDD"], rot=90)
r_drv = s.part("Device:R", "R410", "100", (499.11, OK_Y), rot=90, part="r100r_0603")
path(u_drv["OUT"], r_drv["1"])
s.local("BLEED_DRV", (452.12, OK_Y))
s.local("BLEED_GATE", r_drv["2"])
# BLEED_DRV_N, not BLEED_DRV, for the timer's switch
u_inv = s.part("upsu:TLV3201", "U406", "TLV3201", (520.7, 175.26), part="tlv3201")
for pin, net in (("IN+", "BLEED_REF"), ("IN-", "BLEED_DRV")):
    x, y = u_inv[pin]
    s.wire((x, y), (x - 7.62, y))
    s.local(net, (x - 7.62, y), rot=180)
x, y = u_inv["OUT"]
s.wire((x, y), (x + 7.62, y))
s.local("BLEED_DRV_N", (x + 7.62, y))
s.local("+5V", u_inv["VCC"], rot=90)
com(u_inv["GND"])
s.note("U406 inverts BLEED_DRV for U405, on while its\nSEL is low.", (497.84, 195.58))

# the comparators' and the switch's supplies: ports and decoupling
SUP_X = 513.08
C100N = ("Device:C", "100n", "c100n_0603")
for i, (net, refs) in enumerate((("3V3", (("C433", *C100N), ("C435", *C100N))),
                                 ("+5V", (("C434", *C100N), ("R431", "Device:R", "2.2k", "r2k2_0603"),
                                          ("C438", *C100N), ("C439", *C100N))))):
    y = 109.22 + 20.32 * i
    xs = [SUP_X + 15.24 + 12.7 * k for k in range(len(refs))]
    for (ref, lib, value, key), x in zip(refs, xs):
        c = s.part(lib, ref, value, (x, y + 3.81), part=key)
        com(c["2"])
    line(y, [SUP_X, *xs])
    s.port(net, (SUP_X, y), rot=180, shape="input")
s.note("C433 at U403's VCC, C434 at U404's,\nC435 at U405's VDD, C438 at U406's,\nC439 at U407's VDD. R431 holds a lost\n+5V down (KILL watches it).",
       (SUP_X, 147.32))

s.note("Layout: BLEED_T, C428-C432's top pads, R416's and R430's pads and the R415-R429-R430 string sit near\n"
       "0 V behind 30 MOhm. Ring them with a guard trace at COM on both sides, solder mask cleared over the ring,\n"
       "no other net inside it, and clean off all flux. Leakage tolerated (flyback.py): into BLEED_T 7 nA at most\n"
       "(0.47 GOhm from 3V3), out of it 0.6 nA (15 GOhm to -9V3); to COM it does no harm.",
       (233.68, CT_GND + 10.16))

s.save(ROOT / "hardware" / "channel" / "flyback.kicad_sch")
