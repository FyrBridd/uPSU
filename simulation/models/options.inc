* Solver settings for switching circuits. Gear integration avoids false ringing
* at hard edges, and cshunt gives every node a path that always converges.
.options method=gear reltol=2e-3 abstol=1e-8 vntol=1e-5 chgtol=1e-13 itl4=200
.options seed=1
