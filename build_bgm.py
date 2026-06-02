#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
build_bgm.py
============
Procedural Hard-Techno x Euphoric BGM generator.

Spec (from brief):
  - 155 BPM, F minor, 62 bars (~96 s)
  - Structure: Intro8 / Build8 / FakeDrop2 / Drop1 16 / Break8 / Drop2 16 / Outro4
  - Hooks D1 / D4 / D2 played on a 7-voice supersaw "screech" lead (melody preserved)
  - Drums / bass / FX / pads are all SYNTHESISED from scratch (no external samples)
  - Kick / bass / lead -> mono centre ; pads / FX / reverb -> stereo
  - Sidechain pump on bass+pad triggered by the 4-on-the-floor kick
  - Mastered hot for TikTok/Reels (heavy saturation + brickwall limiter)

Output: bgm_final.wav (44.1k / 16bit stereo). MP3 is encoded separately by build.sh.

Everything here is original synthesis => no licensing restrictions (CC0-equivalent).
"""

import numpy as np
import wave
from scipy import signal

SR   = 44100
BPM  = 155
BEAT = 60.0 / BPM          # 0.387096 s
BAR  = 4 * BEAT            # 1.548387 s
TOTAL_BARS = 62
TAIL = 3.0                 # reverb tail seconds
N = int(TOTAL_BARS * BAR * SR) + int(TAIL * SR)

rng = np.random.default_rng(20260602)

# ---------------------------------------------------------------- note helpers
MIDI = {
    'F1':29,'F2':41,'Ab2':44,'C3':48,'Eb3':51,'F3':53,'Ab3':56,'C4':60,'Eb4':63,
    'F4':65,'Ab4':68,'Bb4':70,'C5':72,'Eb5':75,'F5':77,
}
def hz(name): return 440.0 * 2.0 ** ((MIDI[name] - 69) / 12.0)

# ----------------------------------------------------------------- dsp helpers
def t_of(n): return np.arange(n) / SR

def lp(x, fc, order=4):
    sos = signal.butter(order, min(fc/(SR/2), 0.999), btype='low', output='sos')
    return signal.sosfilt(sos, x)

def hp(x, fc, order=4):
    sos = signal.butter(order, max(fc/(SR/2), 1e-4), btype='high', output='sos')
    return signal.sosfilt(sos, x)

def bp(x, f1, f2, order=4):
    sos = signal.butter(order, [max(f1/(SR/2),1e-4), min(f2/(SR/2),0.999)],
                        btype='band', output='sos')
    return signal.sosfilt(sos, x)

def adsr(n, a=0.005, d=0.05, s=0.8, r=0.06):
    ai, di, ri = int(a*SR), int(d*SR), int(r*SR)
    env = np.full(n, s, dtype=np.float64)
    ai = min(ai, n)
    if ai > 0: env[:ai] = np.linspace(0, 1, ai)
    de = min(ai+di, n)
    if de > ai: env[ai:de] = np.linspace(1, s, de-ai)
    rs = max(n-ri, de)
    if rs < n: env[rs:] = np.linspace(env[rs], 0, n-rs)
    return env

def saw(freq, n, phase=0.0):
    return 2.0 * ((freq * np.arange(n)/SR + phase) % 1.0) - 1.0

# ----------------------------------------------------------------- instruments
def lead_note(freq, dur, gain=1.0, screech=False, voices=7, detune=18.0):
    """7-voice supersaw, slight drive + lowpass. Screech => brighter & dirtier."""
    n = int(dur*SR) + int(0.05*SR)
    sig = np.zeros(n)
    for k in range(voices):
        d = (k-(voices-1)/2)/((voices-1)/2) * detune        # -detune..+detune cents
        fk = freq * 2.0**(d/1200.0)
        sig += saw(fk, n, rng.random())
    sig /= voices
    sig += 0.25 * saw(freq*0.5, n, rng.random())            # sub octave body
    sig *= adsr(n, a=0.004, d=0.06, s=0.82, r=0.05)
    cutoff = 7200 if screech else 4600
    sig = lp(sig, cutoff, order=3)
    drive = 6.5 if screech else 2.6
    sig = np.tanh(sig*drive)
    if screech:                                             # add bite
        sig = sig + 0.35*bp(sig, 2500, 6000)
    return sig * gain

def kick(dur=0.40):
    n = int(dur*SR); t = t_of(n)
    f = 48 + (165-48)*np.exp(-t*42)                         # pitch drop 165->48 Hz
    body = np.sin(2*np.pi*np.cumsum(f)/SR)
    body *= np.exp(-t*7.5)
    click = rng.standard_normal(n)*np.exp(-t*430)*0.55
    sig = np.tanh((body + click)*3.2)*0.95
    sig = hp(sig, 28)
    return sig

def rumble(dur, note='F1', gain=0.9):
    n = int(dur*SR); t = t_of(n)
    f = hz(note)
    sig = (np.sin(2*np.pi*f*t) + 0.5*np.sin(2*np.pi*2*f*t)
           + 0.28*np.sin(2*np.pi*3*f*t))
    sig = np.tanh(sig*1.7)
    env = np.clip(t/0.012, 0, 1) * np.clip((dur-t)/0.05, 0, 1)
    sig = lp(sig*env, 230)
    return sig*gain

def reverse_bass(dur, note='F2', gain=0.9):
    n = int(dur*SR); t = t_of(n)
    f = hz(note)
    sig = np.tanh((saw(f, n) + 0.5*saw(f*2, n))*1.4)
    sig *= np.exp(-t*4.0)                                   # decaying...
    sig = lp(sig, 900)
    return (sig[::-1]) * gain                               # ...reversed -> swell up

def closed_hat(dur=0.05, gain=0.5):
    n = int(dur*SR); t = t_of(n)
    sig = rng.standard_normal(n)*np.exp(-t*240)
    return hp(sig, 7000)*gain

def open_hat(dur=0.18, gain=0.45):
    n = int(dur*SR); t = t_of(n)
    sig = rng.standard_normal(n)*np.exp(-t*22)
    return hp(sig, 6000)*gain

def ride(dur=0.5, gain=0.3):
    n = int(dur*SR); t = t_of(n)
    sig = rng.standard_normal(n)*np.exp(-t*7)
    for p in (3200, 5400, 8100):
        sig += 0.25*np.sin(2*np.pi*p*t)*np.exp(-t*9)
    return hp(sig, 5000)*gain

def clap(gain=0.7):
    n = int(0.22*SR)
    sig = np.zeros(n)
    for off in (0.0, 0.008, 0.016, 0.026):
        s = int(off*SR); m = n-s
        sig[s:] += rng.standard_normal(m)*np.exp(-t_of(m)*120)
    tail = rng.standard_normal(n)*np.exp(-t_of(n)*16)*0.4   # room tail
    sig = bp(sig+tail, 1100, 3200)
    return sig*gain

def snare(dur=0.16, gain=0.6):
    n = int(dur*SR); t = t_of(n)
    noise = rng.standard_normal(n)*np.exp(-t*32)
    tone  = (np.sin(2*np.pi*185*t)+np.sin(2*np.pi*330*t))*np.exp(-t*28)*0.5
    return bp(noise+tone, 250, 7000)*gain

def riser(dur, gain=0.6):
    n = int(dur*SR); t = t_of(n); pr = t/dur
    noise = rng.standard_normal(n)
    tone = np.sin(2*np.pi*(220 + 2600*pr**2)*t)*0.35
    sig = hp(noise, 600)*0.6 + tone
    sig *= pr**2.0
    return sig*gain

def downlifter(dur=0.9, gain=0.7):
    n = int(dur*SR); t = t_of(n); pr = t/dur
    f = 1800*np.exp(-pr*4) + 80
    sig = np.sin(2*np.pi*np.cumsum(f)/SR) + 0.5*rng.standard_normal(n)*np.exp(-t*6)
    sig *= np.exp(-t*3.0)
    return lp(sig, 2200)*gain

def impact(gain=1.0):
    n = int(1.3*SR); t = t_of(n)
    f = 30 + 90*np.exp(-t*16)
    boom = np.sin(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*3.2)
    noise = hp(rng.standard_normal(n), 1500)*np.exp(-t*9)*0.5
    sig = np.tanh((boom+noise)*1.5)
    return sig*gain

def reverse_cymbal(dur=1.4, gain=0.55):
    n = int(dur*SR); t = t_of(n)
    sig = hp(rng.standard_normal(n), 3500)*np.exp(-t*4.5)
    return (sig[::-1])*gain                                 # swell up

def siren(dur=1.2, gain=0.3):
    n = int(dur*SR); t = t_of(n)
    f = 760 + 420*np.sin(2*np.pi*3.2*t)
    sig = signal.sawtooth(2*np.pi*np.cumsum(f)/SR, 0.5)     # triangle-ish
    sig = np.tanh(sig*2)*np.clip(t/0.05,0,1)*np.clip((dur-t)/0.1,0,1)
    return bp(sig, 600, 4000)*gain

def zap(gain=0.5):
    n = int(0.12*SR); t = t_of(n)
    f = 4200*np.exp(-t*40) + 180
    sig = signal.square(2*np.pi*np.cumsum(f)/SR)*np.exp(-t*30)
    return lp(sig, 6000)*gain

def pad_chord(dur, notes, gain=0.5, cutoff=1300):
    """Stereo detuned-saw pad with long attack."""
    n = int(dur*SR) + int(0.3*SR)
    L = np.zeros(n); R = np.zeros(n)
    for nm in notes:
        f = hz(nm)
        for det, buf in ((-7, L), (7, R)):
            for k in range(3):
                fk = f * 2**((det + (k-1)*5)/1200.0)
                buf += saw(fk, n, rng.random())
    L /= (len(notes)*3); R /= (len(notes)*3)
    env = adsr(n, a=0.30, d=0.4, s=0.85, r=0.4)
    L = lp(L*env, cutoff); R = lp(R*env, cutoff)
    st = np.vstack([L, R])
    return st*gain

# ------------------------------------------------------------------ reverb IR
def make_ir(decay=1.5):
    n = int(decay*SR); t = t_of(n)
    env = np.exp(-t*(5.5/decay))
    ir = rng.standard_normal((2, n)) * env
    ir[:, :int(0.005*SR)] = 0                               # small pre-gap
    for ch in range(2):
        ir[ch] = lp(ir[ch], 7000)
    ir /= np.max(np.abs(ir))
    return ir

IR = make_ir(1.5)

def reverb(stereo, wet=0.35):
    out = np.zeros_like(stereo)
    for ch in range(2):
        w = signal.fftconvolve(stereo[ch], IR[ch])[:stereo.shape[1]]
        out[ch] = (1-wet)*stereo[ch] + wet*(w/ (np.max(np.abs(w))+1e-9) * np.max(np.abs(stereo[ch])+1e-9))
    return out

# ------------------------------------------------------------------ mix buses
drums = np.zeros(N)          # mono centre
bass  = np.zeros(N)          # mono centre
lead  = np.zeros(N)          # mono centre
perc  = np.zeros((2, N))     # light stereo (hats/claps)
pad   = np.zeros((2, N))     # stereo + reverb
fx    = np.zeros((2, N))     # stereo + reverb
duck  = np.ones(N)           # sidechain envelope

def smp(bar, beat=0.0):
    return int((bar*4 + beat) * BEAT * SR)

def add_m(bus, snd, s):
    e = min(s+len(snd), len(bus))
    if e > s: bus[s:e] += snd[:e-s]

def add_s(bus, snd, s, pan=0.0):
    # snd: (2,n) or (n,). pan -1..1 for mono.
    if snd.ndim == 1:
        l = np.cos((pan+1)*np.pi/4); r = np.sin((pan+1)*np.pi/4)
        snd = np.vstack([snd*l, snd*r])
    e = min(s+snd.shape[1], bus.shape[1])
    if e > s: bus[:, s:e] += snd[:, :e-s]

def trigger_duck(s, depth=0.82, tau=0.085, length=None):
    L = length or int(BEAT*SR)
    t = t_of(L)
    shape = 1 - depth*np.exp(-t/tau)
    e = min(s+L, N)
    if e > s: duck[s:e] *= shape[:e-s]

# ----------------------------------------------------------------- HOOK DATA
D1 = [('Ab4',0,.5),('Bb4',.5,.5),('C5',1,1),('Bb4',2,.5),('C5',2.5,.5),('Bb4',3,1),
      ('C5',4,.5),('Eb5',4.5,.5),('F5',5,1.5),('Eb5',6.5,.5),('F5',7,1)]
D4 = [('Ab4',0,.5),('Bb4',.5,.5),('C5',1,1),('Bb4',2,.5),('C5',2.5,.5),('Eb5',3,1),
      ('C5',4,.5),('Eb5',4.5,.5),('F5',5,1),('Eb5',6,.5),('F5',6.5,1.5)]
D2 = [('F4',0,.25),('F4',.5,.25),('F5',1,.5),('Eb5',1.5,.5),('C5',2,1),
      ('F4',4,.25),('F4',4.5,.25),('F5',5,.5),('C5',5.5,.5),('Ab4',6,.5),('F4',6.5,1.5)]

def render_hook(hook, start_bar, gain, screech=False, octave=0):
    for (nm, sb, ln) in hook:
        f = hz(nm) * 2.0**octave
        snd = lead_note(f, ln*BEAT, gain=gain, screech=screech)
        add_m(lead, snd, smp(start_bar, sb))

FMIN = ['F3','Ab3','C4','Eb4']

# ================================================================ ARRANGEMENT
print("Arranging...")

# ---- Intro (bars 0-7): pad + lead D1 solo, heavy reverb, reverse swoosh tail
add_s(pad, pad_chord(8*BAR, FMIN, gain=0.5, cutoff=1100), smp(0))
render_hook(D1, 2, 0.16); render_hook(D1, 4, 0.22); render_hook(D1, 6, 0.30)
add_s(fx, reverse_cymbal(1.6, 0.5), smp(7, 1))             # swoosh into Build

# ---- Build (bars 8-15): D4 rising, hats accelerate -> 16ths, riser, snare roll, zap
add_s(pad, pad_chord(8*BAR, FMIN, gain=0.4, cutoff=1500), smp(8))
for i, b in enumerate(range(8, 16, 2)):
    render_hook(D4, b, 0.34 + i*0.05)
# hats: 8ths bars 8-11, 16ths bars 12-15
for bar in range(8, 12):
    for j in range(8):
        add_s(perc, closed_hat(gain=0.32), smp(bar, j*0.5), pan=0.12)
for bar in range(12, 16):
    for j in range(16):
        add_s(perc, closed_hat(gain=0.30+0.02*(bar-12)), smp(bar, j*0.25), pan=-0.12)
# zap accents
for bar in (9, 11, 13):
    add_s(fx, zap(0.5), smp(bar, 3.5), pan=0.3)
# 4-bar riser into the drop
add_s(fx, riser(4*BAR, 0.7), smp(12))
# accelerating snare roll in bar 15
for j in range(16):
    add_m(drums, snare(0.12, gain=0.25 + 0.5*j/16), smp(15, j*0.25))

# ---- Fake Drop (bars 16-17): near silence -> Impact
add_s(fx, impact(1.0), smp(16))
add_m(bass, rumble(0.6, 'F1', 0.7), smp(16))               # short sub tail
render_hook(D1, 16, 0.18)                                  # ghost lead
add_s(fx, downlifter(0.8, 0.5), smp(17, 2))
add_s(fx, riser(2*BEAT, 0.6), smp(17, 2))                  # tiny lift into Drop1
add_s(fx, reverse_cymbal(1.0, 0.4), smp(17, 2))

# ---- Drop 1 (bars 18-33): kick 4-on-floor, rumble + sidechain, screech D1, claps
add_s(fx, impact(1.0), smp(18))
add_s(fx, downlifter(0.9, 0.7), smp(18))
for bar in range(18, 34):
    for beat in range(4):
        s = smp(bar, beat)
        add_m(drums, kick(), s)
        trigger_duck(s)
    add_m(bass, rumble(BAR, 'F1', 0.95), smp(bar))         # sustained rumble / bar
    # backbeat clap on beats 2 & 4 (0-indexed 1 & 3)
    add_s(perc, clap(0.7), smp(bar, 1), pan=-0.08)
    add_s(perc, clap(0.7), smp(bar, 3), pan=0.08)
    # offbeat open hats + 8th closed hats
    for j in range(8):
        add_s(perc, closed_hat(gain=0.28), smp(bar, j*0.5), pan=(0.1 if j%2 else -0.1))
    for beat in range(4):
        add_s(perc, open_hat(gain=0.34), smp(bar, beat+0.5), pan=0.15)
# screech lead D1 x8
for b in range(18, 34, 2):
    render_hook(D1, b, 0.42, screech=True)

# ---- Break (bars 34-41): pad, filter, emotional D1, riser -> reverse swoosh
add_s(pad, pad_chord(8*BAR, FMIN, gain=0.55, cutoff=900), smp(34))
render_hook(D1, 36, 0.30); render_hook(D1, 38, 0.36)
add_m(bass, rumble(2*BAR, 'F2', 0.5), smp(34))
add_s(fx, riser(3*BAR, 0.75), smp(39))                     # build back up
add_s(fx, reverse_cymbal(1.6, 0.55), smp(41, 1))
# light filtered kick re-entry on the last bar
for beat in range(4):
    s = smp(41, beat); add_m(drums, kick()*0.6, s)

# ---- Drop 2 (bars 42-57): D1+D2, reverse bass head, machine-gun perc, siren, ride
add_s(fx, impact(1.0), smp(42))
add_s(fx, downlifter(0.9, 0.7), smp(42))
add_m(bass, reverse_bass(2*BEAT, 'F2', 0.8), smp(41, 2))   # reverse bass swell into head
add_m(bass, reverse_bass(2*BEAT, 'F2', 0.8), smp(49, 2))
for bar in range(42, 58):
    for beat in range(4):
        s = smp(bar, beat)
        add_m(drums, kick(), s)
        trigger_duck(s)
    add_m(bass, rumble(BAR, 'F1', 1.0), smp(bar))
    add_s(perc, clap(0.72), smp(bar, 1), pan=-0.08)
    add_s(perc, clap(0.72), smp(bar, 3), pan=0.08)
    for j in range(16):                                    # driving 16th closed hats
        add_s(perc, closed_hat(gain=0.24), smp(bar, j*0.25), pan=(0.12 if j%2 else -0.12))
    for beat in range(4):
        add_s(perc, open_hat(gain=0.30), smp(bar, beat+0.5), pan=0.18)
    add_s(perc, ride(0.5, 0.18), smp(bar, 0), pan=0.25)    # subtle ride shimmer
# machine-gun percussion fills every 4th bar
for bar in (45, 49, 53, 57):
    for j in range(16):
        add_m(drums, snare(0.10, gain=0.22 + 0.4*(j/16)), smp(bar, j*0.25))
# siren sweeps in background
add_s(fx, siren(1.4, 0.28), smp(43, 0), pan=-0.3)
add_s(fx, siren(1.4, 0.28), smp(51, 2), pan=0.3)
# layered leads: D1 screech + D2 adlib
for b in range(42, 58, 2):
    render_hook(D1, b, 0.42, screech=True)
    render_hook(D2, b, 0.26, screech=True)

# ---- Outro (bars 58-61): filter down, reverb tail, decaying D1
add_s(pad, pad_chord(4*BAR, FMIN, gain=0.5, cutoff=1100), smp(58))
render_hook(D1, 58, 0.28)
for beat in range(4):                                      # one last kick bar
    s = smp(58, beat); add_m(drums, kick(), s); trigger_duck(s)
add_m(bass, rumble(BAR, 'F1', 0.8), smp(58))
add_s(fx, reverse_cymbal(1.6, 0.4), smp(58))

# ================================================================ MIX DOWN
print("Mixing...")
bass *= duck                                               # sidechain
pad  *= duck                                               # pump the pad too

pad = reverb(pad, wet=0.40)
fx  = reverb(fx,  wet=0.45)

# mono buses -> centre
mono = drums*1.05 + bass*0.95 + lead*0.85
master = np.vstack([mono, mono])
master += perc*0.9 + pad + fx

# bus saturation
master = np.tanh(master*1.15)

# gentle high-shelf tidy (tame >16k) + presence
for ch in range(2):
    master[ch] = master[ch] - 0.15*hp(master[ch], 16000)

# brickwall-ish limiter: soft clip + normalize hot
peak = np.max(np.abs(master))
master /= (peak + 1e-9)
master = np.tanh(master*1.05) / np.tanh(1.05)            # loud, dense (target ~-7 LUFS)
master /= (np.max(np.abs(master)) + 1e-9)
master *= 0.95                                           # ~-0.45 dBFS ceiling

# ----------------------------------------------------- approx LUFS report (BS.1770)
def approx_lufs(st):
    x = signal.resample_poly(st, 48000, SR, axis=1)        # standard coeffs @48k
    b1 = [1.53512485958697, -2.69169618940638, 1.19839281085285]
    a1 = [1.0, -1.69065929318241, 0.73248077421585]
    b2 = [1.0, -2.0, 1.0]
    a2 = [1.0, -1.99004745483398, 0.99007225036621]
    s = 0.0
    for ch in range(2):
        y = signal.lfilter(b1, a1, x[ch]); y = signal.lfilter(b2, a2, y)
        s += np.mean(y**2)
    return -0.691 + 10*np.log10(s + 1e-12)

print(f"Approx integrated loudness: {approx_lufs(master):.1f} LUFS")
print(f"True peak: {20*np.log10(np.max(np.abs(master))+1e-12):.2f} dBFS")
print(f"Duration: {master.shape[1]/SR:.2f} s")

# ----------------------------------------------------------------- write WAV
out = np.clip(master.T, -1, 1)
out16 = (out * 32767.0).astype('<i2')
with wave.open('bgm_final.wav', 'wb') as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
    w.writeframes(out16.tobytes())
print("Wrote bgm_final.wav")
