* SPDX-FileCopyrightText: 2026 The μPSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Planar transformer T1. Values in microhenries and amps, except Llk, Rpri, Rsec and Cw.
* V(phi) is the primary flux linkage in volt-microseconds, so the core current
* is phi/Lm until Isat, and then rises through Lsat.
* On-time: V(s1,s2) = n * V(p1,p2).
* Llk, seen from the primary: the drawn copper at the worst board tolerance, modelled in the 2026-12-24 study (module
* design, section 8). A modelled figure: T1 is still to be measured, on the first board.
.subckt t1 p1 p2 s1 s2 Lm=20 Isat=10 Lsat=2 Llk=0.43u n=1.6667 Rpri=68m Rsec=231m Cw=66p
* winding resistances are in series with each winding
Rpri p1 pr {Rpri}
Llk pr x {Llk} ic=0
* winding loss at the 14 MHz ringing frequency; the ringing lasts about 5 cycles
Rlk pr x 150
Bint 0 phi I=V(x,p2)
Cphi phi 0 1u ic=0
Rphi phi 0 1e9
.param knee={Lm*Isat}
Bmag x p2 I=(abs(V(phi)) < {knee}) ? (V(phi)/{Lm}) : (sgn(V(phi))*({Isat}+(abs(V(phi))-{knee})/{Lsat}))
* Cw is a placeholder for the winding self-capacitance
Cw x p2 {Cw}
Rcore x p2 5k
Esec y s2 x p2 {n}
Rsec ys y {Rsec}
Vsec s1 ys 0
Fpri x p2 Vsec {-n}
.ends
