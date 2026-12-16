/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Shares the load between two channels in parallel. Both channels sense before
 * their ballast, so they droop and share roughly on their own. This slowly trims
 * the settings to remove the droop and balance the currents. */
#ifndef SHARE_H
#define SHARE_H

#include <stdbool.h>

typedef struct {
    float common;  /* V, added to both settings to remove the droop */
    float balance; /* V, added to channel 2 alone */
} share_t;

void share_init(share_t *s);
/* Call every 10 ms. A PC script can do the same on the prototype. overload: both
 * channels are at their current limit, so the output cannot follow the settings. */
void share_step(share_t *s, float i1, float i2, float v_set, float v_terminal, bool overload,
                float *v1_set, float *v2_set);

#endif
