# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/trips_input.kicad_sch: the input side's trips and the RUN latch (design section 4.4). Run
with the project's Python; it needs KiCad 10 or Docker. Everything here is on 3V3P and GNDP; tests in
tests/test_hw_trips_input.py.

What it does. GATE_SRC = GATE_P, or TEST_PULSE while the test jumper is fitted (U308, Y = A.B + C). GATE_DRV =
GATE_SRC and RUN and PULSE_OK (U310). PULSE_OK is the stop latch U309's Q-bar: its PRE-bar is PEAK_OK, low at 9 A;
its clock is TIMEOUT, which rises at the on-time limit; its CLR-bar is BLANK_DONE, low until the blanking ends. So
the latch is held clear (Q-bar high) from the end of one pulse until 150 ns into the next, and with PRE-bar and
CLR-bar both low Q-bar stays high (SCES794G p. 10, Table 8-1): the 9 A comparator is ignored for that time. After
it, 9 A presets the latch and the on-time limit clocks it, and either ends the pulse until GATE_SRC falls.

Parts and pages:
    REF3425, TI SBAS804G: pins p. 4; 2.5 V +-0.05% at 25 C, 6 ppm/K most, 35 ppm long-term drift and 30 ppm
        thermal hysteresis (p. 6); stable with 0.1-10 µF (p. 6); 0.1 µF at the input (p. 19); 95 µA most (p. 7);
        dropout 100 mV most at no load, on with EN above 1.6 V (p. 7). EN to IN. C301 in, to GNDP; C302 out, to
        ISENSE_RTN. GND_F (its current) to GNDP, GND_S (its ground sense) to ISENSE_RTN: see the 9 A trip. C321
        (not fitted, Ruling AQ) is a place for C302 from VREF_P to GNDP instead, if the bench finds ringing.
    TLV3201, TI SBOS561C: offset 4 mV most over -40 to 125 C at VCM = VCC/2 (pp. 5, 6); CMRR 56 dB least at 2.7 V,
        60 dB at 5 V (pp. 5, 6); hysteresis 1.2 mV typical only; delay 55 ns most over temperature, at 20 mV and
        100 mV overdrive (pp. 5, 6), with no least given; 65 µA most (p. 5); 2.7-5.5 V. Input bias 5 nA most
        (p. 5): 26 µV in 5.3 kOhm, left out.
    TMUX1102, TI SCDS410D: on while SEL is low; 9.8 Ohm most at 3.3 V to 125 C (p. 6); off leakage 0.2 nA to
        85 C (p. 6); tTRAN 22 ns most (p. 7); SEL takes -0.5 to 6 V whatever VDD is (p. 4), 0.05 µA (p. 6).
    SN74LVC1G74, TI SCES794G: at 3.3 V to 125 C, CLK to Q 2.2-7.9 ns, to Q-bar 2.6-8.2 ns, PRE or CLR to either
        1.7-7.9 ns (p. 7). SN74LVC1G11 (SCES487J p. 6): 1.3-6.2 ns. SN74LVC1G0832 (SCES606E p. 6): 1.8-5.9 ns.
        SN74LVC1G04 (SCES214AF p. 7): 1-4.2 ns. Every LVC input takes 6.5 V with VCC at 0 and
        passes at most 10 µA then (Ioff, in each datasheet's electrical table); 10 µA most supply current each.
    TPS3809K33, TI SLVS228D: falling threshold 2.87-2.99 V, 40 mV hysteresis (p. 5); RESET low from VDD 1.1 V;
        td 120-280 ms (p. 6); tPHL 10 µs most for a fall to VIT - 0.2 V (p. 6); 25 µA most (p. 6); power-up
        reset given for rises no faster than 15 µs/V (p. 6, note 1).
    UCC27517A (flyback sheet), TI SLUSBQ0C: IN+ high above 2.4 V most, low below 1.0 V least (p. 6); tD1 4-26 ns
        (p. 7, 4.5 V; 23 ns at 12 V); input pins are not limited by VDD (p. 5), and a floating input holds the
        output low (p. 1). The LVC output gives at least VCC - 0.1 V = 3.13 V high and 0.1 V low at 100 µA (p. 5),
        so 3.3 V logic drives it with margin, and with 3V3P off the driver stays off.

Tolerances, 25 to 90 C (65 K): RT0603BRD (0.1%, 25 ppm/K) 0.26%; 0603WAF (1%, 100 ppm/K) 1.65%; 1% C0G
(30 ppm/K) 1.2%; R401 (1%, 50 ppm/K) 1.325%; REF3425 0.05% + 0.039% + 0.0035% + 0.003% = 0.096%.

The 9 A trip (Rulings AM and AR: 7.5-10.3 A at worst at 1.61 A/µs; at 5 A/µs 10.3 A at most, the low end reported)
    ISENSE is 10 mV/A across R401, between ISENSE and ISENSE_RTN, which run as a pair of tracks from R401's sense
    pads, 50 mOhm each at most (a line for the layout task). The threshold divider, the filter, U301's ground sense
    GND_S and its output capacitor C302 all return to ISENSE_RTN, so V_PEAK and ISENSE_F are both measured from
    R401's own pad 3, and GND_S there makes VREF_P 2.5 V above it (SBAS804G p. 19: the sense pins carry very little
    current; the datasheet gives no limit for GND_S against GND_F, so the bench checks it). Without GND_S there,
    the divider would pass k = 0.0341 of any difference between GNDP here and at R401: 50 mV would be 1.7 mV, 0.17 A.
    R301 (10 Ohm, 1%, 400 ppm/K: 3.6%) is ISENSE_RTN's only path to GNDP on this sheet. R401's metal joins pad 3 to
    its GNDP pad 4 (about 1 mOhm, TRLP-250S008F p. 3), so a difference Vg between GNDP there and here drives
    Vg / (R301 + 51 mOhm) round that loop, and the ISENSE_RTN track's share of it moves the trip: 50 mV x 51 mOhm /
    9.64 Ohm = 0.26 mV, 0.026 A. Simulated, with 50 mV of either sign, steady or as a step while the current rises:
    at most 0.026 A, and the comparator's inputs stay at -0.05 V or above (its range starts at -0.2 V, SBOS561C p. 6).
    The divider's 22.6 µA in the track is 1.1 µV, left out of the sums.
    With the ISENSE_RTN track open, the comparator reads ISENSE against GNDP at R301, 22.6 µA x 10.36 Ohm = 0.23 mV
    higher: the trip is 0.023 A later (simulated), plus whatever the plane between R401 and R301 drops. With every
    tolerance high at 5 A/µs it ends at 10.10 A, inside the window. Only a supply below GNDP or a detector could make
    it trip early instead; a link at R401's pads (the review's other way) would be worse, as ISENSE_RTN would then
    float up through R303 and the trip would never act.
    A step in that ground difference also moves VREF_P against GNDP, which the ramp and its dividers use: 50 mV
    0.5 µs before the on-time limit moves the limit by 0.11 µs (simulated, 4.48-4.70 µs at nominal). A steady
    difference does not move it, as the ramp and its levels are both shares of VREF_P. At the low corners, with
    -50 mV steady or as a step at the worst time (scanned): on-time 4.304 µs at least (step 2.5 ns before the
    corner's own end; limit 4.3), with the jumper 9.328 µs (9.2), blanking 154.0 ns (150).
    Threshold, VREF_P over R303 (107k) and R304 (5.76k) || R305 + R318 (10k + 1k), the switch U306 on while no
    jumper is fitted:
        5.76k || 11k = 3.780k; 2.5 V x 3.780 / (107 + 3.780) = 85.31 mV, 8.531 A. With the jumper U306 is off:
        2.5 x 5.76 / 112.76 = 127.70 mV, 12.77 A.
    Filter: R302 1k (0.1%) and 33.3 pF to ISENSE_RTN, C303 + C323 + C324, three 100 pF (1% C0G) in series, tau =
        33.3 ns. A ramp lags its RC filter by tau.
        R302 also limits the current into the comparator's input clamps when ISENSE swings to -6.4 V at turn-off:
        6.4 mA, below the 10 mA the clamps take (SBOS561C p. 4).
    Comparator error, IN- passing IN+: offset 4 mV plus the common-mode term |1.65 - 0.085| V x 10^(-56/20) =
        2.48 mV, so +-6.48 mV. Half the hysteresis makes the output fall later: 1.2 mV is typical only, so the
        low corner takes none and the high corner +0.6 mV.
    R401's own inductance, 1 nH (RLP25FEGR010 model), adds L x di/dt to ISENSE while the current rises: 1.61 mV
        at 1.61 A/µs, 5 mV at 5 A/µs. Ruling AR takes it as 1 nH at the low corner and none at the high corner.
    High corner: VREF 2.50239 V, R303 -0.26%, R304 +0.26%, R305 +0.17%, R318 +0.26%, Ron 9.8 Ohm: V_PEAK
        85.83 mV; + 6.48 + 0.6
        = 92.91 mV; R401 9.8675 mOhm: 9.416 A static. Delays: filter 33.8 ns (1.0026k x 33.7 pF), TLV3201 55,
        SN74LVC1G74 8.2, SN74LVC1G11 6.2, UCC27517A 26: 129.2 ns.
        At 1.61 A/µs: 9.416 + 1.61 x 0.1292 = 9.624 A. At 5 A/µs: 9.416 + 0.646 = 10.062 A (limit 10.3).
    Low corner: VREF 2.49761 V: V_PEAK 84.83 mV; - 6.48 + 0 = 78.35 mV; R401 10.1325 mOhm: 7.732 A. Delays:
        32.8 + 3 + 1.7 + 1.3 + 4 = 42.8 ns. At 1.61 A/µs: 7.801 A, less 1.61 mV / 10.1325 mOhm = 0.159 A for the
        inductance: 7.642 A (limit 7.5). At 5 A/µs: 7.946 - 0.493 = 7.453 A (reported, not limited).
    Simulated (the drawn sheet, same corners, 1 nH at the low corner): 7.648-9.629 A at 1.61 A/µs, 7.469-10.081 A
        at 5 A/µs.
    Why 85 mV and not the 90 mV of the first design (Ruling AN): with these delays 90 mV would end at 10.54 A at
        5 A/µs, 0.24 A over the window's upper end; 85.3 mV leaves at least 0.30 A at the low end, 0.23 A at the top.
    With the test jumper (13 A nominal; Ruling AR: 11.5-14.04 A at 1.61 A/µs, 11.5-14.5 A at 5 A/µs):
        high 128.47 + 6.41 + 0.6 = 135.48 mV, 13.730 A: 13.938 A at 1.61, 14.376 A at 5 A/µs;
        low 126.95 - 6.41 + 0 = 120.54 mV, 11.896 A: 11.965 A at 1.61, 12.110 A at 5 A/µs; less the inductance,
        11.806 A and 11.617 A.
        Simulated: 11.805-13.950 A and 11.629-14.398 A.
        For the bench: on a worst-case board the 13 A backstop can end a pulse at about 11.8 A, so "pulses to 12 A"
        in the saturation test (design section 9) may read 11.8 A; that still passes the 0.32 T point.
    Budget in the form of the first pass's budget.py, as a share of the threshold at 5 A/µs: comparator -6.48
        to +7.08 mV, -7.6% to +8.3% of 85.3 mV; R401 1.325%; reference and divider 0.096% + 0.26% x 2 = 0.62%;
        static -9.5% to +10.2%; the delay spread (129.2 - 42.8) ns x 5 A/µs = 0.43 A, 5.1% of 8.53 A.

Ramp, on-time limit and blanking
    R306 3.01k (0.1%) from VREF_P charges C304 2.2 nF (1% C0G) while GATE_SRC is high; U305 holds it at zero
    (Ron 9.8 Ohm most: 8 mV) while GATE_SRC is low. With U305's D, 10 pF (SCDS410D p. 6), tau = 6.652 µs.
    The ramp reaches a share k of VREF_P after tau x ln(1 / (1 - k)).
    U305 stays a TMUX1102 (cost-down 6.4 offered an SN74LVC1G3157 here). It empties C304 from 1.25 V at the end of the
    longest on-time, 1.97 V with the test jumper, and 2.502 V, all of VREF_P, if GATE_P or TEST_PULSE stays high.
    Through the SN74LVC1G3157, from 1.25 V, that is 178 mA at the start at its 7 Ohm typical (3 V) and 138 mA at its
    9 Ohm maximum, every cycle, against an absolute maximum of 128 mA with no allowance for a pulse (SCES424O pp. 5, 7).
    KNOWN OPEN: U305 is over its own rating too. The TMUX1102 is rated for 300 mA peaks to 85 °C and 180 mA at 125 °C
    (1 ms, 10% duty, SCDS410D p. 4), 285 mA at the board's hottest, 90 °C. At its typical 3.7 Ohm (p. 6; no minimum is
    given) the peak is 676 mA from 2.502 V, 532 mA from 1.97 V and 337 mA from 1.25 V, for about 10 ns
    (test_a_switch_on_a_capacitor_stays_inside_its_peak_current; channel design section 12). About 10 Ohm in series
    with C304 would cure it, but it starts the ramp 8 mV up and ends the blanking 22 ns early, under its 150 ns, so the
    blanking's divider must change with it.
    On-time: R307 15k over R308 + R319 + R320 (51.1k + 280 + 280 = 51.66k) || R309 || R321 (2 x 41.2k = 20.6k;
        U307 on while no jumper): 14.73k / 29.73k = 0.4954, V_TIMER 1.2385 V, 4.550 µs. Jumper: 51.66 / 66.66 =
        0.7750, 1.9374 V, 9.922 µs. The kit's values are chosen so that the longest on-time does not rise: the
        falling-3V3 window (tests/test_hw_board.py, known open) counts pulses of that length.
        Error: offset 4 mV + |1.65 - 1.24| x 10^(-56/20) = 4.65 mV, and half the hysteresis, none at the short
        end and 0.6 mV at the long end; delays U305 1-22 ns, TLV3201 3-55 ns, SN74LVC1G74 CLK to Q-bar
        2.2-8.2 ns. GATE_DRV's own gate delay is on both edges.
        Worst: 4.427-4.748 µs (limit 4.3-4.9; the firmware's longest pulse is 4.25 µs); jumper 9.684-10.240 µs
        (9.2-10.8). Simulated: 4.430-4.749 µs and 9.686-10.243 µs.
    Blanking: R310 107k over R311 3.16k: 0.02868, V_BLANK 71.7 mV, 193.6 ns, plus delays. Offset 4 + 2.50 mV is
        +-9% of 71.7 mV; hysteresis none at the short end, 0.6 mV at the long end. Worst: 156.7-302.4 ns (at
        least 150 ns). Simulated, with 20 A flowing at turn-on: 158.0-304.6 ns. Task 13's trips.inc takes 150 ns
        plus a 30 ns gate delay; its upper end is not limited.
    In 150 ns T1's current rises by at most 0.75 A at 5 A/µs (section 4.4: about 0.2 A at 1.61 A/µs).

RUN latch
    U311 (SN74LVC1G74): D and PRE-bar high, CLK = RUN_SET, so only a rising edge sets it and a controller stuck
    high cannot hold it set. CLR-bar = U313 (SN74LVC1G11) of BUTTON_N, RESET of U314 (TPS3809K33 on 3V3P) and
    RUN_OFF through U312 (SN74LVC1G04). Q is RUN; Q-bar with TEST_FITTED gives OUTPUT_ENABLE_P = RUN and no jumper:
    U315 (SN74LVC1G0832, its B at 3V3P, so A or C) is high for Q-bar or TEST_FITTED, and U316 (SN74LVC1G04) inverts
    it. It starts from Q-bar, which stays on this sheet, and not from RUN, which goes to a controller's pin: a pin
    wrongly driven high on RUN does not enable the output. Both inputs are steady levels; no timing rests on it.
    Nothing says what state a flip-flop starts in, so the tests start it set.
    3V3P has no power-good and can dip. U314 holds RESET low from VDD 1.1 V until 120 ms or more after VDD passes
    2.93 V, and pulls it low within 10 µs of a sag below 2.87 V. Any edge RUN_SET makes while 3V3P rises comes
    inside the 120 ms.
    The TLV3201 is off below 2.7 V (SBOS561C p. 11) and RESET can take up to 10 µs to follow a fast fall of 3V3P
    below 2.87 V; for that time the trips do not work while RUN may still be set. It needs 3V3P to collapse while
    10V stays up.
    How fast 3V3P can rise (Ruling AP). The TPS3809 gives RESET low from VDD 1.1 V only for rises of 15 µs/V or
    slower (SLVS228D pp. 5-6, note 1). U103 (TPS70933, input sheet) limits its current to 500 mA at most (SBVS186H
    p. 5); its start-up time, 200 µs typical and 600 µs at most (p. 5), has no least, so with 10V up (a restart
    after its thermal shutdown or a short on 3V3P) the rise is set by 500 mA into 3V3P's capacitance. C319 and
    C320 (10 µF 50 V X5R 1210, beside U314) are there for that. The least capacitance, each part less 10%, its DC
    bias at 3.4 V and 15% for temperature (hw_common.ceramic; the bias is a typical curve less 5 points, or less 10
    where the curve is an equivalent part's): C319, C320 2 x 7.23 µF; C114 (4.7 µF) 3.23 µF; 20 x 100 nF X7R (inlet
    sheet 1, this sheet 16, link 3) 1.38 µF; 19.07 µF in all: 38.1 µs/V, a 126 µs rise at the fastest
    (test_3v3p_rises_no_faster_than_the_supervisor_is_given_for).
    The TPS70933 is stable with 1.5-47 µF effective and 0-0.2 Ohm ESR (SBVS186H p. 14, section 8.1.1); the most
    on 3V3P, every part 10% high, 15% more for temperature and nothing lost to bias, is 33.8 µF. Start-up with 10V
    up: charging 33.8 µF to 3.3 V takes 0.22 ms at 500 mA and 0.56 ms at the least current limit, 200 mA, so the
    current limit may set the start-up rather than tSTR (600 µs most, given with a 47 Ohm load: p. 5, note 2). The
    charge, 111 µC, comes from 10V's output capacitors (47 µF + 10 µF): a dip of about 2.0 V before its converter answers. From 10V's
    own start 3V3P follows 10V's soft start, 33.8 µF x 2.1 V/ms, about 71 mA.
    td (120-280 ms) is given for VDD at VIT- + 0.2 V or above (p. 6), and 3V3P (3.234 V at least) is above 3.19
    V, so RESET clears the latch for 120 ms from the end of the rise. The SN74LVC1G74 gives no limit on its
    supply's rise (SCES794G p. 6 limits only input edges).
    The tests rise in 49.5 µs (15 µs/V), 10 ms and 1 s, inside the datasheets; and in 17 µs (the least
    capacitance before C319 and C320) and 1 µs, margin cases beyond the TPS3809's datasheet.
    Inputs from the controller rest at their safe level when it is absent or in reset (pins.md: at most 100 kOhm):
    RUN_SET, TEST_PULSE, TEST_FITTED to GNDP (R312-R314); RUN_OFF and BUTTON_N to 3V3P (R315, R316), so the latch
    is cleared. 100 kOhm against the STM32's 150 nA leakage is 15 mV, and with one LVC input's 5 µA (II, SCES794G p. 7
    and the like) 0.52 V, under VIL, 0.8 V. TEST_FITTED has four readers: U308 and U315 (5 µA each) and the SEL of
    U306 and U307 (0.05 µA each, SCDS410D p. 7), 10.1 µA. Into 100 kOhm that is 1.03 V, so R314 = 22k: 0.23 V, and
    0.30 V with the controller's pin high (inlet sheet).

Back-powering (3V3P at 0 V, the Nucleo on its own USB)
    The models have no input clamps, so this is a count, made by test_controller_pins_cannot_power_3v3p from the
    netlists of this sheet and the link sheet. Every primary controller pin on them (pins.csv) is taken as high at
    3.3 V, or pulled up: the loader holds a pull-up on TX_P, 25 kOhm at least (DS12288 p. 128). Each meets only a
    resistor, an LVC pin (6.5 V with VCC at 0, Ioff 10 µA at most) or a TMUX1102 SEL (0.05 µA); the ISO7762F's
    pins, which would go above VCC1 + 0.5 V (SLLSER1H p. 6), are reached only through LVC parts on the link sheet,
    TX_P through U503 there. Into 3V3P, taking every Ioff as reaching it and the pull-ups 1.65% low:
        R315, R316 to 3V3P and the link sheet's R505: 3 x 33.6 µA = 100.7 µA; LVC pins on RUN_SET (U311), RUN_OFF
        (U312), TEST_PULSE (U308), TEST_FITTED (U308, U315), BUTTON_N (U313) and RUN (U310, U311): 8 x 10 µA;
        on the link sheet U502's three inputs and U503's output: 4 x 10 µA; SEL of U306 and U307: 0.1 µA. Total
        220.8 µA. R317 (2.2k, 1.65% high) holds 3V3P at 0.49 V at most, under the test's 0.55 V, the 1.1 V where
        U314 starts and the 1.65 V the logic needs.
    The other way: RUN goes to the Nucleo's CN4-15 from 3V3P logic; an STM32G431 pin takes 4 V with VDD at 0
    (DS12589 Table 14, p. 69), and the controller's pins see at most 3V3P, the TPS70933's 3.3 V, below 3.6 V.
    GATE_DRV into the UCC27517A: see above.

Loads
    3V3P: REF3425 95 µA and its load (dividers 22.6 + 84 + 22.7 µA, ramp 0.83 mA while the gate is off) 1.06 mA;
    TLV3201 3 x 65 µA; TMUX1102 3 x 1 µA; TPS3809 25 µA; eight LVC parts 8 x 10 µA; R315 or R316 33 µA each while
    their pin is low; R317 1.5 mA. About 3.0 mA. With the link sheet's 9.5 mA, 12.5 mA of the TPS70933's 47 mA.
    C319 and C320 add only their leakage.
    10V: nothing on this sheet.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Trips, input side: 9 A, on-time, blanking and the RUN latch")
tps = iter(range(301, 330))


def g(at, rot=270):
    s.power("GNDP", at, rot=rot)


def p3(at, rot=90):
    s.power("3V3P", at, rot=rot)


def path(*points, dots=()):
    """A wire through the points, broken and given a junction at each of dots, which must lie on it."""
    points = list(points)
    for at in dots:
        for i, (a, b) in enumerate(zip(points, points[1:])):
            if at not in (a, b) and min(a[0], b[0]) <= at[0] <= max(a[0], b[0]) \
                    and min(a[1], b[1]) <= at[1] <= max(a[1], b[1]):
                points.insert(i + 1, at)
                break
        else:
            assert at in points, f"{at} is not on the wire"
    s.wire(*points)
    for at in dots:
        s.junction(at)


def tp(at, rise=5.08):
    """A test point on a short wire up (or, with rise negative, down) from `at`, a junction or a wire's end."""
    end = (at[0], round(at[1] - rise, 2))
    s.wire(at, end)
    s.part("Connector:TestPoint", f"TP{next(tps)}", "", end, rot=0 if rise > 0 else 180)


def up(pin, length=2.54):
    """The pin's wire up to 3V3P."""
    end = (pin[0], round(pin[1] - length, 2))
    s.wire(pin, end)
    p3(end)


def down(pin, length=2.54):
    """The pin's wire down to GNDP."""
    end = (pin[0], round(pin[1] + length, 2))
    s.wire(pin, end)
    g(end)


def left(pin, net, kind="local", length=5.08, shape="input"):
    """The pin's wire left to a label: local, port or power."""
    end = (round(pin[0] - length, 2), pin[1])
    s.wire(pin, end)
    if kind == "local":
        s.local(net, end, rot=180)
    elif kind == "port":
        s.port(net, end, rot=180, shape=shape)
    else:
        s.power(net, end, rot=180)
    return end


def label_down(pin, net, dx=-2.54, length=5.08):
    """The pin's wire a step to the side, then down to a local label whose text runs downwards."""
    corner = (round(pin[0] + dx, 2), pin[1])
    end = (corner[0], round(pin[1] + length, 2))
    s.wire(pin, corner, end)
    s.local(net, end, rot=270)


def label_up(pin, net, length=5.08):
    end = (pin[0], round(pin[1] - length, 2))
    s.wire(pin, end)
    s.local(net, end, rot=90)


def R(ref, value, at, key, rot=0):
    return s.part("Device:R", ref, value, at, rot=rot, part=key)


def C(ref, value, at, key, rot=0):
    return s.part("Device:C", ref, value, at, rot=rot, part=key)


def ends(part):
    """A horizontal two-pin part's (left, right) pin ends."""
    a, b = part["1"], part["2"]
    return (a, b) if a[0] < b[0] else (b, a)


s.note("Trips, input side (design 4.4): nothing here needs firmware", (25.4, 22.86), size=2)

# ------------------------------------------------------------------------------------------- the reference
s.note("Reference: the trips' own 2.5 V (REF3425)", (25.4, 35.56))
ref = s.part("upsu:REF3425", "U301", "REF3425", (63.5, 55.88), part="ref3425")
path((38.1, 50.8), ref["IN"], dots=[(45.72, 50.8), (40.64, 50.8)])
p3((38.1, 50.8), rot=180)
path(ref["EN"], (45.72, ref["EN"][1]), (45.72, 50.8))
c = C("C301", "100n", (40.64, 54.61), "c100n_0603")
down(c["2"])
path(ref["OUT_F"], (101.6, 50.8), dots=[(78.74, 50.8), (83.82, 50.8), (91.44, 50.8), (96.52, 50.8)])
path(ref["OUT_S"], (78.74, ref["OUT_S"][1]), (78.74, 50.8))
c = C("C302", "100n", (83.82, 54.61), "c100n_0603")
path(c["2"], (83.82, 60.96))
s.port("ISENSE_RTN", (83.82, 60.96), rot=270, shape="passive")
s.local("VREF_P", (101.6, 50.8))
tp((91.44, 50.8))
path(ref["GND_F"], (63.5, 68.58))
g((63.5, 68.58))
path(ref["GND_S"], (66.04, 66.04), (73.66, 66.04), (73.66, 71.12))
s.port("ISENSE_RTN", (73.66, 71.12), rot=270, shape="passive")
c = s.part("Device:C", "C321", "100n", (96.52, 54.61), part="c100n_0603", dnp=True)
down(c["2"])
s.note("U301's ground sense is on\nISENSE_RTN: VREF_P is 2.5 V\nabove R401's own return.\n"
       "C321 not fitted: C302's other place", (101.6, 66.04))

# ------------------------------------------------------------------------------------------- input pulls
s.note("Inputs from the primary controller rest where they are safe", (124.46, 35.56))
for i, (net, ref_, rail) in enumerate((("RUN_SET", "R312", "GNDP"), ("TEST_PULSE", "R313", "GNDP"),
                                       ("TEST_FITTED", "R314", "GNDP"), ("RUN_OFF", "R315", "3V3P"),
                                       ("BUTTON_N", "R316", "3V3P"))):
    y = 43.18 + 7.62 * i
    s.port(net, (144.78, y), rot=180, shape="input")
    # TEST_FITTED's four readers leak into R314 (the sums above)
    r = R(ref_, *(("22k", (162.56, y), "r22k_0603") if ref_ == "R314" else ("100k", (162.56, y), "r100k_0603")), rot=90)
    a, b = ends(r)
    path((144.78, y), a)
    path(b, (171.45, y))
    s.power(rail, (171.45, y))

# ------------------------------------------------------------------------------------------- supplies
s.note("3V3P: one 100 nF beside each part's supply pin (C305 at U302, C306 at U303 and so on to C318 at U315),\n"
       "C322 at U316",
       (200.66, 35.56))
caps = [*(f"C{n}" for n in range(305, 319)), "C322"]
xs = [208.28 + 10.16 * i for i in range(len(caps) + 1)]
path((200.66, 45.72), (xs[-1], 45.72), dots=[(x, 45.72) for x in xs[:-1]])
path((200.66, 60.96), (xs[-1], 60.96), dots=[(x, 60.96) for x in xs[:-1]])
p3((200.66, 45.72), rot=180)
g((200.66, 60.96), rot=180)
for x, ref_ in zip(xs, caps):
    c = C(ref_, "100n", (x, 53.34), "c100n_0603")
    path((x, 45.72), c["1"])
    path(c["2"], (x, 60.96))
r = R("R317", "2.2k", (xs[-1], 53.34), "r2k2_0603")
path((xs[-1], 45.72), r["1"])
path(r["2"], (xs[-1], 60.96))
s.note("R317: holds 3V3P below 0.5 V when it is off and\nthe controller's pins are high (sums in trips_input.py)",
       (299.72, 68.58))

# ------------------------------------------------------------------------------------------- the 9 A trip
s.note("9 A: ISENSE (10 mV/A) against 85 mV; 128 mV with the test jumper", (25.4, 96.52))
cmp_pk = s.part("upsu:TLV3201", "U302", "TLV3201", (109.22, 119.38), part="tlv3201")
up(cmp_pk["VCC"])
down(cmp_pk["GND"])
# the threshold: VREF_P / R303 / V_PEAK / R304 to ISENSE_RTN, and R305 + R318 through U306 while no jumper is
# fitted
path((66.04, 116.84), cmp_pk["IN+"], dots=[(71.12, 116.84), (76.2, 116.84), (86.36, 116.84), (93.98, 116.84)])
s.local("V_PEAK", (71.12, 116.84), rot=90)
tp((93.98, 116.84))
r = R("R303", "107k", (76.2, 113.03), "r107k_01_0603")
path(r["1"], (76.2, 106.68))
s.local("VREF_P", (76.2, 106.68), rot=90)
r = R("R304", "5.76k", (86.36, 120.65), "r5k76_01_0603")
path(r["2"], (86.36, 127.0))
s.port("ISENSE_RTN", (86.36, 127.0), rot=270)
r = R("R305", "10k", (66.04, 120.65), "r10k_01b_0603")
r2 = R("R318", "1k", (66.04, 128.27), "r1k_01_0603")
s.wire(r["2"], r2["1"])
sw_pk = s.part("Analog_Switch:TMUX1102DBV", "U306", "TMUX1102", (48.26, 129.54), part="tmux1102")
path(r2["2"], (60.96, 132.08), (60.96, 129.54), sw_pk["1"])
s.local("V_PEAK_SW", (60.96, 132.08), rot=270)
left(sw_pk["2"], "ISENSE_RTN", "port", shape="passive")
SEL = sw_pk["4"]
path(SEL, (38.1, SEL[1]), (38.1, 137.16), (33.02, 137.16))
s.port("TEST_FITTED", (33.02, 137.16), rot=180, shape="input")
up(sw_pk["5"])
down(sw_pk["3"])
# ISENSE through its filter, from below
s.port("ISENSE", (25.4, 152.4), rot=180, shape="input")
r = R("R302", "1k", (45.72, 152.4), "r1k_01_0603", rot=90)
a, b = ends(r)
path((25.4, 152.4), a)
path(b, (96.52, 152.4), (96.52, 119.38), cmp_pk["IN-"], dots=[(88.9, 152.4), (96.52, 134.62), (96.52, 144.78)])
s.local("ISENSE_F", (96.52, 134.62))
path((96.52, 144.78), (101.6, 144.78))
s.part("Connector:TestPoint", f"TP{next(tps)}", "", (101.6, 144.78))
# 33.3 pF: three 100 pF in series
column = [C(ref_, "100p", (88.9, 156.21 + 7.62 * i), "c100p_np0_0603") for i, ref_ in enumerate(("C303", "C323", "C324"))]
assert all(x["2"] == y["1"] for x, y in zip(column, column[1:]))
path(column[-1]["2"], (88.9, 177.8))
s.port("ISENSE_RTN", (88.9, 177.8), rot=270)
# the one place ISENSE_RTN meets GNDP
s.port("ISENSE_RTN", (25.4, 175.26), rot=180)
r = R("R301", "10", (30.48, 179.07), "r10r_0603")
path((25.4, 175.26), r["1"])
down(r["2"])
s.note("R301: ISENSE_RTN's only path to\nGNDP on this sheet, for an open\ntrack; 10 Ohm, so that it carries no\n"
       "loop current worth counting. Place\nit at U302. Layout: ISENSE and\nISENSE_RTN from R401's sense pads,\n"
       "50 mOhm each at most.", (38.1, 185.42))
# the comparator's output
path(cmp_pk["OUT"], (134.62, cmp_pk["OUT"][1]), dots=[(124.46, cmp_pk["OUT"][1])])
s.local("PEAK_OK", (134.62, cmp_pk["OUT"][1]))
tp((124.46, cmp_pk["OUT"][1]))

# ------------------------------------------------------------------------------------------- ramp, on-time, blanking
s.note("Ramp from each rise of GATE_SRC; the on-time limit and the blanking compare it with VREF_P's dividers",
       (152.4, 88.9))
sw_r = s.part("Analog_Switch:TMUX1102DBV", "U305", "TMUX1102", (172.72, 111.76), part="tmux1102")
left(sw_r["2"], "GNDP", "power", length=7.62)
SEL = sw_r["4"]
path(SEL, (162.56, SEL[1]), (162.56, 119.38), (157.48, 119.38))
s.local("GATE_SRC", (157.48, 119.38), rot=180)
up(sw_r["5"])
down(sw_r["3"])
# the ramp: R306 from VREF_P into C304, held at zero by U305 while GATE_SRC is low
RAMP_Y, BUS_X = 111.76, 233.68
cmp_to = s.part("upsu:TLV3201", "U303", "TLV3201", (251.46, 114.3), part="tlv3201")
cmp_bl = s.part("upsu:TLV3201", "U304", "TLV3201", (251.46, 154.94), part="tlv3201")
path(sw_r["1"], cmp_to["IN+"], dots=[(190.5, RAMP_Y), (198.12, RAMP_Y), (205.74, RAMP_Y), (215.9, RAMP_Y),
                                     (BUS_X, RAMP_Y)])
path((BUS_X, RAMP_Y), (BUS_X, cmp_bl["IN+"][1]), cmp_bl["IN+"])
r = R("R306", "3.01k", (190.5, 107.95), "r3k01_01_0603")
path(r["1"], (190.5, 101.6))
s.local("VREF_P", (190.5, 101.6), rot=90)
c = C("C304", "2.2n", (198.12, 115.57), "c2n2_np0_0603")
down(c["2"])
tp((205.74, RAMP_Y))
s.local("RAMP", (215.9, RAMP_Y), rot=90)
for u, net, out in ((cmp_to, "V_TIMER", "TIMEOUT"), (cmp_bl, "V_BLANK", "BLANK_DONE")):
    up(u["VCC"])
    down(u["GND"])
    label_down(u["IN-"], net, dx=-2.54, length=5.08)
    o = u["OUT"]
    path(o, (274.32, o[1]), dots=[(266.7, o[1])])
    s.local(out, (274.32, o[1]))
    tp((266.7, o[1]))
# the on-time divider: R307 over R308 + R319 + R320, with R309 || R321 across them through U307 while no jumper is fitted
VT_Y = 139.7
path((200.66, VT_Y), (223.52, VT_Y), dots=[(208.28, VT_Y), (218.44, VT_Y)])
s.local("V_TIMER", (223.52, VT_Y), rot=90)
r = R("R307", "15k", (208.28, 135.89), "r15k_01_0603")
path(r["1"], (208.28, 129.54))
s.local("VREF_P", (208.28, 129.54), rot=90)
r = R("R308", "51.1k", (218.44, 143.51), "r51k1_01_0603")
r2 = R("R319", "280", (218.44, 151.13), "r280r_01_0603")
r3 = R("R320", "280", (218.44, 158.75), "r280r_01_0603")
s.wire(r["2"], r2["1"])
s.wire(r2["2"], r3["1"])
down(r3["2"])
r = R("R309", "41.2k", (200.66, 143.51), "r41k2_01_0603")
r2 = R("R321", "41.2k", (208.28, 143.51), "r41k2_01_0603")
s.wire(r2["2"], r["2"])
s.junction(r["2"])
sw_t = s.part("Analog_Switch:TMUX1102DBV", "U307", "TMUX1102", (193.04, 157.48), part="tmux1102")
path(r["2"], (200.66, sw_t["1"][1]))
s.local("V_TIMER_SW", (200.66, sw_t["1"][1]))
left(sw_t["2"], "GNDP", "power", length=5.08)
SEL = sw_t["4"]
path(SEL, (182.88, SEL[1]), (182.88, 165.1), (177.8, 165.1))
s.port("TEST_FITTED", (177.8, 165.1), rot=180, shape="input")
up(sw_t["5"])
down(sw_t["3"])
# the blanking divider
VB_Y = 175.26
r = R("R310", "107k", (208.28, 171.45), "r107k_01_0603")
path(r["1"], (208.28, 165.1))
s.local("VREF_P", (208.28, 165.1), rot=90)
path(r["2"], (220.98, VB_Y), dots=[(215.9, VB_Y)])
s.local("V_BLANK", (220.98, VB_Y))
r = R("R311", "3.16k", (215.9, 179.07), "r3k16_01_0603")
down(r["2"])

# ------------------------------------------------------------------------------------------- pulse logic
s.note("Pulse: GATE_DRV = GATE_SRC and RUN and PULSE_OK.\nU309 stops the pulse at 9 A (after the blanking) "
       "or at the on-time limit,\nand is cleared until the blanking ends.", (292.1, 83.82))
src = s.part("74xGxx:74LVC1G0832", "U308", "SN74LVC1G0832", (322.58, 111.76), part="sn74lvc1g0832")
left(src["1"], "TEST_PULSE", "port")
left(src["3"], "TEST_FITTED", "port")
left(src["6"], "GATE_P", "port")
up(src["5"])
down(src["2"])
gate = s.part("74xGxx:74LVC1G11", "U310", "SN74LVC1G11", (381.0, 127.0), part="sn74lvc1g11")
up(gate["5"])
down(gate["2"])
path(src["4"], (355.6, src["4"][1]), (355.6, gate["6"][1]), gate["6"], dots=[(349.25, src["4"][1])])
tp((349.25, src["4"][1]), rise=-5.08)
s.local("GATE_SRC", (355.6, src["4"][1]))
left(gate["1"], "RUN", "port", length=7.62, shape="output")
path(gate["4"], (403.86, gate["4"][1]), dots=[(396.24, gate["4"][1])])
s.port("GATE_DRV", (403.86, gate["4"][1]), shape="output")
tp((396.24, gate["4"][1]), rise=-5.08)
stop = s.part("74xGxx:74AUC1G74", "U309", "SN74LVC1G74", (337.82, 147.32), part="sn74lvc1g74")
left(stop["D"], "3V3P", "power")
left(stop["C"], "TIMEOUT")
label_up(stop["~{PRE}"], "PEAK_OK")
up(stop["VCC"])
end = (stop["~{CLR}"][0], round(stop["~{CLR}"][1] + 5.08, 2))
s.wire(stop["~{CLR}"], end)
s.local("BLANK_DONE", end, rot=270)
down(stop["GND"])
s.no_connect(stop["Q"])
qn = stop["~{Q}"]
path(qn, (360.68, qn[1]), (360.68, gate["3"][1]), gate["3"], dots=[(355.6, qn[1])])
tp((355.6, qn[1]))
s.local("PULSE_OK", (360.68, qn[1]))

# ------------------------------------------------------------------------------------------- the RUN latch
s.note("RUN latch: set only by a rising edge of RUN_SET; cleared by BUTTON_N low, RUN_OFF high, or 3V3P\n"
       "below 2.93 V and for 120-280 ms after (U314). OUTPUT_ENABLE_P is RUN with no test jumper.", (25.4, 203.2))
inv = s.part("74xGxx:74LVC1G04", "U312", "SN74LVC1G04", (190.5, 215.9), part="sn74lvc1g04")
left(inv["2"], "RUN_OFF", "port")
s.no_connect(inv["1"])
up(inv["5"])
down(inv["3"])
sup = s.part("Power_Supervisor:LM809", "U314", "TPS3809K33", (190.5, 248.92), part="tps3809k33")
up(sup["VCC"])
down(sup["GND"])
for ref_, x in (("C319", 152.4), ("C320", 162.56)):
    c = C(ref_, "10u", (x, 248.92), "c10u_1210")
    up(c["1"])
    down(c["2"])
s.note("C319, C320: 3V3P rises at 15 µs/V or slower,\nas U314's power-up reset needs", (139.7, 264.16))
clr = s.part("74xGxx:74LVC1G11", "U313", "SN74LVC1G11", (226.06, 233.68), part="sn74lvc1g11")
up(clr["5"])
down(clr["2"])
path(inv["4"], (205.74, inv["4"][1]), (205.74, clr["6"][1]), clr["6"])
rst = sup["~{RESET}"]
path(rst, (203.2, rst[1]), (203.2, clr["1"][1]), clr["1"])
b = clr["3"]
path(b, (208.28, b[1]), (208.28, 256.54))
s.port("BUTTON_N", (208.28, 256.54), rot=270, shape="input")
run = s.part("74xGxx:74AUC1G74", "U311", "SN74LVC1G74", (281.94, 220.98), part="sn74lvc1g74")
left(run["D"], "3V3P", "power")
left(run["C"], "RUN_SET", "port", length=7.62)
pre, vcc = run["~{PRE}"], run["VCC"]
path(pre, (pre[0], 205.74), (vcc[0], 205.74))
path(vcc, (vcc[0], 203.2), dots=[(vcc[0], 205.74)])
p3((vcc[0], 203.2))
down(run["GND"])
o = clr["4"]
path(o, (246.38, o[1]), (246.38, 238.76), (run["~{CLR}"][0], 238.76), run["~{CLR}"], dots=[(246.38, 236.22)])
s.local("CLR_N", (259.08, 238.76))
path((246.38, 236.22), (243.84, 236.22))
s.part("Connector:TestPoint", f"TP{next(tps)}", "", (243.84, 236.22))
q = run["Q"]
path(q, (312.42, q[1]), dots=[(302.26, q[1])])
s.port("RUN", (312.42, q[1]), shape="output")
tp((302.26, q[1]))
either = s.part("74xGxx:74LVC1G0832", "U315", "SN74LVC1G0832", (327.66, 231.14), part="sn74lvc1g0832")
up(either["5"])
down(either["2"])
oe = s.part("74xGxx:74LVC1G04", "U316", "SN74LVC1G04", (365.76, either["4"][1]), part="sn74lvc1g04")
up(oe["5"])
down(oe["3"])
s.no_connect(oe["1"])
qn = run["~{Q}"]
path(qn, (307.34, qn[1]), (307.34, either["1"][1]), either["1"])
left(either["3"], "3V3P", "power")
left(either["6"], "TEST_FITTED", "port", length=7.62)
path(either["4"], oe["2"])
path(oe["4"], (383.54, oe["4"][1]))
s.port("OUTPUT_ENABLE_P", (383.54, oe["4"][1]), shape="output")

s.save(ROOT / "hardware" / "channel" / "trips_input.kicad_sch")
