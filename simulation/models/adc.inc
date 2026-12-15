* 12-bit ADC. Tracks while strobe is high (0/1 V) and holds while it is low.
* b0...b11 are digital nodes; full scale is ref volts.
.subckt adc12 in strobe b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11 ref=20
.param lsb={ref/4096}
Bin buf 0 V=min(max(V(in),0),{ref-lsb/2})
Ssh buf held strobe 0 swhold
Chold held 0 1n ic=0
Rhold held 0 1e12
.model swhold sw vt=0.5 vh=0.1 ron=10 roff=1e12
Bc code 0 V=floor(V(held)/{lsb})
B0 a0 0 V=V(code)-2*floor(V(code)/2)
B1 a1 0 V=floor(V(code)/2)-2*floor(V(code)/4)
B2 a2 0 V=floor(V(code)/4)-2*floor(V(code)/8)
B3 a3 0 V=floor(V(code)/8)-2*floor(V(code)/16)
B4 a4 0 V=floor(V(code)/16)-2*floor(V(code)/32)
B5 a5 0 V=floor(V(code)/32)-2*floor(V(code)/64)
B6 a6 0 V=floor(V(code)/64)-2*floor(V(code)/128)
B7 a7 0 V=floor(V(code)/128)-2*floor(V(code)/256)
B8 a8 0 V=floor(V(code)/256)-2*floor(V(code)/512)
B9 a9 0 V=floor(V(code)/512)-2*floor(V(code)/1024)
B10 a10 0 V=floor(V(code)/1024)-2*floor(V(code)/2048)
B11 a11 0 V=floor(V(code)/2048)
Abits [a0 a1 a2 a3 a4 a5 a6 a7 a8 a9 a10 a11] [b0 b1 b2 b3 b4 b5 b6 b7 b8 b9 b10 b11] tobits
.model tobits adc_bridge(in_low=0.4 in_high=0.6)
.ends
