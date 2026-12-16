/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Start-up, setpoint order, current-limit tracking and faults for one channel.
 * Call ch_step every t_s (50 us). It runs on the isolated controller; the trip
 * threshold and the power budget belong to the primary controller. */
#ifndef CHANNEL_H
#define CHANNEL_H

#include <stdbool.h>

typedef enum { CH_OFF, CH_STARTING, CH_ON, CH_FAULT } ch_state_t;

typedef struct {
    float vin, vmid, vout;
    float iout;         /* the minimum-load sink already removed */
    bool  tripped;      /* hardware trip latch */
    bool  vin_fresh;    /* VIN was measured since the last step; it can only be read during a pulse */
} ch_meas_t;

typedef struct {
    float vmid_set, dac_v;
    float dac_i;        /* includes the minimum-load sink */
    bool  gate_enable, bleed, trip_reset;
    ch_state_t state;
} ch_out_t;

typedef struct {
    float headroom_v, t_s;
    float v_set, i_limit, i_available;
    bool  on;
    ch_state_t state;
    float vmid_set, dac_v;
    int   start_steps, low_vin_steps;
} ch_t;

void     ch_init(ch_t *ch, float headroom_v, float t_s);
/* i_available: what the source can supply at v_set. It limits how fast MID rises. */
void     ch_set(ch_t *ch, float v_set, float i_limit, float i_available);
void     ch_enable(ch_t *ch, bool on);
void     ch_clear_fault(ch_t *ch);
ch_out_t ch_step(ch_t *ch, const ch_meas_t *m);

#endif
