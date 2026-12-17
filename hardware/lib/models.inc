* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* ngspice models of the parts on the drawn sheets, for hardware/tools/spice.py.
* Each is named by the start of its part number, and its pins are in the
* order of the part's pin numbers.
*
* Logic and comparators: an output switches between its ground pin and its
* supply pin, through an RC, after the datasheet's typical delay. Its drive fades
* out over the 0.5 V below its least supply voltage, leaving 0 V through 1 MOhm,
* whatever its inputs.

* TLV3201 comparator, push-pull. TI SBOS561C (May 2024), SOT-23-5 and SC70-5 alike.
* Page 3: pins 1 OUT, 2 GND, 3 IN+, 4 IN-, 5 VCC. Page 4: supply 2.7 to 5.5 V.
* Page 5, VCC 5 V: offset 1 mV typical, 3 mV most at 25 C, 4 mV most from -40 to
* 125 C; hysteresis 1.2 mV; 40 uA; delay 42 to 47 ns typical, 50 ns most, 55 ns over
* temperature; rise 2.9 ns, fall 3.7 ns; 175 mV from either rail at 4 mA, so 40 Ohm.
* vos: the output rises when IN+ passes IN- by vos plus half of hyst, and falls at vos
* less half of hyst. tpd: from the input crossing to the middle of the output's edge.
* Not modelled: the input clamp diodes to both supplies (page 4).
.subckt TLV3201 out gnd inp inn vcc vos=1m hyst=1.2m tpd=45n vmin=2.7
* 10^13 Ohm at each input; 40 uA at 5 V
Rinp inp gnd 1e13
Rinn inn gnd 1e13
Rq vcc gnd 125k
* the decision, 0 or 1; hysteresis comes from the state it leads to
Bd d 0 V=0.5+0.5*tanh(1e5*(V(inp,inn)-vos+hyst*(V(st)-0.5)))
* the delay, less the 2 ns the output stage takes
Ad [d] [dd] tlv3201_in
Ao [dd] [st] tlv3201_out
.model tlv3201_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd-2n} fall_delay={tpd-2n})
.model tlv3201_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
* output: 40 Ohm and 30 pF, which with the bridge's 1 ns gives about 3 ns 10% to 90%;
* its drive fades out from vmin to 0.5 V below it
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc out I=max(V(p)*(V(st)*V(vcc,gnd)-V(out,gnd))/40,0)
Bsnk out gnd I=max(V(p)*(V(out,gnd)-V(st)*V(vcc,gnd))/40,0)
Cout out gnd 30p
Roff out gnd 1meg
.ends
