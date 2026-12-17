/* SPDX-FileCopyrightText: 2026 The μPSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Voltage-mode regulator for MID, the flyback output. Call fb_step once per
 * switching cycle. Gains follow the input voltage, MID and the load. */
#ifndef FLYBACK_H
#define FLYBACK_H

#include <stdbool.h>
#include <stdint.h>

typedef struct {
    float lp_h;       /* T1 primary inductance */
    float n_sp;       /* T1 turns, secondary over primary */
    float c_f;        /* MID capacitance */
    float esr_ohm;    /* MID capacitor resistance */
    float r_sec_ohm;  /* secondary winding, rectifier and wiring */
    float t_s;        /* switching period */
    float duty_max;
    float t_on_min_s; /* shorter pulses are skipped */
    float v_lsb;      /* one ADC step, referred to MID */
} fb_cfg_t;

typedef struct {
    float vin, vmid, iload;
    bool  vin_fresh; /* VIN was measured in this cycle; otherwise it is the last reading */
} fb_meas_t;

typedef struct {
    float duty_ctrl; /* the regulator's output, before any test signal */
    float duty;      /* duty to apply; 0 means skip this cycle */
    float sr_on_s;   /* rectifier on-time, starting when the gate turns off */
} fb_out_t;

typedef struct {
    fb_cfg_t cfg;
    float integral, filt1, filt2; /* duty; error after one and two poles, V */
    float ki, kp, kd;             /* duty per V.s, per V, per V/s */
    float last_set;               /* V */
    float i_max, vin_min;         /* see fb_limits */
    float vin_filt, vin_slow;     /* V, over about 2 cycles and 10000 */
    float vin_cut;                /* duty taken off to hold VIN up */
    uint32_t vin_age;             /* cycles since VIN was measured */
    bool continuous;
    uint32_t cycle;
} fb_t;

void     fb_init(fb_t *fb, const fb_cfg_t *cfg);
void     fb_reset(fb_t *fb, float vmid);
/* Keeps the demand within what the source can give. i_max is the current that it
 * can supply at MID. The duty is also cut to stop VIN falling suddenly, by more than
 * 5% of its recent average, or at all below vin_min. A vin_min of 0 turns that off.
 * The average is used so that a low source, or a long cable, does not cut the power.
 * fb_init sets no limits. */
void     fb_limits(fb_t *fb, float i_max, float vin_min);
fb_out_t fb_step(fb_t *fb, const fb_meas_t *m, float vmid_set, float inject);

#endif
