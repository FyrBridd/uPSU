/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Turns the power available from the USB source into a current limit. */
#ifndef BUDGET_H
#define BUDGET_H

typedef struct {
    float source_w;       /* power the source can supply */
    float housekeeping_w; /* power used before any reaches the output */
    float efficiency;     /* flyback efficiency, 0 to 1 */
    float headroom_v;     /* MID above OUT */
    float min_load_a;     /* the linear stage's own load, also taken from MID */
} budget_t;

/* Current limit to apply at v_set: i_request, or less if the source is weak.
 * Returns 0 if nothing can be supplied or any input is not a number. */
float budget_current(const budget_t *b, float v_set, float i_request);

#endif
