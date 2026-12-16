/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
/* Measures loop gain at one frequency by adding a small sine to the duty. */
#ifndef LOOPGAIN_H
#define LOOPGAIN_H

#include <stdbool.h>
#include <stdint.h>

typedef struct { float freq_hz, gain, phase_deg; } lg_point_t;

typedef struct {
    float freq_hz, amplitude;
    float rot_re, rot_im;     /* rotation per cycle */
    float ph_re, ph_im;       /* present phase */
    uint32_t settle, cycles, n;
    float base_ctrl, base_duty;
    float ctrl_re, ctrl_im, duty_re, duty_im;
} lg_t;

/* Measures for `cycles` after `settle` cycles. The frequency is adjusted
 * slightly, so a whole number of periods fits. */
void  lg_start(lg_t *lg, float freq_hz, float amplitude, uint32_t settle, uint32_t cycles, float t_s);
float lg_inject(lg_t *lg);
bool  lg_record(lg_t *lg, float duty_ctrl, float duty);
lg_point_t lg_result(const lg_t *lg); /* loop gain T = -duty_ctrl/duty */

#endif
