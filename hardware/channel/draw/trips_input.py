# SPDX-FileCopyrightText: 2026 The μPSU contributors
# SPDX-License-Identifier: GPL-3.0-or-later
"""Draws hardware/channel/trips_input.kicad_sch: the input side's trips and the RUN latch (design section 4.4). Run
with the project's Python; it needs KiCad 10 or Docker. Everything here is on 3V3P and GNDP; tests in
tests/test_hw_trips_input.py.

What it does. GATE_SRC = GATE_P, or TEST_PULSE while the test jumper is fitted (U308, Y = A.B + C). GATE_OK =
GATE_SRC and RUN_Q and PULSE_OK (U310), and GATE_DRV = GATE_OK and GATE_ON and CYCLE (U324): the least period, below,
makes GATE_ON and CYCLE, and can only take drive away. PULSE_OK is the stop latch U309's Q-bar: its PRE-bar is
PEAK_OK, low at 9 A; its clock is TIMEOUT, which rises at the on-time limit; its CLR-bar is BLANK_DONE, low while the
ramp is under the blanking level. So the latch is held clear (Q-bar high) from the emptying of the ramp at the end of
one cycle until 150 ns into the next, and with PRE-bar and CLR-bar both low Q-bar stays high (SCES794G p. 10,
Table 8-1): the 9 A comparator is ignored for that time. After it, 9 A presets the latch and the on-time limit clocks
it, and either ends the pulse until the next accepted rise.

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
        1.7-7.9 ns (p. 7); it needs a pulse on CLK, or a low on PRE or CLR, of 2.7 ns, PRE or CLR high 1.2 ns
        before CLK rises, and D steady from 1.3 ns before CLK to 1.2 ns after (p. 7).
        SN74LVC1G11 (SCES487J p. 6): 1.3-6.2 ns. SN74LVC1G0832 (SCES606E p. 6): 1.8-5.9 ns.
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
    higher: the trip is 0.024 A later (simulated), plus whatever the plane between R401 and R301 drops. With every
    tolerance high at 5 A/µs it ends at 10.14 A, inside the window. Only a supply below GNDP or a detector could make
    it trip early instead; a link at R401's pads (the review's other way) would be worse, as ISENSE_RTN would then
    float up through R303 and the trip would never act.
    A step in that ground difference also moves VREF_P against GNDP, which the ramp and its dividers use. A steady
    difference moves no time, as the ramp and its levels are both shares of VREF_P. After a step the ramp goes to its
    new place with its own time constant, and a bare divider at once: 50 mV shortly before the on-time limit would
    move it by 0.11 µs. So the on-time's level and the period's each have 280 pF to GNDP, two 560 pF C0G in series
    (C335 + C336 on V_TIMER, C333 + C334 on V_PERIOD): with the dividers' 7.4-12.3 kOhm that is 2.1-3.4 µs, and the
    level then follows a step about as the ramp does. At the low corners, with 50 mV of either sign, steady or as a
    step at the worst time (scanned): on-time 4.387 µs at least (+50 mV as the ramp starts; 4.388 µs for -50 mV at
    3.1 µs; limit 4.3), with the jumper 9.606 µs (-50 mV at 6.6 µs; 9.2). The blanking's level has no capacitor, as
    its ramp is short: 155.3 ns at least (-50 mV 168 ns after the gate signal rises; 150). The least period's cycle
    moves by 16 ns at the most: later by 16.0 ns for -50 mV as the ramp starts and by 11.4 ns for +50 mV at 3.3 µs,
    sooner by 15.0 ns for +50 mV as it starts and by 9.6 ns for -50 mV at 3 µs.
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
        SN74LVC1G74 8.2, SN74LVC1G11 2 x 6.2 (U310, then U324), UCC27517A 26: 135.4 ns.
        At 1.61 A/µs: 9.416 + 1.61 x 0.1354 = 9.634 A. At 5 A/µs: 9.416 + 0.677 = 10.093 A (limit 10.3).
    Low corner: VREF 2.49761 V: V_PEAK 84.83 mV; - 6.48 + 0 = 78.35 mV; R401 10.1325 mOhm: 7.732 A. Delays:
        32.8 + 3 + 1.7 + 2 x 1.3 + 4 = 44.1 ns. At 1.61 A/µs: 7.803 A, less 1.61 mV / 10.1325 mOhm = 0.159 A for the
        inductance: 7.644 A (limit 7.5). At 5 A/µs: 7.953 - 0.493 = 7.459 A (reported, not limited).
    Simulated (the drawn sheet, same corners, 1 nH at the low corner): 7.652-9.642 A at 1.61 A/µs, 7.487-10.119 A
        at 5 A/µs.
    Why 85 mV and not the 90 mV of the first design (Ruling AN): with these delays 90 mV would end at 10.57 A at
        5 A/µs, 0.27 A over the window's upper end; 85.3 mV leaves at least 0.30 A at the low end, 0.21 A at the top.
    With the test jumper (13 A nominal; Ruling AR: 11.5-14.04 A at 1.61 A/µs, 11.5-14.5 A at 5 A/µs):
        high 128.47 + 6.41 + 0.6 = 135.48 mV, 13.730 A: 13.948 A at 1.61, 14.407 A at 5 A/µs;
        low 126.95 - 6.41 + 0 = 120.54 mV, 11.896 A: 11.967 A at 1.61, 12.117 A at 5 A/µs; less the inductance,
        11.808 A and 11.623 A.
        Simulated: 11.810-13.963 A and 11.644-14.438 A.
        For the bench: on a worst-case board the 13 A backstop can end a pulse at about 11.8 A, so "pulses to 12 A"
        in the saturation test (design section 9) may read 11.8 A; that still passes the 0.32 T point.
    Budget in the form of the first pass's budget.py, as a share of the threshold at 5 A/µs: comparator -6.48
        to +7.08 mV, -7.6% to +8.3% of 85.3 mV; R401 1.325%; reference and divider 0.096% + 0.26% x 2 = 0.62%;
        static -9.5% to +10.2%; the delay spread (135.4 - 44.1) ns x 5 A/µs = 0.46 A, 5.4% of 8.53 A.

Ramp, on-time limit and blanking
    R306 3.01k (0.1%) from VREF_P charges C304 2.2 nF (1% C0G) while a cycle runs (CYCLE high: from an accepted rise
    of the gate signal, see the least period). While none runs U305 empties it through R322 (10 Ohm, 1%, 400 ppm/K:
    9.64-10.36 Ohm) and holds it there: (Ron + R322) / R306 of VREF_P, 16.7 mV at most (Ron 9.8 Ohm most) and 8.0 mV
    with no Ron at all. With U305's D, 10 pF (SCDS410D p. 6), tau = 6.652 µs. The ramp goes from a share a of VREF_P
    to a share k after tau x ln((1 - a) / (1 - k)).
    U305 stays a TMUX1102 (cost-down 6.4 offered an SN74LVC1G3157 here). It empties C304 from 1.2-1.25 V at the end of
    a cycle, 1.95-1.97 V with the test jumper, and 2.502 V, all of VREF_P, if GATE_P or TEST_PULSE stays high.
    Through the SN74LVC1G3157, from 1.25 V, that is 178 mA at the start at its 7 Ohm typical (3 V) and 138 mA at its
    9 Ohm maximum, every cycle, against an absolute maximum of 128 mA with no allowance for a pulse (SCES424O pp. 5, 7).
    The TMUX1102 is rated for 300 mA peaks to 85 °C and 180 mA at 125 °C (1 ms, 10% duty, SCDS410D p. 4), 285 mA at
    the board's hottest, 90 °C. R322 is there for that: from 2.502 V the peak is 187.6 mA at the switch's typical
    3.7 Ohm (p. 6; no minimum is given), and 259.6 mA with no switch resistance at all
    (test_a_switch_on_a_capacitor_stays_inside_its_peak_current). Without R322 it was 676 mA. R322 leaves the ramp
    8-17 mV up, which alone would end the blanking about 22 ns early: R311 + R323 allow for it.
    On-time: R307 15k over R308 + R319 + R320 (51.1k + 280 + 280 = 51.66k) || R309 || R321 (2 x 41.2k = 20.6k;
        U307 on while no jumper): 14.73k / 29.73k = 0.4954, V_TIMER 1.2385 V; from the ramp's rest at 12 mV, 4.52 µs.
        Jumper: 51.66 / 66.66 = 0.7750, 1.9374 V, 9.89 µs. The kit's values are chosen so that the longest on-time
        does not rise: the falling-3V3 window (tests/test_hw_board.py, known open) counts pulses of that length.
        C335 + C336, 280 pF from V_TIMER to GNDP: see the 9 A trip, on steps in the ground difference.
        Error: offset 4 mV + |1.65 - 1.24| x 10^(-56/20) = 4.65 mV, and half the hysteresis, none at the short
        end and 0.6 mV at the long end; delays U305 1-22 ns, TLV3201 3-55 ns, SN74LVC1G74 CLK to Q-bar
        2.2-8.2 ns, GATE_OK's gate U310 1.3-6.2 ns. The ramp starts as CYCLE rises and the gate one flip-flop later
        (U322, 2.2-7.9 ns), which comes off the on-time, taken the other way. GATE_DRV's own gate delay is on both
        edges.
        Worst: 4.398-4.731 µs (limit 4.3-4.9; the firmware's longest pulse is 4.25 µs); jumper 9.655-10.223 µs
        (9.2-10.8). Simulated: 4.402-4.732 µs and 9.657-10.224 µs.
    Blanking: R310 107k over R311 + R323 (3.4k + 280 = 3.68k): 0.03325, V_BLANK 83.1 mV; from the ramp's rest at
        12 mV, 192 ns, plus delays. Offset 4 + 2.48 mV is +-8% of 83.1 mV; hysteresis none at the short end, 0.6 mV
        at the long end. Worst: 158.2-316.9 ns (at least 150 ns). Simulated, with 20 A flowing at turn-on:
        160.1-318.4 ns. Task 13's trips.inc takes 150 ns plus a 30 ns gate delay; its upper end is not limited.
    In 150 ns T1's current rises by at most 0.75 A at 5 A/µs (section 4.4: about 0.2 A at 1.61 A/µs).

The least period (protection gaps design, section 5.1; Ruling BG)
    A rise of the gate signal is accepted only while the ramp is ready: empty, and no cycle running. An accepted rise
    starts a cycle and gives one gate pulse. The cycle lasts until the ramp has passed the period level and the pulse
    is over; then the ramp is emptied, and it is ready again once it is under the blanking level. A rise at any other
    time gives no gate pulse at all, however long the signal then stays high, and neither restarts the cycle nor
    shortens it.
    Only a rise of the gate signal starts a cycle. A rise of RUN under a gate signal that is already high starts
    none, whenever it comes (in mid-cycle, during the emptying, as the ramp becomes ready or after it), and nor does
    RUN coming back after the gate signal rose while RUN was low: the gate stays off until the gate signal has
    fallen and risen again (test_run_set_again_gives_no_pulse_until_the_gate_signal_rises_again). RUN low still
    stops the gate at once, through GATE_OK's gate and GATE_DRV's.
    GATE_RUN = GATE_SRC and RUN and ARMED (U319). ARMED is the Q of U325, an SN74LVC1G74 used as a set-reset latch, its
    clock and D at GNDP: GATE_SRC low on PRE-bar sets it and RUN_I low on CLR-bar clears it (with both low its Q is
    high; if GATE_SRC then rises while RUN_I is still low, it is cleared). RUN_I is RUN again, made by the inverter
    U326 from the RUN latch's Q-bar (RUN_N): RUN_Q reaches a controller's pin through R329, and every LVC pin on it counts
    against an unpowered 3V3P, and tests/test_hw_join.py's 243 µA had 2.7 µA left. So GATE_RUN rises only as GATE_SRC
    does, or as ARMED does when GATE_SRC has fallen and risen again inside U325's delay, and never as RUN does. While
    RUN stays set U325 stays set, whatever the gate signal does, and adds nothing to the gate's path. The cycle
    flip-flop U320 has D and PRE-bar high, CLK = GATE_RUN and CLR-bar = EMPTYING_N; its Q is CYCLE, which opens U305,
    so the ramp runs while CYCLE is high. CYCLE clocks the on flip-flop U322 (D and PRE-bar high), whose CLR-bar is
    GATE_RUN: its Q, GATE_ON, is high from the accepted rise until the gate signal or RUN falls, and cannot come back
    before the next accepted rise. U317 compares the ramp with V_PERIOD: its output PERIOD_DONE_N is low once the ramp
    has passed it. CYCLE_END_N = PERIOD_DONE_N or GATE_ON (U323, its B at 3V3P). The emptying latch U321 is an
    SN74LVC1G74 used as a set-reset latch, its clock and D at GNDP: CYCLE_END_N low on PRE-bar sets it, and BLANK_DONE
    low on CLR-bar, the ramp under the blanking level, clears it. Its Q-bar is EMPTYING_N, which holds U320 clear, and
    so U305 on, for the whole emptying. U324 adds GATE_ON and CYCLE to the gate. GATE_OK, the gate as it was before,
    stays in front of it: the gate signal, RUN and the stop latch each still reach the gate through gates alone, so no
    flip-flop's state can drive it while one of them is low, as while 3V3P rises (nothing says what state a flip-flop
    starts in). CYCLE is at U324 so that the gate is never on without the ramp running, which the 9 A trip's blanking
    and the on-time limit both need.
    Timing it rests on (test_the_cycle_logic_keeps_inside_the_flip_flops_timing). No set-up or hold time: every D is
    tied to a supply. U322's CLR-bar is high again 2.2 ns or more before its clock rises, U320 being between them (1.2
    ns needed). The low on U321's PRE-bar lasts until U321, U320 and U323 have answered it, 5.2 ns or more, and the low
    on U320's CLR-bar for the whole emptying, 56 ns or more (2.7 ns needed). U321 can see PRE-bar and CLR-bar low
    together, if U317 is still answering as the ramp is ready: its Q-bar is then high, as after a clear, and PRE-bar is
    high again (61.6 ns at most after the emptying starts: the ramp back under the period level, U317 and U323) before
    CLR-bar can be (73.1 ns at least: the emptying, U321 and U320, and the ramp's climb back to the blanking level from
    where it fell to meanwhile; no delay is taken for U303 or U305, which have no least). U325 has no clock, so no
    set-up, hold or recovery time. It must be clear before RUN can rise again, so that the rise finds ARMED low at
    U319. From the start of a clearing pulse on the RUN latch's CLR-bar, RUN_N is high within 7.9 ns, RUN_I low 4.2 ns
    later (U326, SCES214AF p. 7) and ARMED low 7.9 ns after that: 20.0 ns (RUN_CLEAR_NEEDS), and RUN is not high again
    before the pulse's end. A shorter pulse does too unless RUN_SET rises again within 20.0 ns of its start. The
    supervisor's lasts 120 ms or more and the button's as long as a finger; RUN_OFF's is the primary controller's to
    keep. What it cannot keep: the gate signal's own pulses, and a rise that comes just as the ramp becomes ready. A
    pulse shorter than the flip-flops need, or a rise within their 1.2 ns of the ramp becoming ready, may be taken
    either way, or give a short pulse on CYCLE; the gate then gets a short pulse at the most, never drive without a
    ramp. Nor can it keep RUN's own edges. When RUN rises again within 20.0 ns of the start of its clearing, its rise
    may start a pulse. When the gate signal rises within 7.9 ns before RUN's rise (U325's delay) or 10.2 ns after it
    (while RUN_I is still to follow RUN), that rise may give a whole pulse, a short one or none. Both windows are sums
    that no test holds, and the 10.2 ns leaves out U325's own settling, up to 7.9 ns more. And a low of the gate signal
    shorter than 2.7 ns may not arm U325, so that the rise after it gives no pulse.
    Period level: R324 + R325 (5.76k + 10k) over R326 56k || R327 + R328 (2 x 10k; U318 on while no jumper):
        14.737k / 30.497k = 0.4832, V_PERIOD 1.2081 V. Jumper: 56 / 71.76 = 0.7804, 1.9509 V. C333 + C334, 280 pF to
        GNDP. Error: offset 4 mV + |1.65 - 1.21| x 10^(-56/20) = 4.70 mV, and the hysteresis as above.
    The least time between two accepted rises, every part the way that makes it short, for a rise accepted the
        moment the ramp is ready, so that the ramp starts from the blanking level itself, 90.0 mV: U320 2.2 ns; the
        ramp to 1201.1 mV, 4033.4; U323 1.8, U321 1.7, U320 1.7; emptying to the blanking level through no Ron and
        9.64 Ohm, 56.1; U321 1.7: 4.099 µs (at least 4.05). Jumper: 9.657 µs (9.2). Nothing is taken in it for U305,
        U317 or U304: the switch and the comparators have no least delay in their datasheets. Nor is any capacitance
        taken on the ramp but C304's own, 1.195% low: U305's D (10 pF, typical only: SCDS410D p. 7), the
        comparators' inputs and the layout have no least. So this is a bound: nothing real makes the period shorter.
    The most from an accepted rise until the ramp is ready again, from a ramp at rest: U320 7.9 ns, U305 22; the
        ramp to 1215.9 mV, 4451.0; U317 55, U323 5.9, U321 7.9, U320 7.9, U305 22, while the ramp runs on by about 19 mV;
        emptying to 75.6 mV through 9.8 + 10.36 Ohm, 136.5; U304 55, U321 7.9; U320's recovery 1.2: 4.780 µs (at most
        4.85). Jumper: 10.618 µs. This one is a sum and no bound: it takes U305's typical 10 pF on the ramp and
        nothing for the comparators' inputs or the layout. Each pF more makes it 2.05 ns longer; 34.0 pF more would
        bring it to 4.85 µs (hw_common.READY_STRAY_LEFT), and less than that for the simulated figures below, which
        are later than the sum. Where a least delay is taken for the switch or a comparator in this sheet's other
        sums and in the simulations' least corners (the on-time, the blanking, the 9 A trip), it is 1 ns and 3 ns,
        assumed: no datasheet gives them.
    Simulated: between two accepted rises, 4.260 µs at the least for a train of 10 ns pulses, and 4.228 µs after
        a rise swept in 1 ns steps to the first instant it is accepted (4.21 µs with the ground step; with the
        jumper 9.840 µs for the train). Ready again 4.804 µs at the most after the gate signal's rise, 4.820 µs with
        the ground step. A swept rise is accepted from 56-206 ns after the cycle's end, never with the ramp above the
        blanking level, and gives a whole pulse or none; in the simulation the edge between the two is one instant.
    A train at 4.90 µs is never cut (twenty pulses, both corners), nor one at 5.0 µs. 4.90 µs is the channel
        controller's 5.0 µs on an oscillator 2% fast; ST gives its HSI16 as 1.56% fast at the most over 0 to
        85 °C and 2.06% over -40 to 125 °C (DS12288 Rev 6, Table 43, p. 120: 16.08 MHz at the factory, +1% or +1.5%,
        +0.05% over VDD, multiplied). At 2.06% the 5.0 µs is 4.899 µs, still over the 4.85 µs; a train at it passes
        whole too.
    The gate's own delay: its rise now passes U308, U319, U320, U322 and U324, 8.8-34.1 ns (it was U308 and U310,
        3.1-12.1 ns), and its fall U308, U310 and U324, 4.4-18.3 ns: a pulse reaches the gate up to 15.8 ns shorter
        than the gate signal. The trips' own path to the gate has one gate more (U310, then U324), which is in the
        9 A trip's sums above.

RUN latch
    U311 (SN74LVC1G74): D and PRE-bar high, CLK = RUN_SET, so only a rising edge sets it and a controller stuck
    high cannot hold it set. CLR_N = U313 (SN74LVC1G11) of BUTTON_N, RESET of U314 (TPS3809K33 on 3V3P) and
    RUN_OFF through U312 (SN74LVC1G04). CLR-bar = RUN_CLR_N = U327 (SN74LVC1G11) of CLR_N, MID_OK and V10_OK. The
    inlet sheet makes both: MID_OK from the MID watcher's optocoupler, low while MID is over the watcher's level
    (protection gaps design, section 6), and V10_OK from 10V's supervisor, low while 10V is under 7.71-8.23 V and for
    120-280 ms after (section 5.2). U327 adds 1.3-6.2 ns to each clear.
    Q is RUN_Q, which U310 and U319 read; where this file says RUN of the gate's logic, it is this net. The port RUN, to
    the primary controller's pin (CN4-15), is behind R329 = 470 Ohm (protection gaps design, section 5.5). If firmware sets
    that pin as an output by mistake, 7.8 mA at most flows (3.6 V in 462 Ohm), against 20 mA for the pin (DS12589 Rev 6
    Table 15, p. 70) and 50 mA for Q (SCES794G p. 5), and 28 mW in R329. Q then still outweighs the pin, with 3V3P
    at 3 V or more: 0.4 V at most low and 2.4 V at least high, at 16 mA (p. 7), against the gates' 0.8 and 2.0 V.
    Against the 5.1 kOhm pull-down that PB4 may have (pins.md), the pin is at 2.79 V at least, over its 2.52 V (0.7 x 3.6 V);
    that takes the pull-down 20% low and Q's drop on a line between two datasheet points, both assumed (tests/test_hw_join.py). R329 is in no path to
    the gate, so no delay of the trips or of RUN's clear has it.
    Q-bar with TEST_FITTED gives OUTPUT_ENABLE_P = RUN and no jumper:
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
    where the curve is an equivalent part's): C319, C320 2 x 7.23 µF; C114 (4.7 µF) 3.23 µF; 32 x 100 nF X7R (inlet
    sheet 1, this sheet 27, link 4) 2.21 µF; 19.89 µF in all: 39.8 µs/V, a 131 µs rise at the fastest
    (test_3v3p_rises_no_faster_than_the_supervisor_is_given_for).
    The TPS70933 is stable with 1.5-47 µF effective and 0-0.2 Ohm ESR (SBVS186H p. 14, section 8.1.1); the most
    on 3V3P, every part 10% high, 15% more for temperature and nothing lost to bias, is 35.3 µF. Start-up with 10V
    up: charging 35.3 µF to 3.3 V takes 0.23 ms at 500 mA and 0.58 ms at the least current limit, 200 mA, so the
    current limit may set the start-up rather than tSTR (600 µs most, given with a 47 Ohm load: p. 5, note 2). The
    charge, 116.5 µC, comes from 10V's output capacitors (47 µF + 10 µF): a dip of about 2.0 V before its converter
    answers. From 10V's own start 3V3P follows 10V's soft start, 35.3 µF x 2.1 V/ms, about 74 mA.
    td (120-280 ms) is given for VDD at VIT- + 0.2 V or above (p. 6), and 3V3P (3.234 V at least) is above 3.19
    V, so RESET clears the latch for 120 ms from the end of the rise. The SN74LVC1G74 gives no limit on its
    supply's rise (SCES794G p. 6 limits only input edges).
    The tests rise in 49.5 µs (15 µs/V), 10 ms and 1 s, inside the datasheets; and in 17 µs (the least
    capacitance before C319 and C320) and 1 µs, margin cases beyond the TPS3809's datasheet.
    Inputs from the controller rest at their safe level when it is absent or in reset (pins.md: at most 100 kOhm):
    RUN_SET, TEST_PULSE, TEST_FITTED to GNDP (R312-R314); RUN_OFF and BUTTON_N to 3V3P (R315, R316), so the latch
    is cleared. 100 kOhm against the STM32's 150 nA leakage is 15 mV, and with one LVC input's 5 µA (II, SCES794G p. 7
    and the like) 0.52 V, under VIL, 0.8 V. TEST_FITTED has five readers: U308 and U315 (5 µA each) and the SEL of
    U306, U307 and U318 (0.05 µA each, SCDS410D p. 7), 10.15 µA. Into 100 kOhm that is 1.03 V, so R314 = 22k: 0.23 V, and
    0.30 V with the controller's pin high (inlet sheet).

Back-powering (3V3P at 0 V, the Nucleo on its own USB)
    The models have no input clamps, so this is a count, made by test_controller_pins_cannot_power_3v3p from the
    netlists of this sheet and the link sheet. Every primary controller pin on them (pins.csv) is taken as high at
    3.3 V, or pulled up: the loader holds a pull-up on TX_P, 25 kOhm at least (DS12288 p. 128). Each meets only a
    resistor, an LVC pin (6.5 V with VCC at 0, Ioff 10 µA at most) or a TMUX1102 SEL (0.05 µA); the ISO7762F's
    pins, which would go above VCC1 + 0.5 V (SLLSER1H p. 6), are reached only through LVC parts on the link sheet,
    TX_P through U503 there. Into 3V3P, taking every Ioff as reaching it and the pull-ups 1.65% low:
        R315, R316 to 3V3P and the link sheet's R505: 3 x 33.6 µA = 100.7 µA; LVC pins on RUN_SET (U311), RUN_OFF
        (U312), TEST_PULSE (U308), TEST_FITTED (U308, U315), BUTTON_N (U313) and RUN (U310, U311, U319, through R329,
        for which no credit is taken):
        9 x 10 µA; on the link sheet U502's three inputs and U503's output: 4 x 10 µA; SEL of U306, U307 and U318:
        0.15 µA. Total 230.9 µA. R317 (2.2k, 1.65% high) holds 3V3P at 0.52 V at most, under the test's 0.55 V, the
        1.1 V where U314 starts and the 1.65 V the logic needs. U325 reads RUN_I and not RUN for this count's sake.
    The other way: RUN goes to the Nucleo's CN4-15 from 3V3P logic through R329; an STM32G431 pin takes 4 V with VDD at 0
    (DS12589 Table 14, p. 69), and the controller's pins see at most 3V3P, the TPS70933's 3.3 V, below 3.6 V.
    GATE_DRV into the UCC27517A: see above.

Loads
    3V3P: REF3425 95 µA and its load (dividers 22.6 + 84 + 22.6 + 82 µA, ramp 0.83 mA while no cycle runs)
    1.14 mA; TLV3201 4 x 65 µA; TMUX1102 4 x 1 µA; TPS3809 25 µA; seventeen LVC parts 17 x 10 µA; R315 or R316 33 µA
    each while their pin is low; R317 1.5 mA. About 3.2 mA. With the link sheet's 10.5 mA, 13.7 mA of the TPS70933's
    47 mA.
    C319 and C320 add only their leakage.
    10V: nothing on this sheet.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "hardware" / "tools"))

import sheet  # noqa: E402

s = sheet.Sheet("Trips, input side: 9 A, on-time, blanking and the RUN latch", paper="A2")
tps = iter(range(301, 340))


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
       "C322 at U316; C325 at U317 and so on to C332 at U324 are with the least period, below",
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
s.note("Ramp from each accepted rise of the gate signal, for a whole cycle; the on-time limit, the blanking and the "
       "period level compare it with VREF_P's dividers", (152.4, 88.9))
sw_r = s.part("Analog_Switch:TMUX1102DBV", "U305", "TMUX1102", (165.1, 111.76), part="tmux1102")
left(sw_r["2"], "GNDP", "power", length=7.62)
SEL = sw_r["4"]
path(SEL, (154.94, SEL[1]), (154.94, 119.38), (152.4, 119.38))
s.local("CYCLE", (152.4, 119.38), rot=180)
up(sw_r["5"])
down(sw_r["3"])
# the ramp: R306 from VREF_P into C304, held near zero by U305, through R322, while no cycle runs
RAMP_Y, BUS_X = 111.76, 233.68
cmp_to = s.part("upsu:TLV3201", "U303", "TLV3201", (251.46, 114.3), part="tlv3201")
cmp_bl = s.part("upsu:TLV3201", "U304", "TLV3201", (251.46, 154.94), part="tlv3201")
a, b = ends(R("R322", "10", (181.61, RAMP_Y), "r10r_0603", rot=90))
path(sw_r["1"], a, dots=[(175.26, RAMP_Y)])
s.local("RAMP_SW", (175.26, RAMP_Y), rot=90)
path(b, cmp_to["IN+"], dots=[(190.5, RAMP_Y), (198.12, RAMP_Y), (205.74, RAMP_Y), (215.9, RAMP_Y),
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
path((170.18, VT_Y), (223.52, VT_Y), dots=[(200.66, VT_Y), (208.28, VT_Y), (218.44, VT_Y)])
# 280 pF on the level, two 560 pF in series: it then follows a step of VREF_P against GNDP about as the ramp does
c = C("C335", "560p", (170.18, 143.51), "c560p_np0_0603")
c2 = C("C336", "560p", (170.18, 151.13), "c560p_np0_0603")
s.wire(c["2"], c2["1"])
down(c2["2"])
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
r = R("R311", "3.4k", (215.9, 179.07), "r3k4_01_0603")
r2 = R("R323", "280", (215.9, 186.69), "r280r_01_0603")
s.wire(r["2"], r2["1"])
down(r2["2"])

# ------------------------------------------------------------------------------------------- pulse logic
s.note("Pulse: GATE_OK = GATE_SRC and RUN_Q and PULSE_OK; GATE_DRV = GATE_OK and GATE_ON and CYCLE (the least "
       "period, below, makes GATE_ON and CYCLE).\n"
       "U309 stops the pulse at 9 A (after the blanking) or at the on-time limit,\nand is cleared until the "
       "blanking ends.", (292.1, 83.82))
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
left(gate["1"], "RUN_Q", length=7.62)
# the least period's gate: no drive without an accepted rise (GATE_ON) and a running ramp (CYCLE)
last = s.part("74xGxx:74LVC1G11", "U324", "SN74LVC1G11", (424.18, 127.0), part="sn74lvc1g11")
up(last["5"])
down(last["2"])
path(gate["4"], last["1"], dots=[(398.78, gate["4"][1])])
s.local("GATE_OK", (398.78, gate["4"][1]), rot=90)
left(last["6"], "GATE_ON", length=5.08)
left(last["3"], "CYCLE", length=5.08)
path(last["4"], (447.04, last["4"][1]), dots=[(439.42, last["4"][1])])
s.port("GATE_DRV", (447.04, last["4"][1]), shape="output")
tp((439.42, last["4"][1]), rise=-5.08)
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
s.note("RUN latch: set only by a rising edge of RUN_SET; cleared by BUTTON_N low, RUN_OFF high, MID over the\n"
       "watcher's level (MID_OK low), 10V below about 8 V (V10_OK low) or 3V3P below 2.93 V (U314), each supervisor\n"
       "for 120-280 ms after.\n"
       "OUTPUT_ENABLE_P is RUN with no test jumper.", (25.4, 203.2))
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
# RUN_CLR_N: CLR_N, MID_OK (the MID watcher, by way of the inlet sheet) and V10_OK (10V's supervisor, on the inlet sheet)
watch = s.part("74xGxx:74LVC1G11", "U327", "SN74LVC1G11", (254.0, 259.08), part="sn74lvc1g11")
path(o, (246.38, o[1]), (246.38, 243.84), (233.68, 243.84), (233.68, watch["6"][1]), watch["6"], dots=[(246.38, 236.22)])
s.local("CLR_N", (246.38, 241.3))
left(watch["1"], "MID_OK", "port", length=7.62)
left(watch["3"], "V10_OK", "port", length=7.62)
up(watch["5"])
down(watch["2"])
RCX = run["~{CLR}"][0]
path(watch["4"], (RCX, watch["4"][1]), run["~{CLR}"], dots=[(RCX, 256.54)])
s.local("RUN_CLR_N", (RCX, 251.46))
path((246.38, 236.22), (243.84, 236.22))
s.part("Connector:TestPoint", f"TP{next(tps)}", "", (243.84, 236.22))
q = run["Q"]
# RUN's pin is a controller's: every gate reads RUN_Q, on the latch's side of R329
path(q, (309.88, q[1]), dots=[(302.26, q[1])])
s.local("RUN_Q", (303.53, q[1]))
r = s.part("Device:R", "R329", "470", (313.69, q[1]), rot=90, part="r470r_0603")
ends = sorted((r["1"], r["2"]))
assert ends[0] == (309.88, q[1]), r.pins
s.port("RUN", ends[1], shape="output")
s.note("R329: with 3V3P at 3 V or more, a controller pin set as an\noutput by mistake cannot hurt U311 or turn the gate on",
       (337.82, q[1] - 7.62))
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
s.local("RUN_N", (307.34, qn[1]), rot=180)
left(either["3"], "3V3P", "power")
left(either["6"], "TEST_FITTED", "port", length=7.62)
path(either["4"], oe["2"])
path(oe["4"], (383.54, oe["4"][1]))
s.port("OUTPUT_ENABLE_P", (383.54, oe["4"][1]), shape="output")

# ------------------------------------------------------------------------------------------- the least period
s.note("Least gate period (protection gaps design 5.1): the ramp runs on from an accepted rise until it has passed "
       "the period level and the pulse is over; it is then emptied, and no rise is accepted until it is under the "
       "blanking level", (25.4, 279.4))
# the period level: R324 + R325 over R326, with R327 + R328 across it through U318 while no jumper is fitted
VP_Y = 312.42
cmp_p = s.part("upsu:TLV3201", "U317", "TLV3201", (132.08, VP_Y + 2.54), part="tlv3201")
up(cmp_p["VCC"])
down(cmp_p["GND"])
path((71.12, VP_Y), cmp_p["IN+"], dots=[(81.28, VP_Y), (91.44, VP_Y), (101.6, VP_Y), (111.76, VP_Y)])
s.local("V_PERIOD", (111.76, VP_Y), rot=90)
label_down(cmp_p["IN-"], "RAMP", dx=-2.54, length=5.08)
r = R("R324", "5.76k", (81.28, VP_Y - 11.43), "r5k76_01_0603")
r2 = R("R325", "10k", (81.28, VP_Y - 3.81), "r10k_01b_0603")
s.wire(r["2"], r2["1"])
path(r["1"], (81.28, VP_Y - 17.78))
s.local("VREF_P", (81.28, VP_Y - 17.78), rot=90)
r = R("R326", "56k", (91.44, VP_Y + 3.81), "r56k_01b_0603")
down(r["2"])
# 280 pF on the level, as on the on-time's
c = C("C333", "560p", (101.6, VP_Y + 3.81), "c560p_np0_0603")
c2 = C("C334", "560p", (101.6, VP_Y + 11.43), "c560p_np0_0603")
s.wire(c["2"], c2["1"])
down(c2["2"])
r = R("R327", "10k", (71.12, VP_Y + 3.81), "r10k_01b_0603")
r2 = R("R328", "10k", (71.12, VP_Y + 11.43), "r10k_01b_0603")
s.wire(r["2"], r2["1"])
sw_p = s.part("Analog_Switch:TMUX1102DBV", "U318", "TMUX1102", (53.34, VP_Y + 17.78), part="tmux1102")
path(r2["2"], (71.12, sw_p["1"][1]), sw_p["1"])
s.local("V_PERIOD_SW", (71.12, sw_p["1"][1]), rot=270)
left(sw_p["2"], "GNDP", "power", length=5.08)
SEL = sw_p["4"]
path(SEL, (43.18, SEL[1]), (43.18, VP_Y + 27.94), (38.1, VP_Y + 27.94))
s.port("TEST_FITTED", (38.1, VP_Y + 27.94), rot=180, shape="input")
up(sw_p["5"])
down(sw_p["3"])
o = cmp_p["OUT"]
path(o, (165.1, o[1]), dots=[(157.48, o[1])])
s.local("PERIOD_DONE_N", (165.1, o[1]))
tp((157.48, o[1]))
s.note("U317's output is low once the ramp\nhas passed the period level", (124.46, VP_Y + 20.32))
# GATE_RUN = GATE_SRC and RUN_Q and ARMED
LY = 312.42
run_and = s.part("74xGxx:74LVC1G11", "U319", "SN74LVC1G11", (213.36, LY), part="sn74lvc1g11")
up(run_and["5"])
down(run_and["2"])
left(run_and["6"], "GATE_SRC")
left(run_and["1"], "RUN_Q")
left(run_and["3"], "ARMED")


def flop(ref, at):
    """An SN74LVC1G74 with its supply pins wired."""
    u = s.part("74xGxx:74AUC1G74", ref, "SN74LVC1G74", at, part="sn74lvc1g74")
    down(u["GND"])
    return u


def high(u, *pins):
    """The flip-flop's VCC to 3V3P, and PRE-bar with it if it is named."""
    vcc, y = u["VCC"], round(u["VCC"][1] - 2.54, 2)
    if "~{PRE}" in pins:
        path(u["~{PRE}"], (u["~{PRE}"][0], y), (vcc[0], y))
        path(vcc, (vcc[0], round(y - 2.54, 2)), dots=[(vcc[0], y)])
        p3((vcc[0], round(y - 2.54, 2)))
    else:
        up(vcc)


def below(pin, net):
    """The pin's wire down to a local label whose text runs downwards."""
    end = (pin[0], round(pin[1] + 5.08, 2))
    s.wire(pin, end)
    s.local(net, end, rot=270)


# the cycle flip-flop: a rise of GATE_RUN starts a cycle, unless EMPTYING_N holds it clear
cyc = flop("U320", (259.08, LY + 5.08))
high(cyc, "~{PRE}")
left(cyc["D"], "3V3P", "power")
o = run_and["4"]
path(o, (233.68, o[1]), (233.68, cyc["C"][1]), cyc["C"])
s.local("GATE_RUN", (233.68, LY + 5.08))
below(cyc["~{CLR}"], "EMPTYING_N")
s.no_connect(cyc["~{Q}"])
# the on flip-flop: set as a cycle starts, cleared when GATE_RUN falls
on = flop("U322", (309.88, LY + 5.08))
high(on, "~{PRE}")
left(on["D"], "3V3P", "power")
q = cyc["Q"]
path(q, (284.48, q[1]), (284.48, on["C"][1]), on["C"], dots=[(279.4, q[1])])
tp((279.4, q[1]))
s.local("CYCLE", (284.48, LY + 5.08))
below(on["~{CLR}"], "GATE_RUN")
s.no_connect(on["~{Q}"])
q = on["Q"]
path(q, (340.36, q[1]), dots=[(332.74, q[1])])
tp((332.74, q[1]))
s.local("GATE_ON", (340.36, q[1]))
# the cycle ends once the ramp has passed the period level and the pulse is over: CYCLE_END_N = PERIOD_DONE_N or GATE_ON
EY = 375.92
end_or = s.part("74xGxx:74LVC1G0832", "U323", "SN74LVC1G0832", (213.36, EY), part="sn74lvc1g0832")
up(end_or["5"])
down(end_or["2"])
left(end_or["1"], "PERIOD_DONE_N")
left(end_or["3"], "3V3P", "power")
left(end_or["6"], "GATE_ON")
# the emptying latch: set as the cycle ends, cleared once the ramp is under the blanking level
emp = flop("U321", (269.24, EY))
high(emp)
left(emp["C"], "GNDP", "power")
left(emp["D"], "GNDP", "power")
o, pre = end_or["4"], emp["~{PRE}"]
path(o, (241.3, o[1]), (241.3, EY - 17.78), (pre[0], EY - 17.78), pre)
s.local("CYCLE_END_N", (241.3, EY - 17.78))
below(emp["~{CLR}"], "BLANK_DONE")
s.no_connect(emp["Q"])
qn = emp["~{Q}"]
path(qn, (299.72, qn[1]), dots=[(292.1, qn[1])])
tp((292.1, qn[1]))
s.local("EMPTYING_N", (299.72, qn[1]))
s.note("U320, cycle: clocked by GATE_RUN, D high; held clear while the ramp is emptied.\n"
       "U322, on: clocked by CYCLE, D high; cleared by GATE_RUN low, so one pulse for each cycle.\n"
       "U321, emptying: set by CYCLE_END_N low, cleared by BLANK_DONE low; its clock is not used.", (304.8, EY - 10.16))
tp((398.78, gate["4"][1]), rise=-5.08)      # GATE_OK, beside U310: here so that the older test points keep their numbers
# the armed latch: only a rise of the gate signal starts a cycle. Set while GATE_SRC is low, cleared while RUN is low:
# when RUN comes back under a gate signal that is already high, GATE_RUN stays low until that signal has fallen.
# It reads RUN as RUN_I, made on this sheet from the RUN latch's Q-bar: RUN_Q reaches a controller's pin through
# R329, and each LVC pin on such a net counts against an unpowered 3V3P (tests/test_hw_join.py)
AX = 441.96
arm = flop("U325", (AX, EY))
high(arm)
left(arm["C"], "GNDP", "power")
left(arm["D"], "GNDP", "power")
pre = arm["~{PRE}"]
path((AX - 25.4, EY - 17.78), (pre[0], EY - 17.78), pre)
s.local("GATE_SRC", (AX - 25.4, EY - 17.78), rot=180)
below(arm["~{CLR}"], "RUN_I")
s.no_connect(arm["~{Q}"])
q = arm["Q"]
path(q, (AX + 30.48, q[1]), dots=[(AX + 22.86, q[1])])
tp((AX + 22.86, q[1]))
s.local("ARMED", (AX + 30.48, q[1]))
run_i = s.part("74xGxx:74LVC1G04", "U326", "SN74LVC1G04", (AX + 71.12, EY), part="sn74lvc1g04")
up(run_i["5"])
down(run_i["3"])
s.no_connect(run_i["1"])
left(run_i["2"], "RUN_N")
o = run_i["4"]
path(o, (o[0] + 17.78, o[1]), dots=[(o[0] + 10.16, o[1])])
tp((o[0] + 10.16, o[1]))
s.local("RUN_I", (o[0] + 17.78, o[1]))
s.note("U325, armed: set while GATE_SRC is low, cleared while RUN is low; its clock is not used.\n"
       "GATE_RUN needs it, so a rise of RUN under a high gate signal starts nothing.\n"
       "U326: RUN_I is RUN again, from the RUN latch's Q-bar, so that RUN_Q has no more readers.",
       (AX - 25.4, EY + 25.4))
# 3V3P at the least period's parts
caps = [*(f"C{n}" for n in range(325, 333)), "C337", "C338", "C339"]
xs = [370.84 + 10.16 * i for i in range(len(caps))]
Y1, Y2 = 292.1, 307.34
path((363.22, Y1), (xs[-1], Y1), dots=[(x, Y1) for x in xs[:-1]])
path((363.22, Y2), (xs[-1], Y2), dots=[(x, Y2) for x in xs[:-1]])
p3((363.22, Y1), rot=180)
g((363.22, Y2), rot=180)
for x, ref_ in zip(xs, caps):
    c = C(ref_, "100n", (x, 299.72), "c100n_0603")
    path((x, Y1), c["1"])
    path(c["2"], (x, Y2))
s.note("C325 at U317, C326 at U318 and so on to C332 at U324; C337 at U325, C338 at U326; C339 at U327", (363.22, 287.02))
# RUN_CLR_N, beside U327: here so that the older test points keep their numbers
path((RCX, 256.54), (294.64, 256.54))
s.part("Connector:TestPoint", f"TP{next(tps)}", "", (294.64, 256.54))

s.save(ROOT / "hardware" / "channel" / "trips_input.kicad_sch")
