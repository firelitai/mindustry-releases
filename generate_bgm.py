"""
Hard Techno Bass BGM Generator
科学的・音楽理論的根拠:

1. 平均律 (Equal Temperament, ISO 16):
   A4 = 440 Hz, 半音ごとに 2^(1/12) 倍 ≈ 1.0595 倍
   freq = 440 * 2^((midi - 69) / 12)

2. フーリエ合成 (Additive Synthesis):
   のこぎり波 = Σ(-1)^(n+1) * sin(2πnft) / n
   → 全倍音を含む → 存在感のある音色

3. tanh ソフトクリッピング (Saturation):
   f(x) = tanh(drive * x) — 奇数倍音を強調 → ハードなサウンド
   偶数次歪みより奇数次歪みが音楽的に好まれる (ギターアンプ理論)

4. バターワースフィルタ (Butterworth Low-pass Filter):
   最大平坦特性 → カットオフ以下でフラット, 以上で -80dB/decade (4次)
   scipy.signal.butter で設計

5. ADSR エンベロープ:
   Attack: 指数関数的上昇 (exp(4t)-1)/(exp(4)-1)
   Decay/Release: 指数関数的減衰 → 自然楽器の振幅特性を模倣

6. サイドチェーンコンプレッション:
   キックに同期した指数回復カーブ y = 1 - A*exp(-t/τ)
   → ハードテクノの "ポンピング" 感を生成

7. 808キックドラム物理モデル:
   膜の振動: 周波数ピッチエンベロープ (高→低)
   f(t) = f_end + (f_start - f_end) * exp(-t / τ_pitch)
   位相積分: φ(t) = 2π ∫f(τ)dτ

8. 音楽理論 - Phrygian モード:
   A フリジアン: A, Bb, C, D, E, F, G
   短2度 (A→Bb) がダーク・アグレッシブな印象を生む
   ハードテクノ・ビッグルームに多用

9. BPM: 145 (ハードテクノ標準域: 140-150 BPM)
   4/4拍子, 16分音符グリッド

10. 知覚的ラウドネス (Psychoacoustics):
    倍音を加えることで基音が弱い低域スピーカーでも
    音程を知覚できる "Missing Fundamental" 効果を活用
"""

import numpy as np
from scipy import signal
import wave
import struct

# ─── パラメータ ───────────────────────────────────────────
SAMPLE_RATE = 44100
BPM = 145
BARS = 16

beat_dur = 60.0 / BPM
bar_dur = beat_dur * 4
step_dur = beat_dur / 4          # 16分音符
total_dur = bar_dur * BARS
N = int(total_dur * SAMPLE_RATE)


# ─── 音楽理論ヘルパー ─────────────────────────────────────
_NOTE_MAP = {
    'C': 0, 'C#': 1, 'Db': 1, 'D': 2, 'D#': 3, 'Eb': 3,
    'E': 4, 'F': 5, 'F#': 6, 'Gb': 6, 'G': 7,
    'G#': 8, 'Ab': 8, 'A': 9, 'A#': 10, 'Bb': 10, 'B': 11
}

def midi_freq(midi):
    """平均律: A4=440Hz を基準に MIDI ノート番号→周波数"""
    return 440.0 * 2.0 ** ((midi - 69) / 12.0)

def note_freq(name, octave):
    midi = (octave + 1) * 12 + _NOTE_MAP[name]
    return midi_freq(midi)


# ─── 音響合成関数 ──────────────────────────────────────────
def adsr(n, attack, decay, sustain, release, sr):
    """指数関数的 ADSR エンベロープ"""
    env = np.zeros(n)
    na = int(attack * sr)
    nd = int(decay * sr)
    nr = int(release * sr)
    ns = max(0, n - na - nd - nr)

    if na:
        t = np.linspace(0, 1, na)
        env[:na] = (np.exp(4*t) - 1) / (np.exp(4) - 1)
    if nd:
        t = np.linspace(0, 1, nd)
        env[na:na+nd] = 1.0 - (1.0 - sustain) * (1 - np.exp(-4*t))
    env[na+nd:na+nd+ns] = sustain
    if nr:
        start = na + nd + ns
        actual_nr = min(nr, n - start)
        if actual_nr > 0:
            t = np.linspace(0, 1, actual_nr)
            env[start:start+actual_nr] = sustain * np.exp(-5*t)
    return env


def bass_note(freq, dur, sr=SAMPLE_RATE):
    """
    フーリエ加算合成 + tanh サチュレーション + Butterworth LP フィルタ
    A フリジアンの低域ベース (A2 = 110 Hz 周辺)
    """
    n = int(dur * sr)
    t = np.linspace(0, dur, n, endpoint=False)

    # 加算合成: のこぎり波近似 (1〜5倍音)
    osc = (
        0.70 * np.sin(2*np.pi * freq * t) +       # 基音 (sub bass)
        0.35 * np.sin(2*np.pi * freq*2 * t) +     # 2倍音 (body)
        0.18 * np.sin(2*np.pi * freq*3 * t) +     # 3倍音 (奇数: 歪み感)
        0.09 * np.sin(2*np.pi * freq*4 * t) +
        0.05 * np.sin(2*np.pi * freq*5 * t)
    )

    # ADSR
    osc *= adsr(n, 0.004, 0.07, 0.75, 0.04, sr)

    # tanh 奇数次サチュレーション (ハード感)
    drive = 3.5
    osc = np.tanh(osc * drive) / np.tanh(np.array([drive]))[0]

    # Butterworth 4次 LP フィルタ — アシッド・キャラクター
    cutoff = min(freq * 7, 2200.0)
    sos = signal.butter(4, cutoff / (sr / 2), btype='low', output='sos')
    osc = signal.sosfilt(sos, osc)

    return osc


def kick_drum(dur, sr=SAMPLE_RATE):
    """
    808 スタイル物理モデルキック
    周波数エンベロープ: f(t) = f_end + (f_start-f_end)*exp(-t/τ)
    位相積分で FM ドラム音を生成
    """
    n = int(dur * sr)
    t = np.linspace(0, dur, n, endpoint=False)

    # ピッチスイープ (200→50 Hz)
    f_env = 50 + 150 * np.exp(-t / 0.06)
    phase = 2 * np.pi * np.cumsum(f_env) / sr

    # 振幅エンベロープ: パンチ + ロングテール
    amp = 0.85 * np.exp(-t / 0.28) + 0.15 * np.exp(-t / 0.08)

    # トランジェントクリック (アタック感)
    click = np.exp(-t / 0.0025) * np.random.default_rng(42).standard_normal(n) * 0.25

    k = np.sin(phase) * amp + click
    k = np.tanh(k * 2.0)                           # 軽い飽和でパンチ強化
    return k * 0.9


def hihat(dur, open_hat=False, sr=SAMPLE_RATE):
    """
    フィルタードホワイトノイズ — バンドパス帯域でメタリック音
    ホワイトノイズ = 均一スペクトル密度 (ランダム膜振動近似)
    """
    n = int(dur * sr)
    rng = np.random.default_rng(12345)
    noise = rng.standard_normal(n)

    sos = signal.butter(4,
        [7000/(sr/2), 18000/(sr/2)],
        btype='band', output='sos')
    hh = signal.sosfilt(sos, noise)

    decay = 0.10 if open_hat else 0.018
    t = np.linspace(0, dur, n, endpoint=False)
    hh *= np.exp(-t / decay)
    return hh * 0.28


def clap(dur, sr=SAMPLE_RATE):
    """クラップ: 複数のノイズバーストを重ねてリバーブ感"""
    n = int(dur * sr)
    rng = np.random.default_rng(777)
    noise = rng.standard_normal(n)

    sos = signal.butter(2, [900/(sr/2), 10000/(sr/2)], btype='band', output='sos')
    c = signal.sosfilt(sos, noise)

    t = np.linspace(0, dur, n, endpoint=False)
    env = (np.exp(-t/0.005) + 0.4*np.exp(-t/0.04) + 0.2*np.exp(-t/0.12))
    return c * env * 0.35


# ─── パターン定義 (A Phrygian モード) ────────────────────
# 16ステップ × 2 小節ループ
# None = 休符
BASS_PATTERN = [
    # Bar 1: ドライビング・ルート + フリジアン2度 (Bb)
    ('A',2), None,   ('A',2), None,   ('A',2), ('A',2), None,   ('Bb',2),
    None,    ('A',2), None,  None,    ('G',2), None,    ('A',2), None,
    # Bar 2: 動きのあるライン
    ('A',2), None,   ('A',2), None,   ('A',2), None,    ('F',2), None,
    ('E',2), None,   ('A',2), None,   ('A',2), ('Bb',2), None,  None,
]

KICK_PATTERN = [
    True,  False, False, False, True,  False, False, False,
    True,  False, False, False, True,  False, False, False,
]

SNARE_PATTERN = [
    False, False, False, False, True,  False, False, False,
    False, False, False, False, True,  False, False, False,
]

HH_PATTERN = [True] * 16  # 全16分音符にクローズハット

OPEN_HH_STEPS = {14}  # オフビートにオープンハット


# ─── トラック生成 ─────────────────────────────────────────
print(f"Generating {BARS} bars @ {BPM} BPM ({total_dur:.1f}s) ...")

audio = np.zeros(N)
pat_len = len(BASS_PATTERN)
kick_len = len(KICK_PATTERN)

for bar in range(BARS):
    for step in range(16):
        t0 = int((bar * bar_dur + step * step_dur) * SAMPLE_RATE)
        pat_step = step % pat_len
        kick_step = step % kick_len

        # ─ Bass ─
        note = BASS_PATTERN[pat_step]
        if note:
            f = note_freq(*note)
            buf = bass_note(f, step_dur * 0.88)
            end = min(t0 + len(buf), N)
            audio[t0:end] += buf[:end-t0] * 0.55

        # ─ Kick ─
        if KICK_PATTERN[kick_step]:
            buf = kick_drum(step_dur * 3)
            end = min(t0 + len(buf), N)
            audio[t0:end] += buf[:end-t0] * 0.75

        # ─ Snare / Clap ─
        if SNARE_PATTERN[kick_step]:
            buf = clap(step_dur * 2)
            end = min(t0 + len(buf), N)
            audio[t0:end] += buf[:end-t0]

        # ─ Hi-hat ─
        if HH_PATTERN[step]:
            is_open = (step % 16) in OPEN_HH_STEPS
            buf = hihat(step_dur * (3 if is_open else 1.2), open_hat=is_open)
            end = min(t0 + len(buf), N)
            audio[t0:end] += buf[:end-t0]


# ─── サイドチェーンコンプレッション ──────────────────────
# y(t) = 1 - A * exp(-t/τ) → キックに同期したポンプ感
sidechain = np.ones(N)
tau = int(beat_dur * 0.6 * SAMPLE_RATE)

for bar in range(BARS):
    for step in range(16):
        if KICK_PATTERN[step % kick_len]:
            t0 = int((bar * bar_dur + step * step_dur) * SAMPLE_RATE)
            length = min(tau, N - t0)
            t = np.linspace(0, 1, length)
            duck = 1.0 - 0.55 * np.exp(-t * 5)
            sidechain[t0:t0+length] = np.minimum(sidechain[t0:t0+length], duck)

audio *= sidechain


# ─── マスタリング ─────────────────────────────────────────
# 1. 高域ロールオフ (20kHz LP)
sos_master = signal.butter(2, 20000/(SAMPLE_RATE/2), btype='low', output='sos')
audio = signal.sosfilt(sos_master, audio)

# 2. ソフトリミッター (マスタークリッピング防止)
audio = np.tanh(audio * 1.3) / np.tanh(np.array([1.3]))[0]

# 3. ピーク正規化 → -0.5 dBFS
peak = np.max(np.abs(audio))
if peak > 0:
    audio = audio / peak * 0.944   # 0.944 ≈ -0.5 dBFS

# ─── WAV 出力 ────────────────────────────────────────────
OUT_PATH = '/home/user/mindustry-releases/hard_techno_bass.wav'
pcm = (audio * 32767).astype(np.int16)

with wave.open(OUT_PATH, 'w') as wf:
    wf.setnchannels(1)
    wf.setsampwidth(2)
    wf.setframerate(SAMPLE_RATE)
    wf.writeframes(pcm.tobytes())

print(f"Saved: {OUT_PATH}")
print(f"  Duration : {total_dur:.1f} s")
print(f"  BPM      : {BPM}")
print(f"  Key      : A Phrygian")
print(f"  Bars     : {BARS}")
print(f"  Rate     : {SAMPLE_RATE} Hz / 16-bit PCM mono")
