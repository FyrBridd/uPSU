/* SPDX-FileCopyrightText: 2026 The Micro Triple Bench PSU contributors
 * SPDX-License-Identifier: GPL-3.0-or-later */
#include "loopgain.h"

#include <math.h>

#define TWO_PI 6.2831853f

void lg_start(lg_t *lg, float freq_hz, float amplitude, uint32_t settle, uint32_t cycles, float t_s)
{
    float periods = fmaxf(1.0f, roundf(freq_hz * (float)cycles * t_s));
    float step = TWO_PI * periods / (float)cycles;
    *lg = (lg_t){
        .freq_hz = periods / ((float)cycles * t_s), .amplitude = amplitude,
        .rot_re = cosf(step), .rot_im = sinf(step), .ph_re = 1.0f,
        .settle = settle, .cycles = cycles,
    };
}

float lg_inject(lg_t *lg)
{
    return lg->amplitude * lg->ph_im;
}

bool lg_record(lg_t *lg, float duty_ctrl, float duty)
{
    if (lg->n == lg->settle) { /* remove most of the steady value, to keep precision */
        lg->base_ctrl = duty_ctrl;
        lg->base_duty = duty;
    }
    if (lg->n >= lg->settle && lg->n < lg->settle + lg->cycles) {
        lg->ctrl_re += (duty_ctrl - lg->base_ctrl) * lg->ph_re;
        lg->ctrl_im -= (duty_ctrl - lg->base_ctrl) * lg->ph_im;
        lg->duty_re += (duty - lg->base_duty) * lg->ph_re;
        lg->duty_im -= (duty - lg->base_duty) * lg->ph_im;
    }
    float re = lg->ph_re * lg->rot_re - lg->ph_im * lg->rot_im;
    float im = lg->ph_re * lg->rot_im + lg->ph_im * lg->rot_re;
    float fix = 1.5f - 0.5f * (re * re + im * im); /* keeps the phasor at unit length */
    lg->ph_re = re * fix;
    lg->ph_im = im * fix;
    return ++lg->n >= lg->settle + lg->cycles;
}

lg_point_t lg_result(const lg_t *lg)
{
    float den = lg->duty_re * lg->duty_re + lg->duty_im * lg->duty_im;
    float re = -(lg->ctrl_re * lg->duty_re + lg->ctrl_im * lg->duty_im) / den;
    float im = -(lg->ctrl_im * lg->duty_re - lg->ctrl_re * lg->duty_im) / den;
    return (lg_point_t){ lg->freq_hz, hypotf(re, im), atan2f(im, re) * 360.0f / TWO_PI };
}
