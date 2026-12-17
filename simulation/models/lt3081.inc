* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* LT3081 regulator, DD-Pak, 25 C, fitted to the datasheet. ilim is left open.
* iq is the current that always flows to the output.
* The output acts as 0.2 Ohm behind an ideal follower, with 0.4 us of delay, and
* an integrator (4 us) removes the remaining error. Fitted to the load-step curves.
.subckt lt3081 in out set ilim imon iq=1.1m
* 50 uA reference, which needs some headroom
Bset in set I=50u*min(max((V(in,set)-0.8)/0.2,0),1)
* diodes with 400 Ohm clamp SET to OUT
Ds1 set k1 dclamp
Rs1 k1 out 400
Ds2 out k2 dclamp
Rs2 k2 set 400
.model dclamp d is=1e-12 n=1
* integrator, held between zero and just above full current; 1.5 mV load regulation
Bint 0 x I=1u*V(set,out)/4u+1000u*max(-0.02-V(x),0)*1000-1000u*max(V(x)-0.4,0)*1000
Cx x 0 1u ic=0
Rx x 0 800
* demanded current
Bdem dm 0 V=(V(set,out)+V(x))/0.2
Rdem dm d 1k
Cdem d 0 0.4n
* output current: demand, internal limit (against voltage drop), dropout, quiescent
Bmax lim 0 V=pwl(V(in,out), 0,1.86, 4,1.86, 6,1.83, 12,1.68, 18,1.28, 22,1.0, 24,0.72, 28,0.41, 36,0.44)
Bout in m I=max(min(min(V(d),V(lim)),(V(in,out)-1.208)/0.0147),{iq}*min(max(V(in,out),0),1))
Vm m out 0
* feedthrough: sets the ripple rejection
Cft in out 0.4u
* monitor, 1:5000, valid up to OUT + 0.4 V
Bmon out imon I=i(Vm)/5000*min(max((V(out,imon)+0.5)/0.1,0),1)
Rlim ilim out 1g
.ends
