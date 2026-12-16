/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Threshold for the adjustable hardware trip on OUT. The primary controller
 * runs this, so a fault in the channel controller cannot move the threshold. */
#ifndef TRIP_H
#define TRIP_H

#include <stdbool.h>

typedef struct {
    bool  fixed;   /* the user chose the threshold; it does not follow the setting */
    float v_fixed;
    float v_now;   /* threshold in use */
} trip_t;

float trip_target(const trip_t *t, float v_set);
/* False if a fixed threshold is below the setting, or less than 0.2 V above it. */
bool  trip_allows(const trip_t *t, float v_set);
/* Call before turning the output on. Something else may be holding the output up,
 * so this does not wait for it to fall. */
float trip_start(trip_t *t, float v_set);
/* Call before raising a setting, and regularly afterwards. Rises at once, but
 * falls only after the output has, so that a lower setting does not trip. */
float trip_update(trip_t *t, float v_set, float v_out);

#endif
