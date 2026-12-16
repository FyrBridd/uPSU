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
    float t_s;        /* switching period */
    float duty_max;
    float t_on_min_s; /* shorter pulses are skipped */
    float v_lsb;      /* one ADC step, referred to MID */
} fb_cfg_t;

typedef struct { float vin, vmid, iload; } fb_meas_t;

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
    bool continuous;
    uint32_t cycle;
} fb_t;

void     fb_init(fb_t *fb, const fb_cfg_t *cfg);
void     fb_reset(fb_t *fb, float vmid);
fb_out_t fb_step(fb_t *fb, const fb_meas_t *m, float vmid_set, float inject);

#endif
