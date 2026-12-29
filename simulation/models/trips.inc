* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Hardware protection between the controller and the power stage. It needs no
* firmware. Signals are 0/1 V, referred to com; ipri is 1 V/A, referred to gndp.
*
* Latched until reset rises: MID above 35 V, OUT above 33 V, OUT above thr. These stop
*   both drives and raise kill, which pulls the regulator's SET pin to com.
* Each cycle: the gate stops at 9 A, or after 4.6 us. The 9 A is ignored for the first tblank
*   of the gate, because the current resistor's inductance adds a spike at turn-on. tblank's default is the drawn
*   sheet's least, the one a spike passes most easily; tests/test_power_stage.py keeps it. The rectifier stops when its
*   current reaches zero, or after 4.9 us, and never overlaps the gate.
* A rise of the gate's request sooner than tperiod after the last accepted rise is dropped whole: no gate until the
*   request has fallen and risen again. The rectifier does not know of it: it is on the other side of the barrier.
*   tperiod's default is the middle of the drawn sheet's range (tests/hw_common.py, LEAST_PERIOD).
* vmid, ipk and ton are the MID trip, the peak trip and the on-time limit; the test jumper makes the last two 13 A and
*   10 us.
.subckt trips mid out com ipri gndp vsw thr gate_in sr_in reset gate_out sr_out kill tripped tblank=158n
+ tperiod=4.44u vmid=35 ipk=9 ton=4.6u
* the threshold arrives as PWM and is filtered, so it decays if the signal stops
Rth thr thf 10k
Cth thf com 100n
* latched comparators, each with a 0.3 us input filter; they switch at 0.5 V
Bc1 r1 0 V=min(max(V(mid,com)-(vmid-0.5),0),1)
Bc2 r2 0 V=min(max(V(out,com)-32.5,0),1)
Bc3 r3 0 V=min(max(5*V(out,thf)+0.5,0),1)
Rc1 r1 c1 1k
Cc1 c1 0 300p
Rc2 r2 c2 1k
Cc2 c2 0 300p
Rc3 r3 c3 1k
Cc3 c3 0 300p
* peak current, with a 30 ns filter; blanked until tg (1 V/us) passes tblank and the 30 ns gate delay
Bip r4 0 V=V(tg)>(tblank+30n)*1meg ? min(max(V(ipri,gndp)-(ipk-0.5),0),1) : 0
Rip r4 c4 1k
Cip c4 0 30p
* timers: 1 V/us while the drive is high
Btg 0 tg I=V(gate_in,com)>0.5 ? (V(tg)<20 ? 1m : 0) : -0.1*V(tg)
Ctg tg 0 1n
Bts 0 ts I=V(sr_in,com)>0.5 ? (V(ts)<9 ? 1m : 0) : -0.1*V(ts)
Cts ts 0 1n
Bg c5 0 V=min(max(V(tg)-(ton*1meg-0.5),0),1)
Bs c6 0 V=min(max(V(ts)-4.4,0),1)
* rectifier current at zero: its drain (winding end) rises to -2 mV, 0.2 us after turn-on
Bz c7 0 V=V(ts)>0.2 ? min(max(200*(V(vsw,com)+V(mid,com)+2m)+0.5,0),1) : 0
Bg8 c8 0 V=V(gate_in,com)
Bs9 c9 0 V=V(sr_in,com)
* reset acts for about 7 us after its rising edge, so the firmware cannot hold the trips off
Rrs reset rsl 10k
Crs rsl com 1n
Br10 c10 0 V=V(reset,rsl)
Acmp [c1 c2 c3 c4 c5 c6 c7 c8 c9 c10] [dmid dout dthr dpk dgt dst dzc dg ds dr] cmp
.model cmp adc_bridge(in_low=0.45 in_high=0.55 rise_delay=1n fall_delay=1n)
* trip latch
Aany [dmid dout dthr] dany dor500
* a fault that is present wins over reset
Anf dany ndany dinv
Arst [dr ndany] drst dand
Alow dlow dlo
Atrip dlow dlow dlow dany drst dtrip ntripx dlatch
Anntrip dtrip ntrip dinv
* peak-current and zero-current latches, cleared when the drive goes low
Ang dg ndg dinv
Aps [dpk dg] dps dand
Apk dlow dlow dlow dps ndg dpkl npkx dlatch
Annpk dpkl npk dinv
Ans ds nds dinv
Azs [dzc ds] dzs dand
Azc dlow dlow dlow dzs nds dzcl nzcx dlatch
Annzc dzcl nzc dinv
Angt dgt ngt dinv
Anst dst nst dinv
* the least gate period. acc follows ready while the request is low and holds while it is high, so it adds no delay to
* the gate. An accepted rise sets busy; busy's own copy, tperiod later, clears it. The copy is 3 ns short, for the
* logic's own delays and because the solver places the request's edges within about a nanosecond, so that a rise at
* tperiod itself is always accepted. One more than 3 ns sooner never is
Arq dg nrq dinvf
Arl ready nrq dlow dlow acc nacc dacc
Asa [dg acc] start dstart
Aln busy late dperiod
Alp late latep dpulse
Alq latep nlatep dinvf
Acl [late nlatep] over dandf
Ahi dhi dhigh
Aby dhi start dlow over busy ready dbusy
* outputs: the gate is delayed 30 ns so that the rectifier is always off first
Ag [dg acc ntrip npk ngt] dgo dgate
Ango dgo ngo dinv
As [ds ntrip nzc nst ndg ngo] dso dsync
Aout [dgo dso dtrip] [ago aso atr] dac
Eg gate_out com ago 0 1
Es sr_out com aso 0 1
Ek kill com atr 0 1
Et tripped com atr 0 1
.model dor500 d_or(rise_delay=500n fall_delay=500n)
.model dand d_and(rise_delay=2n fall_delay=2n)
.model dgate d_and(rise_delay=30n fall_delay=30n)
.model dsync d_and(rise_delay=30n fall_delay=2n)
.model dinv d_inverter(rise_delay=2n fall_delay=2n)
.model dlatch d_srlatch(sr_delay=2n enable_delay=2n set_delay=2n reset_delay=2n ic=0 rise_delay=2n fall_delay=2n)
.model dinvf d_inverter(rise_delay=10p fall_delay=10p)
.model dandf d_and(rise_delay=10p fall_delay=10p)
.model dstart d_and(rise_delay=0.2n fall_delay=0.2n)
.model dperiod d_buffer(rise_delay={tperiod-3n} fall_delay={tperiod-3n})
.model dpulse d_buffer(rise_delay=0.1n fall_delay=0.1n)
.model dacc d_dlatch(data_delay=10p enable_delay=10p set_delay=10p reset_delay=10p ic=0 rise_delay=10p fall_delay=10p)
.model dbusy d_dff(clk_delay=10p set_delay=10p reset_delay=10p ic=0 rise_delay=10p fall_delay=10p)
.model dhigh d_pullup(load=0)
.model dlo d_pulldown(load=0)
.model dac dac_bridge(out_low=0 out_high=1 t_rise=10n t_fall=10n)
.ends
