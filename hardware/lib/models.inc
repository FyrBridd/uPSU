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
* ib: the input bias current, out of each input (negative: into it). Page 5: at most 5 nA from -40 to
* 125 C, of either sign; 0 unless a test sets it.
* Not modelled: the input clamp diodes to both supplies (page 4).
.subckt TLV3201 out gnd inp inn vcc vos=1m hyst=1.2m tpd=45n vmin=2.7 ib=0
* 10^13 Ohm at each input; 40 uA at 5 V
Rinp inp gnd 1e13
Rinn inn gnd 1e13
Iinp inp gnd {ib}
Iinn inn gnd {ib}
Rq vcc gnd 125k
* the decision, 0 or 1; hysteresis comes from the state it leads to
Bd d 0 V=0.5+0.5*tanh(1e5*(V(inp,inn)-vos+hyst*(V(st)-0.5)))
* the delay, less the 2 ns the output stage takes
Ad [d] [dd] tlv3201_in
Ao [dd] [st] tlv3201_out
.model tlv3201_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd-2n} fall_delay={tpd-2n})
.model tlv3201_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
* output: 40 Ohm and 30 pF, which with the bridge's 1 ns gives about 3 ns 10% to 90%;
* its drive fades out from vmin to 0.5 V below it. That fade is an assumption: the datasheet does
* not say what the output does below its 2.7 V least supply.
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc out I=max(V(p)*(V(st)*V(vcc,gnd)-V(out,gnd))/40,0)
Bsnk out gnd I=max(V(p)*(V(out,gnd)-V(st)*V(vcc,gnd))/40,0)
Cout out gnd 30p
Roff out gnd 1meg
.ends

* TMUX1101 analog switch, on while SEL is high. TI SCDS410D (March 2019, revised February 2024).
* Page 3: pins 1 D, 2 S, 3 GND, 4 SEL, 5 VDD. Page 4: VDD 1.08 to 5.5 V; SEL 0 to 5.5 V; S and D from 0 to VDD,
* -0.5 V to VDD + 0.5 V at most. Page 17: SEL takes up to 5.5 V whatever VDD is (fail-safe logic). The 3.3 V table
* (pages 6-7): on-resistance at most 9.5 Ohm to 85 C; off leakage at D or S at most 0.2 nA to 85 C, 0.9 nA to
* 125 C; SEL high above 1.35 V at least, low below 0.8 V at most; CDOFF 10 pF, CSOFF 6 pF; tTRAN 20 ns to 85 C.
* vth: SEL's one threshold, sharp (within 0.5 mV, a digital bridge); a test sets it to 1.35 V or 0.8 V, whichever
* is worse for its case. The switch follows in 1 ns. ileak: current out of S into D while off, of either sign;
* 0 unless a test sets it. The ESD diodes from S and D to VDD and GND are modelled, as with VDD absent they
* carry D's current. Below 1.08 V of VDD the switch is taken as off (an assumption; the datasheet does not cover
* it). Not modelled: the 20 ns tTRAN.
.subckt TMUX1101 d s gnd sel vdd ron=9.5 ileak=0 vth=1.35
Bselr selr 0 V=V(sel,gnd)
Asel [selr] [dsel] tmux_sel
.model tmux_sel adc_bridge(in_low={vth-0.5m} in_high={vth+0.5m})
Asw [dsel] [sw0] tmux_on
.model tmux_on dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bon on 0 V=V(sw0)*min(max((V(vdd,gnd)-0.58)/0.5,0),1)
Bsw s d I=V(s,d)*V(on)/{ron}
Roff s d 1e13
Ileak s d {ileak}
Cd d gnd 10p
Cs s gnd 6p
Ddv d vdd tmux_esd
Dgd gnd d tmux_esd
Dsv s vdd tmux_esd
Dgs gnd s tmux_esd
Rq vdd gnd 5meg
Rsel sel gnd 1e12
.model tmux_esd D(IS=1e-15 N=1)
.ends

* Gate driver: on when IN+ is high, IN- low and VDD above its turn-on, as the logic above.
* UCC27517A, TI SLUSBQ0C (August 2015). Page 4: pins 1 VDD, 2 GND, 3 IN+, 4 IN-, 5 OUT. Page 6: VDD on at
* 3.70-4.65 V and off 0.25 V lower; inputs high above 2.2-2.4 V and low below 1.0-1.2 V (taken here as one
* threshold, 1.7 V); ROH 5 Ohm typical (it is helped by an NMOS at turn-on), ROL 0.5 Ohm. Page 7: 13 ns typical.
* Below its turn-on the output is held low (page 12); here it sinks once VDD passes 1 V.
* Not modelled: the input clamps; the inputs take -6 to 20 V whatever VDD is (page 4).
.subckt UCC27517A vdd gnd inp inn out von=4.2 vth=1.7 tpd=13n roh=5 rol=0.5
Rinp inp gnd 200k
Rinn inn gnd 200k
Rq vdd gnd 50k
Bd d 0 V=(V(inp,gnd) > {vth} && V(inn,gnd) < {vth} && V(vdd,gnd) > {von}) ? 1 : 0
Ad [d] [dd] ucc27517a_in
Ao [dd] [st] ucc27517a_out
.model ucc27517a_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd-2n} fall_delay={tpd-2n})
.model ucc27517a_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max(V(vdd,gnd),0),1)
Bsrc vdd out I=max(V(st)*(V(vdd,gnd)-V(out,gnd))/{roh},0)
Bsnk out gnd I=max(V(p)*(1-V(st))*V(out,gnd)/{rol},0)
Cout out gnd 50p
Roff out gnd 1meg
.ends

* N-channel MOSFETs: a channel that opens smoothly around the threshold, the body diode, and Coss and Ciss
* between their pins. Pins in number order: sources, gate, drains.
* BSC070N10NS5, Infineon Rev 2.3: pins 1-3 S, 4 G, 5-8 D (page 1). Page 4: VGS(th) 2.2-3.8 V; RDS(on) at most
* 7.0 mOhm at VGS 10 V; Ciss 2700 pF and Coss 440 pF at most at 50 V.
.subckt BSC070N10NS5 s1 s2 s3 g d1 d2 d3 d4 rds=7m vth=3.0
Rs2 s2 s1 1u
Rs3 s3 s1 1u
Rd2 d2 d1 1u
Rd3 d3 d1 1u
Rd4 d4 d1 1u
Bch d1 s1 I=V(d1,s1)/{rds}*0.5*(1+tanh(3*(V(g,s1)-{vth}-1)))
Dbody s1 d1 bsc_body
Coss d1 s1 440p
Ciss g s1 2700p
Rgs g s1 1e9
.model bsc_body D(IS=1e-12 N=1 RS=5m TT=30n)
.ends
* BSC093N15NS5, Infineon Rev 2.2: pins as above (page 1). Page 3: VGS(th) 3.0-4.6 V; RDS(on) at most 9.3 mOhm at
* 10 V and 10.5 mOhm at 8 V. Page 4: Ciss 3230 pF and Coss 803 pF at most.
.subckt BSC093N15NS5 s1 s2 s3 g d1 d2 d3 d4 rds=10.5m vth=3.8
Rs2 s2 s1 1u
Rs3 s3 s1 1u
Rd2 d2 d1 1u
Rd3 d3 d1 1u
Rd4 d4 d1 1u
Bch d1 s1 I=V(d1,s1)/{rds}*0.5*(1+tanh(3*(V(g,s1)-{vth}-1)))
Dbody s1 d1 bsc93_body
Coss d1 s1 803p
Ciss g s1 3230p
Rgs g s1 1e9
.model bsc93_body D(IS=1e-12 N=1 RS=5m TT=50n)
.ends
* NTMFS5C628NL, onsemi NTMFS5C628NL/D Rev. 3 (January 2026): pins 1-3 S, 4 G, 5 D (page 1). Page 2: VGS(th)
* 1.2-2.0 V at 135 uA with VGS = VDS, -5.0 mV/K; RDS(on) at most 2.4 mOhm at VGS 10 V and 3.3 mOhm at 4.5 V; Ciss
* 3600 pF, Coss 1700 pF and Crss 28 pF at 25 V; QGD 4.5 nC at 48 V.
* The channel, the same law either way round (the input's ideal diode conducts from source to drain):
* I = K (F(VGS) - F(VGD)), F(v) = Vov(v)^2, Vov(v) = n ln(1 + exp((v - vth - 0.176) / n)), n = 45 mV: it saturates
* at K Vov^2 and fades below the threshold at about 0.1 V a decade. 0.176 V puts 135 uA at VGS = VDS = vth.
* K = 167.5 A/V^2 with 2.02 mOhm in the drain gives 3.3 mOhm at 4.5 V and 2.4 mOhm at 10 V with vth at its most,
* 2.0 V. vth: a test sets the corner's; 1.2 V at least at 25 C, 0.98 V at 70 C (-5 mV/K).
* Gate: Cgd 100 pF (QGD 4.5 nC over 48 V is 94 pF) and Cgs 3500 pF, 3600 pF in all; Cds 1600 pF, Coss 1700 pF.
* Cgd and Cds sit on the outer drain: behind the 2.02 mOhm they made a 3 ps pole that stalled the solver.
.subckt NTMFS5C628NL s1 s2 s3 g d vth=1.6
Rs2 s2 s1 1u
Rs3 s3 s1 1u
Rd d di 2.02m
Bch di s1 I=167.5*(pow((((V(g,s1)-{vth}-0.176)/0.045) > 30 ? 0.045*((V(g,s1)-{vth}-0.176)/0.045) : 0.045*ln(1+exp((V(g,s1)-{vth}-0.176)/0.045))),2)-pow((((V(g,di)-{vth}-0.176)/0.045) > 30 ? 0.045*((V(g,di)-{vth}-0.176)/0.045) : 0.045*ln(1+exp((V(g,di)-{vth}-0.176)/0.045))),2))
Dbody s1 di ntmfs_body
Cds d s1 1600p
Cgs g s1 3500p
Cgd g d 100p
Rgs g s1 1e9
.model ntmfs_body D(IS=1e-12 N=1 RS=5m TT=30n)
.ends

* Diodes, pins 1 K and 2 A.
* SMCJ20A, Littelfuse SMCJ series (revised 11/20/15) page 2: breakdown 22.2-24.5 V at 1 mA, 32.4 V at 46.3 A.
.subckt SMCJ20A k a bv=23.3
D1 a k smcj20a
.model smcj20a D(IS=1e-12 N=1.5 RS=0.2 BV={bv} IBV=1m CJO=1n)
.ends
* ES1D, Vishay 88586 (25-Feb-16) pages 1-2: 200 V, 1 A; 0.92 V at 1 A at most; 15 ns recovery.
.subckt ES1D k a
D1 a k es1d
.model es1d D(IS=1e-9 N=1.7 RS=0.08 TT=15n CJO=10p BV=200)
.ends

* Current resistor on a four-pad land: 1 and 2 are one end, 3 and 4 the other; 1 and 4 carry the current.
* RLP25FEGR010, TA-I RLP (TRLP-250S008F) page 1: 10 mOhm 1%. 1 nH taken for the part and its pads.
.subckt RLP25FEGR010 a1 a2 b1 b2 r=10m l=1n
Ra a2 a1 1u
Rb b1 b2 1u
R1 a1 m {r}
L1 m b2 {l}
.ends

* Solder jumper: open unless closed=1.
.subckt SolderJumper a b closed=0
R1 a b {1e9-closed*(1e9-1m)}
.ends

* T1, the planar flyback transformer (design section 5), pins P1, P2, S1, S2; the dots are at P1 and S1, so
* that while P1 is above P2, S1 is n times that above S2. Linear: the full model, with saturation and the
* winding loss at ringing, is simulation/models/t1.inc, which this follows.
.subckt T1 p1 p2 s1 s2 lm=20u llk=0.4u n=1.6667 rpri=68m rsec=231m
Rpri p1 pr {rpri}
Llk pr x {llk}
Lm x p2 {lm}
Rcore x p2 5k
Esec y s2 x p2 {n}
Rsec ys y {rsec}
Vsec s1 ys 0
Fpri x p2 Vsec {-n}
.ends
