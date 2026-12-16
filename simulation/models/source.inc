* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* Bench supply or USB port. 30 mOhm up to ilim, then 10 Ohm, so the voltage
* collapses on overload. The diode stops it absorbing current.
.subckt source out gnd v=20 ilim=3
Vs a gnd {v}
Vi a b 0
Bdrop b c V=0.03*i(Vi)+10*max(i(Vi)-{ilim},0)
Dout c out dideal
.model dideal d is=1e-9 n=0.1 rs=1m
.ends
