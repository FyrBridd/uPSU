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
.subckt TMUX1101 d s gnd sel vdd ron=9.5 ileak=0 vth=1.35 tt=1n
Bselr selr 0 V=V(sel,gnd)
Asel [selr] [dsel] tmux_sel
.model tmux_sel adc_bridge(in_low={vth-0.5m} in_high={vth+0.5m} rise_delay={tt} fall_delay={tt})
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
* Page 12: IN+ has 230 kOhm to GND (200 kOhm here) and IN- 200 kOhm to VDD, rpu, both typical, no limits given.
* Not modelled: the input clamps; the inputs take -6 to 20 V whatever VDD is (page 4).
.subckt UCC27517A vdd gnd inp inn out von=4.2 vth=1.7 tpd=13n roh=5 rol=0.5 rpu=200k
Rinp inp gnd 200k
Rinn vdd inn {rpu}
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
* at K Vov^2 and fades below the threshold at about 52 mV a decade (n ln 10 / 2, as Vov is squared). 0.176 V puts
* 135 uA at VGS = VDS = vth.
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

* Solder jumper: open unless closed=1. A bridged one (sj_bridged) is the same model: it must be given closed=1.
.subckt SolderJumper a b closed=0
R1 a b {1e9-closed*(1e9-1m)}
.ends

* T1, the planar flyback transformer (design section 5), pins P1, P2, S1, S2; the dots are at P1 and S1, so
* that while P1 is above P2, S1 is n times that above S2. Linear: the full model, with saturation and the
* winding loss at ringing, is simulation/models/t1.inc, which this follows.
.subckt T1 p1 p2 s1 s2 lm=20u llk=0.43u n=1.6667 rpri=68m rsec=231m
Rpri p1 pr {rpri}
Llk pr x {llk}
Lm x p2 {lm}
Rcore x p2 5k
Esec y s2 x p2 {n}
Rsec ys y {rsec}
Vsec s1 ys 0
Fpri x p2 Vsec {-n}
.ends

* TMUX1102 analog switch, on while SEL is low: the TMUX1101 above with SEL inverted. TI SCDS410D (March 2019,
* revised February 2024) page 3: pins 1 D, 2 S, 3 GND, 4 SEL, 5 VDD; page 19, Table 8-2: SEL 0 on, 1 off. The 3.3 V
* table (page 7): SEL high above 1.35 V, low below 0.8 V; SEL leakage at most 0.05 uA; tTRAN at most 20 ns to 85 C,
* 22 ns to 125 C; charge injection -1.5 pC. ron, ileak and vth as for TMUX1101. tt: the delay from SEL crossing to
* the switch following, 1 ns unless a test sets the 22 ns tTRAN.
.subckt TMUX1102 d s gnd sel vdd ron=9.5 ileak=0 vth=1.35 tt=1n
Bselr selr 0 V=V(sel,gnd)
Asel [selr] [dsel] tmux2_sel
.model tmux2_sel adc_bridge(in_low={vth-0.5m} in_high={vth+0.5m} rise_delay={tt} fall_delay={tt})
Asw [dsel] [sw0] tmux2_on
.model tmux2_on dac_bridge(out_low=1 out_high=0 t_rise=1n t_fall=1n)
Bon on 0 V=V(sw0)*min(max((V(vdd,gnd)-0.58)/0.5,0),1)
Bsw s d I=V(s,d)*V(on)/{ron}
Roff s d 1e13
Ileak s d {ileak}
Cd d gnd 10p
Cs s gnd 6p
Ddv d vdd tmux2_esd
Dgd gnd d tmux2_esd
Dsv s vdd tmux2_esd
Dgs gnd s tmux2_esd
Rq vdd gnd 5meg
Rsel sel gnd 1e12
.model tmux2_esd D(IS=1e-15 N=1)
.ends

* REF3425, 2.5 V reference. TI SBAS804G (REF34xx). Page 4: pins 1 GND_F, 2 GND_S, 3 EN, 4 IN, 5 OUT_S, 6 OUT_F.
* Page 6: 2.5 V +-0.05% at 25 C, at most 6 ppm/C; load regulation 30 ppm/mA; stable with 0.1-10 uF. Page 7: dropout
* at most 100 mV at no load; IQ at most 95 uA; on with EN above 1.6 V. vref: the output, which a test sets to a
* corner. The output is vref above GND_S, follows IN less vdo below its setting and is 0 with EN low; its current
* returns through GND_F. Page 19: the sense pins are high-impedance lines that carry very little current; GND_S
* takes 1 MOhm to GND_F here, as the datasheet gives no figure. Not modelled: the 2.5 ms start (page 6), noise,
* and OUT_S's own path (joined to OUT_F at the part by 1 mOhm).
.subckt REF3425 gndf gnds en in outs outf vref=2.5 vdo=0.1
Rq in gndf 35k
Ren en gndf 1e9
Rgs gnds gndf 1meg
Bo o gndf V=V(gnds,gndf)+min({vref},max(V(in,gnds)-{vdo},0))*(0.5+0.5*tanh(50*(V(en,gndf)-1.4)))
Ro o outf 0.1
Rs outs outf 1m
.ends

* TPS3809K33 supervisor, push-pull RESET low. TI SLVS228D (August 1999, revised December 2020). Page 3: pins 1 GND,
* 2 RESET, 3 VDD. Page 5: falling threshold 2.87-2.99 V (2.93 typical), hysteresis 40 mV; RESET low (at most 0.2 V)
* from VDD 1.1 V. Page 6: 25 uA at most; td 120-280 ms (200 typical) after VDD rises above the threshold; RESET
* falls within 10 us of VDD falling below it (tPHL), for dips of 10 us or more. Power-up reset is given for VDD rising
* no faster than 15 us/V. vit, td and tf: a test sets the corner. Below 1.1 V RESET is taken as low: its drive
* fades out from 1.1 V to 0.6 V, leaving 0 V through 1 MOhm.
.subckt TPS3809 gnd rst vdd vit=2.93 hys=40m td=200m tf=10u vmin=1.1
Rq vdd gnd 200k
* above the threshold, with hysteresis from the state it leads to
Bok ok 0 V=0.5+0.5*tanh(1e3*(V(vdd,gnd)-{vit}-{hys}*(0.5-V(okd))))
Aok [ok] [dok] tps3809_cmp
.model tps3809_cmp adc_bridge(in_low=0.45 in_high=0.55 rise_delay=1n fall_delay={tf})
Aokd [dok] [okd] tps3809_dac
.model tps3809_dac dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
* the delay: 1 V/s while above the threshold, back to 0 within microseconds below it
Bt 0 t I=V(okd) > 0.5 ? 1u : -V(t)*1
Ct t 0 1u
Rt t 0 1e12
Bh h 0 V=V(okd)*(0.5+0.5*tanh(1e4*(V(t)-{td})))
Ah [h] [dh] tps3809_cmp2
.model tps3809_cmp2 adc_bridge(in_low=0.45 in_high=0.55 rise_delay=1n fall_delay=1n)
Ast [dh] [st] tps3809_dac
Bp p 0 V=min(max((V(vdd,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vdd rst I=max(V(p)*(V(st)*V(vdd,gnd)-V(rst,gnd))/100,0)
Bsnk rst gnd I=max(V(p)*(V(rst,gnd)-V(st)*V(vdd,gnd))/100,0)
Crst rst gnd 5p
Roff rst gnd 1meg
.ends

* Logic, TI SN74LVC1G and SN74LVC3G parts. Every input switches at half the supply, sharply (an assumption inside the
* datasheets' limits: high above 2 V and low below 0.8 V at 3-3.6 V); the SN74LVC3G17's inputs have hysteresis.
* tpd: from the input crossing to the middle of the output's edge, which a test sets to the datasheet's least or
* most at 3.3 V; the default is between. Each output: 25 Ohm to either rail (VOH at least 2.4 V at -24 mA,
* SCES794G page 5), 5 pF, its drive fading out from vmin = 1.65 V, the least supply, to 1.15 V. Inputs take up to
* 6.5 V with VCC at 0 and pass at most 10 uA (Ioff): not modelled, as the clamps of the other parts are not.
* Each subcircuit's pins are in the order of the part's pin numbers.
*
* SN74LVC1G74, TI SCES794G (October 2009, revised September 2021). Page 4: pins 1 CLK, 2 D, 3 Q-bar, 4 GND, 5 Q,
* 6 CLR-bar, 7 PRE-bar, 8 VCC. Page 7, 3.3 V, -40 to 125 C: CLK to Q 2.2-7.9 ns, to Q-bar 2.6-8.2 ns; PRE or CLR to
* Q or Q-bar 1.7-7.9 ns. Page 10, Table 8-1: PRE low sets, CLR low clears, both low give Q and Q-bar both high; a
* rising CLK takes D. q0: the state it starts in, which a test sets to 1 to start it set.
* Below vmin the inputs do nothing: the state is kept, CLR and PRE do not act and CLK is taken as low, so that a
* clock already high when VCC reaches vmin counts as a rising edge. Nothing in the datasheet says what the state is
* after power-up, so a test must allow for either.
.subckt SN74LVC1G74 clk d qn gnd q clrn pren vcc tpd=4n vmin=1.65 q0=0
Rclk clk gnd 1e12
Rd d gnd 1e12
Rclr clrn gnd 1e12
Rpre pren gnd 1e12
Rq vcc gnd 1meg
Bpg pg 0 V=0.5+0.5*tanh(100*(V(vcc,gnd)-{vmin}))
Bclk iclk 0 V=V(pg)*(0.5+0.5*tanh(100*(V(clk,gnd)-0.5*V(vcc,gnd))))
Bd id 0 V=0.5+0.5*tanh(100*(V(d,gnd)-0.5*V(vcc,gnd)))
Bclr iclr 0 V=1-V(pg)*(0.5-0.5*tanh(100*(V(clrn,gnd)-0.5*V(vcc,gnd))))
Bpre ipre 0 V=1-V(pg)*(0.5-0.5*tanh(100*(V(pren,gnd)-0.5*V(vcc,gnd))))
Ain [iclk id iclr ipre] [dclk dd dclr dpre] lvc74_in
.model lvc74_in adc_bridge(in_low=0.45 in_high=0.55)
* PRE sets only while CLR is high; CLR clears; both low force both outputs high
Aset [~dpre dclr] dset lvc74_and
Aboth [~dpre ~dclr] dboth lvc74_and
Aff dd dclk dset ~dclr dq dqn lvc74_ff
Aq [dq dboth] dqo lvc74_or
Aqn [dqn dboth] dqno lvc74_or
.model lvc74_and d_and(rise_delay=1p fall_delay=1p)
.model lvc74_or d_or(rise_delay=1p fall_delay=1p)
.model lvc74_ff d_dff(clk_delay={tpd} set_delay={tpd} reset_delay={tpd} ic={q0} rise_delay=1p fall_delay=1p)
Aout [dqo dqno] [sq sqn] lvc74_out
.model lvc74_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsq vcc q I=max(V(p)*(V(sq)*V(vcc,gnd)-V(q,gnd))/25,0)
Bkq q gnd I=max(V(p)*(V(q,gnd)-V(sq)*V(vcc,gnd))/25,0)
Bsn vcc qn I=max(V(p)*(V(sqn)*V(vcc,gnd)-V(qn,gnd))/25,0)
Bkn qn gnd I=max(V(p)*(V(qn,gnd)-V(sqn)*V(vcc,gnd))/25,0)
Cq q gnd 5p
Cqn qn gnd 5p
Roq q gnd 1meg
Roqn qn gnd 1meg
.ends

* SN74LVC1G04 inverter, TI SCES214AF. Page 3: pins 1 NC, 2 A, 3 GND, 4 Y, 5 VCC. Page 7, 3.3 V: 0.7-3.3 ns.
.subckt SN74LVC1G04 nc a gnd y vcc tpd=2n vmin=1.65
Rnc nc gnd 1e12
Ra a gnd 1e12
Rq vcc gnd 1meg
Ba ia 0 V=0.5+0.5*tanh(100*(V(a,gnd)-0.5*V(vcc,gnd)))
Ain [ia] [da] lvc04_in
.model lvc04_in adc_bridge(in_low=0.45 in_high=0.55)
Ag da dy lvc04_inv
.model lvc04_inv d_inverter(rise_delay={tpd} fall_delay={tpd})
Aout [dy] [st] lvc04_out
.model lvc04_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc y I=max(V(p)*(V(st)*V(vcc,gnd)-V(y,gnd))/25,0)
Bsnk y gnd I=max(V(p)*(V(y,gnd)-V(st)*V(vcc,gnd))/25,0)
Cy y gnd 5p
Roff y gnd 1meg
.ends

* SN74LVC1G02 two-input NOR, TI SCES213Y (April 1999, revised August 2026). Page 3: pins (DBV and DCK) 1 A, 2 B,
* 3 GND, 4 Y, 5 VCC.
.subckt SN74LVC1G02 a b gnd y vcc tpd=2.5n vmin=1.65
Ra a gnd 1e12
Rb b gnd 1e12
Rq vcc gnd 1meg
Ba ia 0 V=0.5+0.5*tanh(100*(V(a,gnd)-0.5*V(vcc,gnd)))
Bb ib 0 V=0.5+0.5*tanh(100*(V(b,gnd)-0.5*V(vcc,gnd)))
Ain [ia ib] [da db] lvc02_in
.model lvc02_in adc_bridge(in_low=0.45 in_high=0.55)
Ag [da db] dy lvc02_nor
.model lvc02_nor d_nor(rise_delay={tpd} fall_delay={tpd})
Aout [dy] [st] lvc02_out
.model lvc02_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc y I=max(V(p)*(V(st)*V(vcc,gnd)-V(y,gnd))/25,0)
Bsnk y gnd I=max(V(p)*(V(y,gnd)-V(st)*V(vcc,gnd))/25,0)
Cy y gnd 5p
Roff y gnd 1meg
.ends

* SN74LVC1G11 three-input AND, TI SCES487J (September 2003, revised November 2026). Page 3: pins 1 A, 2 GND, 3 B,
* 4 Y, 5 VCC, 6 C. Page 6, 3.3 V, CL 15 pF, -40 to 85 C: 1.2-4.1 ns; 30-50 pF to 125 C: 1.3-6.2 ns.
.subckt SN74LVC1G11 a gnd b y vcc c tpd=3n vmin=1.65
Ra a gnd 1e12
Rb b gnd 1e12
Rc c gnd 1e12
Rq vcc gnd 1meg
Ba ia 0 V=0.5+0.5*tanh(100*(V(a,gnd)-0.5*V(vcc,gnd)))
Bb ib 0 V=0.5+0.5*tanh(100*(V(b,gnd)-0.5*V(vcc,gnd)))
Bc ic 0 V=0.5+0.5*tanh(100*(V(c,gnd)-0.5*V(vcc,gnd)))
Ain [ia ib ic] [da db dc] lvc11_in
.model lvc11_in adc_bridge(in_low=0.45 in_high=0.55)
Ag [da db dc] dy lvc11_and
.model lvc11_and d_and(rise_delay={tpd} fall_delay={tpd})
Aout [dy] [st] lvc11_out
.model lvc11_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc y I=max(V(p)*(V(st)*V(vcc,gnd)-V(y,gnd))/25,0)
Bsnk y gnd I=max(V(p)*(V(y,gnd)-V(st)*V(vcc,gnd))/25,0)
Cy y gnd 5p
Roff y gnd 1meg
.ends

* SN74LVC1G0832 AND-OR, Y = A.B + C, TI SCES606E (September 2004, revised November 2026). Page 3: pins 1 A, 2 GND,
* 3 B, 4 Y, 5 VCC, 6 C; function table: C high or A and B high give Y high. 3.3 V: 1.7-5 ns. Its inputs have about
* 250 mV of hysteresis, not modelled.
.subckt SN74LVC1G0832 a gnd b y vcc c tpd=3n vmin=1.65
Ra a gnd 1e12
Rb b gnd 1e12
Rc c gnd 1e12
Rq vcc gnd 1meg
Ba ia 0 V=0.5+0.5*tanh(100*(V(a,gnd)-0.5*V(vcc,gnd)))
Bb ib 0 V=0.5+0.5*tanh(100*(V(b,gnd)-0.5*V(vcc,gnd)))
Bc ic 0 V=0.5+0.5*tanh(100*(V(c,gnd)-0.5*V(vcc,gnd)))
Ain [ia ib ic] [da db dc] lvc0832_in
.model lvc0832_in adc_bridge(in_low=0.45 in_high=0.55)
Aab [da db] dab lvc0832_and
.model lvc0832_and d_and(rise_delay=1p fall_delay=1p)
Ag [dab dc] dy lvc0832_or
.model lvc0832_or d_or(rise_delay={tpd} fall_delay={tpd})
Aout [dy] [st] lvc0832_out
.model lvc0832_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc y I=max(V(p)*(V(st)*V(vcc,gnd)-V(y,gnd))/25,0)
Bsnk y gnd I=max(V(p)*(V(y,gnd)-V(st)*V(vcc,gnd))/25,0)
Cy y gnd 5p
Roff y gnd 1meg
.ends

* SN74LVC3G17 triple Schmitt buffer, TI SCES470F (August 2003, revised August 2015). Page 3: pins (DCU) 1 1A, 2 3Y,
* 3 2A, 4 GND, 5 2Y, 6 3A, 7 1Y, 8 VCC. Page 5, VCC 3 V: rising threshold 1.5-1.87 V, falling 0.84-1.14 V, taken here
* as 0.56 and 0.33 of VCC. Page 6, 3.3 V: 1.2-5.4 ns.
.subckt SN74LVC3G17 a1 y3 a2 gnd y2 a3 y1 vcc tpd=3n vmin=1.65 vtp=0.56 vtn=0.33
Ra1 a1 gnd 1e12
Ra2 a2 gnd 1e12
Ra3 a3 gnd 1e12
Rq vcc gnd 1meg
B1 i1 0 V=0.5+0.5*tanh(100*(V(a1,gnd)-({vtn}+({vtp}-{vtn})*(1-V(s1)))*V(vcc,gnd)))
B2 i2 0 V=0.5+0.5*tanh(100*(V(a2,gnd)-({vtn}+({vtp}-{vtn})*(1-V(s2)))*V(vcc,gnd)))
B3 i3 0 V=0.5+0.5*tanh(100*(V(a3,gnd)-({vtn}+({vtp}-{vtn})*(1-V(s3)))*V(vcc,gnd)))
Ain [i1 i2 i3] [d1 d2 d3] lvc3g17_in
.model lvc3g17_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd-1n} fall_delay={tpd-1n})
Aout [d1 d2 d3] [s1 s2 s3] lvc3g17_out
.model lvc3g17_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc1 vcc y1 I=max(V(p)*(V(s1)*V(vcc,gnd)-V(y1,gnd))/25,0)
Bsnk1 y1 gnd I=max(V(p)*(V(y1,gnd)-V(s1)*V(vcc,gnd))/25,0)
Bsrc2 vcc y2 I=max(V(p)*(V(s2)*V(vcc,gnd)-V(y2,gnd))/25,0)
Bsnk2 y2 gnd I=max(V(p)*(V(y2,gnd)-V(s2)*V(vcc,gnd))/25,0)
Bsrc3 vcc y3 I=max(V(p)*(V(s3)*V(vcc,gnd)-V(y3,gnd))/25,0)
Bsnk3 y3 gnd I=max(V(p)*(V(y3,gnd)-V(s3)*V(vcc,gnd))/25,0)
Cy1 y1 gnd 5p
Cy2 y2 gnd 5p
Cy3 y3 gnd 5p
Roff1 y1 gnd 1meg
Roff2 y2 gnd 1meg
Roff3 y3 gnd 1meg
.ends

* ISO7762F six-channel digital isolator, default low. TI SLLSER1H. Page 5: pins 1 VCC1, 2 INA, 3 INB, 4 INC, 5 IND,
* 6 OUTE, 7 OUTF, 8 GND1, 9 GND2, 10 INF, 11 INE, 12 OUTD, 13 OUTC, 14 OUTB, 15 OUTA, 16 VCC2: A-D from side 1 to
* side 2, E and F back. Page 7: supply 2.25-5.5 V; UVLO rising 2-2.25 V, falling 1.7-1.8 V; inputs high above 0.7
* VCCI, low below 0.3 VCCI (taken as one threshold at half). Page 20: 6-17 ns (11 typical); the default level within
* 0.3 us of VCCI falling below 1.7 V. Page 29, Table 7-2: VCCI unpowered, or an input open (1.5 MOhm pull-down),
* gives the default, low; VCCO unpowered gives an undetermined output. Here VCCI below uvlo gives low, and an output
* fades out from 2.25 V to 1.75 V of VCCO, leaving 0 V through 1 MOhm: its pull-down decides. Output 50 Ohm (VOH at
* least VCCO - 0.3 V at -2 mA at 3.3 V, page 15). Not modelled: the input's 985 Ohm and clamp to VCCI, by which a
* driven input can weakly power an unpowered VCCI (page 29, note 2), and the supply currents.
.subckt ISO7762F vcc1 ina inb inc ind oute outf gnd1 gnd2 inf ine outd outc outb outa vcc2 tpd=11n uvlo=2.0
+ vmin=2.25
Rina ina gnd1 1.5meg
Rinb inb gnd1 1.5meg
Rinc inc gnd1 1.5meg
Rind ind gnd1 1.5meg
Rine ine gnd2 1.5meg
Rinf inf gnd2 1.5meg
Rq1 vcc1 gnd1 1meg
Rq2 vcc2 gnd2 1meg
Bpw1 pw1 0 V=0.5+0.5*tanh(100*(V(vcc1,gnd1)-{uvlo}))
Bpw2 pw2 0 V=0.5+0.5*tanh(100*(V(vcc2,gnd2)-{uvlo}))
Ba ia 0 V=V(pw1)*(0.5+0.5*tanh(100*(V(ina,gnd1)-0.5*V(vcc1,gnd1))))
Bb ib 0 V=V(pw1)*(0.5+0.5*tanh(100*(V(inb,gnd1)-0.5*V(vcc1,gnd1))))
Bc ic 0 V=V(pw1)*(0.5+0.5*tanh(100*(V(inc,gnd1)-0.5*V(vcc1,gnd1))))
Bd id 0 V=V(pw1)*(0.5+0.5*tanh(100*(V(ind,gnd1)-0.5*V(vcc1,gnd1))))
Be ie 0 V=V(pw2)*(0.5+0.5*tanh(100*(V(ine,gnd2)-0.5*V(vcc2,gnd2))))
Bf if 0 V=V(pw2)*(0.5+0.5*tanh(100*(V(inf,gnd2)-0.5*V(vcc2,gnd2))))
Ain [ia ib ic id ie if] [da db dc dd de df] iso7762_in
.model iso7762_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd-1n} fall_delay={tpd-1n})
Aout [da db dc dd de df] [sa sb sc sd se sf] iso7762_out
.model iso7762_out dac_bridge(out_low=0 out_high=1 t_rise=1n t_fall=1n)
Bp1 p1 0 V=min(max((V(vcc1,gnd1)-{vmin}+0.5)/0.5,0),1)
Bp2 p2 0 V=min(max((V(vcc2,gnd2)-{vmin}+0.5)/0.5,0),1)
Bsa vcc2 outa I=max(V(p2)*(V(sa)*V(vcc2,gnd2)-V(outa,gnd2))/50,0)
Bka outa gnd2 I=max(V(p2)*(V(outa,gnd2)-V(sa)*V(vcc2,gnd2))/50,0)
Bsb vcc2 outb I=max(V(p2)*(V(sb)*V(vcc2,gnd2)-V(outb,gnd2))/50,0)
Bkb outb gnd2 I=max(V(p2)*(V(outb,gnd2)-V(sb)*V(vcc2,gnd2))/50,0)
Bsc vcc2 outc I=max(V(p2)*(V(sc)*V(vcc2,gnd2)-V(outc,gnd2))/50,0)
Bkc outc gnd2 I=max(V(p2)*(V(outc,gnd2)-V(sc)*V(vcc2,gnd2))/50,0)
Bsd vcc2 outd I=max(V(p2)*(V(sd)*V(vcc2,gnd2)-V(outd,gnd2))/50,0)
Bkd outd gnd2 I=max(V(p2)*(V(outd,gnd2)-V(sd)*V(vcc2,gnd2))/50,0)
Bse vcc1 oute I=max(V(p1)*(V(se)*V(vcc1,gnd1)-V(oute,gnd1))/50,0)
Bke oute gnd1 I=max(V(p1)*(V(oute,gnd1)-V(se)*V(vcc1,gnd1))/50,0)
Bsf vcc1 outf I=max(V(p1)*(V(sf)*V(vcc1,gnd1)-V(outf,gnd1))/50,0)
Bkf outf gnd1 I=max(V(p1)*(V(outf,gnd1)-V(sf)*V(vcc1,gnd1))/50,0)
Coa outa gnd2 5p
Cob outb gnd2 5p
Coc outc gnd2 5p
Cod outd gnd2 5p
Coe oute gnd1 5p
Cof outf gnd1 5p
Rofa outa gnd2 1meg
Rofb outb gnd2 1meg
Rofc outc gnd2 1meg
Rofd outd gnd2 1meg
Rofe oute gnd1 1meg
Roff outf gnd1 1meg
.ends

* LM2901AV quad comparator, open collector. TI SLCS142F (LM2901-Q1 family, May 2021). Page 3: SOIC-14 pins 1 1OUT,
* 2 2OUT, 3 VCC, 4 2IN-, 5 2IN+, 6 1IN-, 7 1IN+, 8 3IN-, 9 3IN+, 10 4IN-, 11 4IN+, 12 GND, 13 4OUT, 14 3OUT.
* Page 6, A suffix: offset 2 mV at 25 C, 4 mV from -40 to 125 C (at 0 V common mode; no CMRR figure); input offset
* current 200 nA and bias current 500 nA at most, out of the inputs; common mode 0 to VCC - 2 V; VOL 400 mV at
* 4 mA; 2.5 mA for all four at most; response 1.3 us typical at 5 mV overdrive, 0.3 us for a large step, no maximum.
* Each output sinks through 100 Ohm (400 mV at 4 mA) while its IN- is above IN+ plus vos, and is open otherwise.
* vos1-vos4: each comparator's offset; ib: the bias current out of each input; ios: the IN+ input's extra current
* out (the offset current, of either sign). tpd: from the input crossing to the output's edge. Outside the common
* mode range (both inputs above VCC - 2 V) or below 2 V of supply the output is taken as open, which is the side
* the trips would rather not rely on. Not modelled: input clamps (page 6 note 4: either input may go to 30 V).
.subckt LM2901AV out1 out2 vcc in2n in2p in1n in1p in3n in3p in4n in4p gnd out4 out3 vos1=1m vos2=1m vos3=1m
+ vos4=1m ib=25n ios=0 tpd=1.3u vmin=2
Rq vcc gnd 10k
Ip1 gnd in1p {ib+ios}
In1 gnd in1n {ib}
Ip2 gnd in2p {ib+ios}
In2 gnd in2n {ib}
Ip3 gnd in3p {ib+ios}
In3 gnd in3n {ib}
Ip4 gnd in4p {ib+ios}
In4 gnd in4n {ib}
Rp1 in1p gnd 1e12
Rn1 in1n gnd 1e12
Rp2 in2p gnd 1e12
Rn2 in2n gnd 1e12
Rp3 in3p gnd 1e12
Rn3 in3n gnd 1e12
Rp4 in4p gnd 1e12
Rn4 in4n gnd 1e12
* 1 when the output sinks
Bpw pw 0 V=0.5+0.5*tanh(20*(V(vcc,gnd)-{vmin}))
Bs1 s1 0 V=V(pw)*(0.5+0.5*tanh(1e4*(V(in1n,in1p)-{vos1})))*(0.5+0.5*tanh(20*(V(vcc,gnd)-2-min(V(in1n,gnd),V(in1p,gnd)))))
Bs2 s2 0 V=V(pw)*(0.5+0.5*tanh(1e4*(V(in2n,in2p)-{vos2})))*(0.5+0.5*tanh(20*(V(vcc,gnd)-2-min(V(in2n,gnd),V(in2p,gnd)))))
Bs3 s3 0 V=V(pw)*(0.5+0.5*tanh(1e4*(V(in3n,in3p)-{vos3})))*(0.5+0.5*tanh(20*(V(vcc,gnd)-2-min(V(in3n,gnd),V(in3p,gnd)))))
Bs4 s4 0 V=V(pw)*(0.5+0.5*tanh(1e4*(V(in4n,in4p)-{vos4})))*(0.5+0.5*tanh(20*(V(vcc,gnd)-2-min(V(in4n,gnd),V(in4p,gnd)))))
Ain [s1 s2 s3 s4] [d1 d2 d3 d4] lm2901_in
.model lm2901_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd} fall_delay={tpd})
Aout [d1 d2 d3 d4] [k1 k2 k3 k4] lm2901_out
.model lm2901_out dac_bridge(out_low=0 out_high=1 t_rise=20n t_fall=20n)
Bk1 out1 gnd I=V(k1)*max(V(out1,gnd),0)/100
Bk2 out2 gnd I=V(k2)*max(V(out2,gnd),0)/100
Bk3 out3 gnd I=V(k3)*max(V(out3,gnd),0)/100
Bk4 out4 gnd I=V(k4)*max(V(out4,gnd),0)/100
Co1 out1 gnd 5p
Co2 out2 gnd 5p
Co3 out3 gnd 5p
Co4 out4 gnd 5p
Ro1 out1 gnd 1e9
Ro2 out2 gnd 1e9
Ro3 out3 gnd 1e9
Ro4 out4 gnd 1e9
.ends

* TLV3501 comparator, push-pull, with shutdown. TI SBOS321E (April 2016). Page 3: pins 1 -IN, 2 V-, 3 +IN, 4 V+,
* 5 OUT, 6 SHDN. Page 5: offset 6.5 mV at most at 25 C (5 uV/C typical), hysteresis 6 mV typical, bias 10 pA,
* common mode (V-) - 0.2 V to (V+) + 0.2 V, 30 mV from the rails at 1 mA (30 Ohm), 5 mA at most; enabled while SHDN
* is more than 1.7 V below V+, off within 0.9 V of it. Page 6: delay 4.5 ns typical, 6.4 ns most at 20 mV overdrive,
* 12 ns over temperature at 5 mV. vos, hyst and tpd as for the TLV3201. Not modelled: the input clamp diodes to
* both supplies (page 4), so that a test sees the voltage the parts outside it leave at the inputs.
.subckt TLV3501 inn vneg inp vpos out shdn vos=1m hyst=6m tpd=4.5n vmin=2.2
Rinp inp vneg 1e13
Rinn inn vneg 1e13
Rsh shdn vneg 1e12
Rq vpos vneg 1k
Bd d 0 V=0.5+0.5*tanh(1e5*(V(inp,inn)-vos+hyst*(V(st)-0.5)))
Ad [d] [dd] tlv3501_in
Ao [dd] [st] tlv3501_out
.model tlv3501_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tpd-1n} fall_delay={tpd-1n})
.model tlv3501_out dac_bridge(out_low=0 out_high=1 t_rise=0.5n t_fall=0.5n)
Bp p 0 V=min(max((V(vpos,vneg)-{vmin}+0.5)/0.5,0),1)*(0.5-0.5*tanh(20*(V(shdn,vneg)-V(vpos,vneg)+1.3)))
Bsrc vpos out I=max(V(p)*(V(st)*V(vpos,vneg)-V(out,vneg))/30,0)
Bsnk out vneg I=max(V(p)*(V(out,vneg)-V(st)*V(vpos,vneg))/30,0)
Cout out vneg 5p
Roff out vneg 1meg
.ends

* Small N-channel MOSFETs, SOT-23: pins 1 G, 2 S, 3 D. The channel carries the datasheet's threshold current at
* VGS = VDS = vth, falls by e for each 100 mV below it (subthreshold, about 230 mV a decade) and reaches rds about
* 1 V above it; the gate is taken against the lower of drain and source, as the parts are symmetric. Its current
* grows with VDS, which in saturation overstates it: a source follower sits higher than the real part's. ileak
* flows from drain to source while off. Coss and Ciss at their most.
* BSS131, Infineon Rev 2.6: 240 V; page 2: VGS(th) 0.8-1.8 V; ID(off) 0.01 uA at 240 V and 25 C, 5 uA at 150 C;
* RDS(on) 20 Ohm at most at VGS 4.5 V; page 3: Ciss 77 pF, Coss 10 pF, Crss 4.2 pF at most. VGS(th) is
* given at 56 uA: 8e-4 of VDS / rds at VDS = 1.4 V.
.subckt BSS131 g s d vth=1.4 rds=20 ileak=0
Bch d s I=V(d,s)/{rds}*8e-4*exp(min((max(V(g,s),V(g,d))-{vth})/0.1,40))/(1+8e-4*exp(min((max(V(g,s),V(g,d))-{vth})/0.1,40)))
Ilk d s {ileak}
Dbody s d bss131_body
Cgd g d 4.2p
Cgs g s 73p
Cds d s 6p
Rgs g s 1e9
.model bss131_body D(IS=1e-12 N=1 RS=1 TT=40n)
.ends
* BSS138LT1G, onsemi BSS138LT1/D Rev 8: 50 V; page 2: VGS(th) 0.5-1.5 V; IDSS 0.5 uA at 50 V and 25 C, 5 uA at
* 150 C; rDS(on) 10 Ohm at most at VGS 2.75 V; Ciss 50 pF, Coss 25 pF, Crss 5 pF at most. VGS(th) is
* given at 1 mA: 1e-2 of VDS / rds at VDS = 1 V.
.subckt BSS138 g s d vth=1.0 rds=10 ileak=0
Bch d s I=V(d,s)/{rds}*1e-2*exp(min((max(V(g,s),V(g,d))-{vth})/0.1,40))/(1+1e-2*exp(min((max(V(g,s),V(g,d))-{vth})/0.1,40)))
Ilk d s {ileak}
Dbody s d bss138_body
Cgd g d 5p
Cgs g s 45p
Cds d s 20p
Rgs g s 1e9
.model bss138_body D(IS=1e-12 N=1 RS=1 TT=20n)
.ends

* BAT54SLT1G, two Schottky diodes in series, onsemi BAT54SLT1/D Rev 15: pins 1 anode, 2 cathode, 3 the cathode of
* the first and anode of the second (page 1). Page 2, each, 25 C, at most: 0.24 V at 0.1 mA, 0.32 V at 1 mA, 0.40 V
* at 10 mA, which IS 0.1 uA and N 1.352 meet exactly; 10 pF at 1 V; 2 uA at 25 V.
.subckt BAT54S a k ka
D1 a ka bat54s
D2 ka k bat54s
.model bat54s D(IS=1e-7 N=1.352 RS=1 CJO=15p VJ=0.5 M=0.5 BV=30 IBV=10u)
.ends
* BZT52C10 Zener diode, Diodes DS18004 Rev 38-2: pins 1 K, 2 A. Page 2: 9.4-10.6 V at 5 mA, 20 Ohm; 0.2 uA at 7 V.
* bv: the corner's breakdown.
.subckt BZT52C10 k a bv=10
D1 a k bzt52c10
.model bzt52c10 D(IS=1e-12 N=1 RS=20 BV={bv} IBV=5m NBV=3 CJO=50p)
.ends

* ------------------------------------------------------------------ the linear sheet (Task 14)
* LT3081ER, Linear Technology 3081fc. Page 2: DD-Pak pins 1 ILIM, 2 SET, 3 IMON, 4 OUT, 5 TEMP, 6 IN, 7 NC; the
* tab is OUT. The regulator is lt3081 in simulation/models/lt3081.inc, which the circuit must include. TEMP sources
* 1 uA/°C (pages 4 and 10), here tj in °C, from IN. NC has no internal connection (page 10).
.subckt LT3081ER ilim set imon out temp in nc iq=1.1m tj=25
Xr in out set ilim imon lt3081 iq={iq}
Itemp in temp {tj*1u}
Rnc nc out 1e9
.ends
* LTC2057HVIS8, Linear Technology 2057f. Page 2: S8 pins 1 SD, 2 -IN, 3 +IN, 4 V-, 5 NC, 6 OUT, 7 V+, 8 SDCOM. The
* amplifier is ltc2057hv in simulation/models/ltc2057.inc. SD and SDCOM left floating keep it on (page 22). iq: its
* supply current, 1.73 mA at most to 85 °C (page 6), taken up only while the supply is there.
* Not modelled: the input clamps to the rails (inputs V- - 0.3 V to V+ + 0.3 V, 10 mA at most, page 2).
.subckt LTC2057HVIS8 sd inn inp vn nc out vp sdcom iq=1.73m
Xa inp inn vp vn out ltc2057hv
Bq vp vn I={iq}*min(max(V(vp,vn)/4.75,0),1)
Rsd sd sdcom 1e9
Rsdc sdcom vn 1e9
Rnc nc vn 1e9
.ends
* BSP129H6327, Infineon BSP129 Rev 1.42. Page 1: pins 1 G, 2 D, 3 S, 4 D (tab). Page 2: depletion mode,
* VGS(th) -2.1 to -1.0 V; 20 Ohm at most at VGS 0. As the fail-safe load in simulation/models/linear.inc: square
* law, 6 Ohm at VGS 0 whatever vt, smoothed so that it draws nothing below the threshold.
.subckt BSP129 g d s d2 vt=-1.4
Rd d d2 1m
* the overdrive is written out in the channel's current, not held on a node: a node there made the matrix singular
Bch d s I=1/(48*abs({vt}))*(V(g,s)-({vt})+sqrt((V(g,s)-({vt}))**2+4e-4))**2
+ *tanh(4*V(d,s)/(V(g,s)-({vt})+sqrt((V(g,s)-({vt}))**2+4e-4)))
.ends
* BCP56,115, Nexperia BCP56 series Rev 11. Page 2: pins 1 B, 2 C, 3 E, 4 C (tab). Page 6: hFE at least 63 at 5 mA
* (taken as 100); VBE 0.65 V at 8 mA.
.subckt BCP56 b c e c2
Rc c c2 1m
Q1 c b e bcp56q
.model bcp56q npn is=1e-13 bf=100 br=5 vaf=100 cjc=10p cje=50p tf=1n
.ends
* BC857B,215, Nexperia BC856/BC857/BC858 Rev 9. Page 2: pins 1 B, 2 E, 3 C. Page 5: hFE 220-475 at 2 mA; taken as
* the clamp PNP of simulation/models/linear.inc.
.subckt BC857B b e c
Q1 c b e bc857q
.model bc857q pnp is=2e-14 bf=250 br=5
.ends
* 1N4148WS, CJ BAV16WS/1N4148WS: pin 1 K (band), 2 A. Page 1: 0.715 V at 1 mA, 0.855 V at 10 mA, at most. As
* the signal diode of simulation/models/linear.inc (0.69 V at 10 mA).
.subckt 1N4148WS k a
D1 a k d1n4148ws
.model d1n4148ws d is=2.5n n=1.75 rs=0.6 cjo=4p tt=4n bv=100
.ends
* BAS116,215, Nexperia BAS116, 5 August 2020: pin 1 A, 2 not connected, 3 K. Page 3: 0.9 V at 1 mA, 1.0 V at 10 mA,
* 1.1 V at 50 mA, at most, 25 °C, which the model follows; 2 pF typical; trr 3 us at most. Its leakage is not modelled.
.subckt BAS116 a nc k
D1 a k dbas116
.model dbas116 d is=1p n=1.68 rs=0.6 cjo=2p tt=3u bv=85
Rnc nc 0 1e12
.ends
* BAT46WJ,115, Nexperia BAT46WJ: pin 1 K, 2 A (page 1). Page 4: 315 mV typical, 350 mV at most at 10 mA, 25 °C;
* 0.7 uA typical at 50 V. As the Schottky of simulation/models/linear.inc (0.30 V at 10 mA).
.subckt BAT46WJ k a
D1 a k dbat46wj
.model dbat46wj d is=200n n=1.05 rs=1 cjo=10p bv=100
.ends
* PMEG6020ER,115, Nexperia, 1 January 2023: pin 1 K, 2 A (page 1). Page 4: 460 mV typical, 530 mV at most at 2 A.
* As the reverse diode of simulation/models/linear.inc (0.51 V at 2 A).
.subckt PMEG6020ER k a
D1 a k dpmeg6020er
.model dpmeg6020er d is=1u n=1.2 rs=30m cjo=150p bv=60
.ends
* BSS138BK,215, Nexperia BSS138BK Rev 1. Page 2: pins 1 G, 2 S, 3 D. VGS(th) 0.48-1.6 V at 25 °C; rDS(on) 6.5 Ohm
* at most at VGS 2.5 V, 25 °C, about twice that at 150 °C (page 6). As BSS138 above.
.subckt BSS138BK g s d vth=1.0 rds=6.5 ileak=0
Bch d s I=V(d,s)/{rds}*1e-2*exp(min((max(V(g,s),V(g,d))-{vth})/0.1,40))/(1+1e-2*exp(min((max(V(g,s),V(g,d))-{vth})/0.1,40)))
Ilk d s {ileak}
Dbody s d bss138bk_body
Cgd g d 5p
Cgs g s 25p
Cds d s 10p
Rgs g s 1e9
.model bss138bk_body D(IS=1e-12 N=1 RS=1 TT=20n)
.ends
* TMUX7219DGKR, TI SCDS407F. Page 3: pins 1 D, 2 S1, 3 GND, 4 VDD, 5 EN, 6 SEL, 7 VSS, 8 S2. Page 30: EN low opens
* both; SEL low joins S1 to D, high S2; EN has 4 MOhm to VDD and SEL 4 MOhm to GND, and an unused EN is tied to
* VDD. Page 10: logic high above 1.3 V, low below 0.8 V, against GND (one threshold here, vth); IDD 75 uA at most.
* Page 5: VDD 4.5 V at least; below 4 V the switch is taken as open (an assumption). ron: not given below 12 V;
* 10 Ohm here, against the 8.5 kOhm of the dividers it joins. The ESD diodes from S and D to VDD and VSS are
* modelled, as with VDD absent they carry the dividers' current.
.subckt TMUX7219 d s1 gnd vdd en sel vss s2 ron=10 vth=1.05
Ren vdd en 4meg
Rsel sel gnd 4meg
Rq vdd vss 600k
* each condition a smooth step (tanh, over tens of mV), not a hard one, so that the solver finds its way through
Bs1 s1 d I=V(s1,d)/{ron}*(1+tanh((V(vdd,vss)-4)/0.05))*(1+tanh((V(en,gnd)-{vth})/0.02))
+ *(1+tanh(({vth}-V(sel,gnd))/0.02))/8
Bs2 s2 d I=V(s2,d)/{ron}*(1+tanh((V(vdd,vss)-4)/0.05))*(1+tanh((V(en,gnd)-{vth})/0.02))
+ *(1+tanh((V(sel,gnd)-{vth})/0.02))/8
Roff1 s1 d 1e13
Roff2 s2 d 1e13
Ddv d vdd tmux7219_esd
Dvd vss d tmux7219_esd
D1v s1 vdd tmux7219_esd
Dv1 vss s1 tmux7219_esd
D2v s2 vdd tmux7219_esd
Dv2 vss s2 tmux7219_esd
.model tmux7219_esd D(IS=1e-15 N=1)
.ends
* RLP25FEGR050, TA-I RLP (TRLP-250S008F) page 1: 50 mOhm 1%; pins as RLP25FEGR010 above.
.subckt RLP25FEGR050 a1 a2 b1 b2 r=50m l=1n
Ra a2 a1 1u
Rb b1 b2 1u
R1 a1 m {r}
L1 m b2 {l}
.ends

* ------------------------------------------------------------------ the MID watcher
* ATL431LIB shunt reference, 0.5% grade. TI SLVSDU6D (November 2019). Page 3, SOT-23 (DBZ): pins 1 CATHODE, 2 REF,
* 3 ANODE. Page 4: cathode 2.5 to 36 V, 37 V at most; 0.08 to 15 mA, 18 mA at most.
* Page 5, every limit at 25 C and 1 mA unless it says otherwise:
* vref: 2.487 to 2.512 V, cathode tied to REF. Over -40 to 125 C it spans 27 mV at most (10 mV typical): 2.460 and
* 2.539 V are the ends that follow.
* iref: current into REF, 0.4 uA at most; it spans 0.3 uA at most over -40 to 125 C, so 0.7 uA at most.
* Page 15 says it can be as high as 4 uA: a level that must hold takes that.
* dv10, dv36: how far the reference falls for each volt on the cathode, from vref to 10 V and from 10 to 36 V: 2.7 and
* 2 mV/V at most. No least value is given: 0 is the other end. Page 6 plots it over temperature, typical only.
* imin: the least cathode current that regulates, 80 uA at most. zka: 0.65 Ohm at most, 1 to 15 mA.
* fu is TYPICAL, read off a plot (page 7, Figure 7: 10 mA into 232 Ohm, 25 C): the frequency at which the voltage gain
* is 1. The datasheet gives no limit for any speed. The cathode current changes at 2 pi fu / 232 Ohm for each volt
* between REF and the reference. The part is slower at small currents: page 15, Figure 24, takes about 60 us to pull a
* 10 kOhm load from 5 to 2 V with REF at 2.5 V, a few us with 1 kOhm. This model does not show that: a test that
* rests on the speed adds its own labelled allowance.
* Below the reference the cathode draws up to imin, as page 6, Figure 4 has it with REF tied to the cathode (typical);
* that it does so at any cathode voltage is an assumption. So are the 40 mA where the current stops rising, and the
* fade from 2.2 to 2.0 V on the cathode (page 15: about 2 V when driven hard).
* Not modelled: the off-state current, 1 uA at most at 36 V; temperature; breakdown above 37 V.
.subckt ATL431LIB k ref a vref=2.5 iref=0.2u dv10=1.4m dv36=1m imin=65u zka=0.3 fu=2.9meg
Biref ref a I={iref}*min(max(V(ref,a),0),1)
* the reference at this cathode voltage
Bv v 0 V={vref}-{dv10}*min(max(V(k,a)-{vref},0),10-{vref})-{dv36}*max(V(k,a)-10,0)
* the current it settles at, in mA: 1 mA at the reference, 1/zka for each volt above
Bt t 0 V=min(max(1+1e3*(V(ref,a)-V(v))/{zka},{imin*1e3}*(min(max((V(ref,a)-1.2)/1.3,0),1))^2),40)
Rt t x 1k
Ct x 0 {232/(2*3.14159265*fu*zka)/1k}
Bk k a I=1e-3*V(x)*min(max((V(k,a)-2.0)/0.2,0),1)
Roff k a 1e9
Dk a k atl431_sub
.model atl431_sub D(IS=1e-14 N=1 RS=5)
.ends
* TLP2361 optocoupler, push-pull logic output, low while the LED is lit. Toshiba TLP2361 Rev 5.0 (2015-11-02). Page 2:
* pins 1 anode, 3 cathode, 4 GND, 5 VO, 6 VCC; there is no pin 2. Page 3: LED 10 mA at most, 5 V at most in reverse;
* supply 2.7 to 5.5 V, 6 V at most. Pages 4 and 5, over -40 to 125 C and 2.7 to 5.5 V unless they say otherwise:
* ith: the LED current that turns the output low, 0.5 mA typical, 1.6 mA at most (1.3 mA to 105 C). No least value is
* given; the output is high with 0.8 V across the LED, at most. The hysteresis is not given: none here.
* vf: 1.35 to 1.65 V at 2 mA and 25 C, less 2.0 mV/K (typical). The slope and its 3 Ohm are fitted to page 7,
* Figure 12.2.1 (typical).
* tphl, tplh: 80 ns at most, each, with 0 to 2 mA and 2 to 0 mA in the LED, edges of 5 ns, 15 pF; no least value. The
* limits are for those edges: page 3 asks for LED edges under 0.5 us. The LED's 20 pF (typical) adds about 18 ns to tphl
* here when 2 mA lights it from 0 V (tests/test_hw_watcher.py holds it).
* vol: at 3.2 mA out of a load, 0.4 V at most. dvoh: how far below VCC the output is at 3.2 mA into a load: 1.0 V at
* most at 3.3 V (VOH 2.3 V at least). icc: 1.0 mA at most.
* From VCC under 2.7 V its drive fades out over 0.5 V, as the logic at the top of this file (an assumption).
* Cio, 0.8 pF typical, joins the two sides, half from each LED pin. Not modelled: what a common-mode step does to the
* output (20 kV/us at least at 25 C, page 5); the LED's breakdown.
.subckt TLP2361 an ca gnd vo vcc ith=0.5m vf=1.5 tphl=49n tplh=39n vol=0.12 dvoh=0.15 icc=0.65m vmin=2.7
Dled an s tlp2361_led
Vs s ca 0
Cled an ca 20p
Rled an ca 1e9
.model tlp2361_led D(IS={2m*exp(-(vf-6m)/(1.3*0.025865))} N=1.3 RS=3)
* the decision, 1 while the LED is lit
Bd d 0 V=0.5+0.5*tanh(1e6*(I(Vs)-{ith}))
Ad [d] [dd] tlp2361_in
Ao [dd] [st] tlp2361_out
* the delays, less the 1 ns the output stage takes
.model tlp2361_in adc_bridge(in_low=0.45 in_high=0.55 rise_delay={tphl-1n} fall_delay={tplh-1n})
.model tlp2361_out dac_bridge(out_low=1 out_high=0 t_rise=1n t_fall=1n)
Bp p 0 V=min(max((V(vcc,gnd)-{vmin}+0.5)/0.5,0),1)
Bsrc vcc vo I=max(V(p)*(V(st)*V(vcc,gnd)-V(vo,gnd))*3.2m/{dvoh},0)
Bsnk vo gnd I=max(V(p)*(V(vo,gnd)-V(st)*V(vcc,gnd))*3.2m/{vol},0)
Bq vcc gnd I={icc}*V(p)
Cout vo gnd 5p
Roff vo gnd 1meg
Cio1 an gnd 0.4p
Cio2 ca gnd 0.4p
.ends
