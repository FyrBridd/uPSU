* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
* SPDX-License-Identifier: GPL-3.0-or-later
* LTC2057HV zero-drift amplifier: 1.5 MHz, 0.45 V/us, output within the rails.
.subckt ltc2057hv inp inn vp vn out
Bg 0 x I=max(min(9.42m*V(inp,inn),0.45m),-0.45m)-10m*max(V(x)-V(vp),0)+10m*max(V(vn)-V(x),0)
Cx x 0 1n
Rx x 0 100meg
Bo o 0 V=min(max(V(x),V(vn)),V(vp))
Ro o out 100
.ends
