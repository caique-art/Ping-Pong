"""Procedural lightweight arcade sound effects (numpy fast-path + pure-stdlib fallback)."""

from __future__ import annotations

import array
import math
import random
from typing import Dict, List

import pygame

try:
    import numpy as np

    HAS_NUMPY = True
except Exception:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

from game.config import (
    SHOT_FLAT,
    SHOT_LOB,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
)


class SoundManager:
    """Synthesizes crisp retro/arcade ping-pong sounds in memory at startup."""

    SAMPLE_RATE = 44100

    def __init__(self) -> None:
        self.enabled: bool = False
        self.muted: bool = False
        self._sounds: Dict[str, pygame.mixer.Sound] = {}

        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(
                    frequency=self.SAMPLE_RATE,
                    size=-16,
                    channels=2,
                    buffer=512,
                )
            self.enabled = True
            self._build_sounds()
        except Exception:
            # Headless environment or missing audio hardware: stay silent safely
            self.enabled = False

    def toggle_mute(self) -> bool:
        self.muted = not self.muted
        return self.muted

    def _to_sound_np(self, mono, volume: float = 0.55) -> pygame.mixer.Sound:
        clipped = np.clip(mono * volume, -1.0, 1.0)
        pcm = (clipped * 32767.0).astype(np.int16)
        stereo = np.column_stack((pcm, pcm))
        return pygame.sndarray.make_sound(stereo)

    def _tone_np(
        self,
        freq_start: float,
        freq_end: float,
        duration: float,
        wave: str = "sine",
        decay: float = 8.0,
    ):
        n = max(1, int(self.SAMPLE_RATE * duration))
        t = np.linspace(0.0, duration, n, endpoint=False)
        freqs = np.linspace(freq_start, freq_end, n)
        phase = 2.0 * np.pi * np.cumsum(freqs) / self.SAMPLE_RATE
        if wave == "square":
            sig = np.sign(np.sin(phase)) * 0.65
        elif wave == "tri":
            sig = 2.0 * np.abs(2.0 * (phase / (2.0 * np.pi) % 1.0) - 1.0) - 1.0
        else:
            sig = np.sin(phase)
        env = np.exp(-decay * t / max(duration, 1e-4))
        fade_out = np.minimum(1.0, np.linspace(n, 0, n) / max(1, int(0.008 * self.SAMPLE_RATE)))
        return sig * env * fade_out

    def _noise_pop_np(self, duration: float, decay: float = 18.0):
        n = max(1, int(self.SAMPLE_RATE * duration))
        rng = np.random.default_rng(42)
        noise = rng.uniform(-1.0, 1.0, n)
        t = np.linspace(0.0, duration, n, endpoint=False)
        env = np.exp(-decay * t / max(duration, 1e-4))
        return noise * env

    def _arpeggio_np(self, freqs: List[float], step_dur: float, decay: float = 5.0):
        parts = [self._tone_np(f, f * 1.01, step_dur, "tri", decay=decay) for f in freqs]
        return np.concatenate(parts)

    # Pure Python stdlib synthesizer fallback (no numpy required)
    def _to_sound_stdlib(self, mono: List[float], volume: float = 0.55) -> pygame.mixer.Sound:
        pcm = array.array("h")
        for sample in mono:
            v = max(-1.0, min(1.0, sample * volume))
            iv = int(v * 32767.0)
            pcm.append(iv)
            pcm.append(iv)
        return pygame.mixer.Sound(buffer=pcm.tobytes())

    def _tone_stdlib(
        self,
        freq_start: float,
        freq_end: float,
        duration: float,
        wave: str = "sine",
        decay: float = 8.0,
    ) -> List[float]:
        n = max(1, int(self.SAMPLE_RATE * duration))
        out: List[float] = []
        phase = 0.0
        fade_len = max(1, int(0.008 * self.SAMPLE_RATE))
        two_pi = 2.0 * math.pi
        for i in range(n):
            frac = i / max(1, n - 1)
            t = i / self.SAMPLE_RATE
            freq = freq_start + (freq_end - freq_start) * frac
            phase += two_pi * freq / self.SAMPLE_RATE
            if wave == "square":
                sig = (0.65 if math.sin(phase) >= 0.0 else -0.65)
            elif wave == "tri":
                cyc = (phase / two_pi) % 1.0
                sig = 2.0 * abs(2.0 * cyc - 1.0) - 1.0
            else:
                sig = math.sin(phase)
            env = math.exp(-decay * t / max(duration, 1e-4))
            fade_out = min(1.0, (n - i) / fade_len)
            out.append(sig * env * fade_out)
        return out

    def _noise_pop_stdlib(self, duration: float, decay: float = 18.0) -> List[float]:
        n = max(1, int(self.SAMPLE_RATE * duration))
        rng = random.Random(42)
        out: List[float] = []
        for i in range(n):
            t = i / self.SAMPLE_RATE
            env = math.exp(-decay * t / max(duration, 1e-4))
            out.append(rng.uniform(-1.0, 1.0) * env)
        return out

    def _mix_stdlib(self, a: List[float], b: List[float], weight_a: float = 1.0, weight_b: float = 1.0) -> List[float]:
        n = max(len(a), len(b))
        out: List[float] = []
        for i in range(n):
            va = a[i] * weight_a if i < len(a) else 0.0
            vb = b[i] * weight_b if i < len(b) else 0.0
            out.append(va + vb)
        return out

    def _arpeggio_stdlib(self, freqs: List[float], step_dur: float, decay: float = 5.0) -> List[float]:
        out: List[float] = []
        for f in freqs:
            out.extend(self._tone_stdlib(f, f * 1.01, step_dur, "tri", decay=decay))
        return out

    def _build_sounds_stdlib(self) -> Dict[str, pygame.mixer.Sound]:
        sounds: Dict[str, pygame.mixer.Sound] = {}
        sounds["bounce"] = self._to_sound_stdlib(
            self._mix_stdlib(
                self._tone_stdlib(980, 620, 0.048, "sine", decay=11.0),
                self._noise_pop_stdlib(0.014, decay=16.0),
                0.85,
                0.25,
            ),
            volume=0.45,
        )
        sounds[f"hit_{SHOT_TOPSPIN}"] = self._to_sound_stdlib(
            self._mix_stdlib(
                self._tone_stdlib(340, 540, 0.085, "tri", decay=8.0),
                self._noise_pop_stdlib(0.032, decay=14.0),
                0.80,
                0.45,
            ),
            volume=0.52,
        )
        sounds[f"hit_{SHOT_SLICE}"] = self._to_sound_stdlib(
            self._mix_stdlib(
                self._tone_stdlib(660, 420, 0.095, "sine", decay=7.5),
                self._noise_pop_stdlib(0.04, decay=12.0),
                0.75,
                0.40,
            ),
            volume=0.50,
        )
        sounds[f"hit_{SHOT_FLAT}"] = self._to_sound_stdlib(
            self._mix_stdlib(
                self._tone_stdlib(420, 190, 0.11, "square", decay=9.0),
                self._noise_pop_stdlib(0.045, decay=10.0),
                0.65,
                0.55,
            ),
            volume=0.55,
        )
        sounds[f"hit_{SHOT_LOB}"] = self._to_sound_stdlib(
            self._mix_stdlib(
                self._tone_stdlib(480, 790, 0.12, "sine", decay=6.5),
                self._noise_pop_stdlib(0.025, decay=15.0),
                0.85,
                0.25,
            ),
            volume=0.48,
        )
        special_head = self._mix_stdlib(
            self._tone_stdlib(320, 140, 0.09, "square", decay=6.0),
            self._noise_pop_stdlib(0.06, decay=8.0),
            0.75,
            0.50,
        )
        special_tail = [s * 0.75 for s in self._arpeggio_stdlib([523.25, 659.25, 783.99, 1046.5], 0.045, decay=4.5)]
        sounds[f"hit_{SHOT_SPECIAL}"] = self._to_sound_stdlib(special_head + special_tail, volume=0.62)
        sounds["hit_smash"] = self._to_sound_stdlib(
            self._mix_stdlib(
                self._tone_stdlib(520, 160, 0.14, "square", decay=7.5),
                self._noise_pop_stdlib(0.055, decay=9.0),
                0.80,
                0.60,
            ),
            volume=0.62,
        )
        sounds["star_spawn"] = self._to_sound_stdlib(
            self._arpeggio_stdlib([783.99, 987.77, 1318.51], 0.055, decay=4.5),
            volume=0.38,
        )
        sounds["powerup"] = self._to_sound_stdlib(
            self._arpeggio_stdlib([523.25, 659.25, 783.99, 987.77, 1046.5], 0.042, decay=4.0),
            volume=0.48,
        )
        sounds["point_win"] = self._to_sound_stdlib(
            self._arpeggio_stdlib([523.25, 659.25, 783.99, 1046.5], 0.075, decay=4.0),
            volume=0.50,
        )
        sounds["point_lose"] = self._to_sound_stdlib(
            self._arpeggio_stdlib([440.0, 392.0, 329.63], 0.095, decay=4.5),
            volume=0.44,
        )
        sounds["match_win"] = self._to_sound_stdlib(
            self._arpeggio_stdlib([523.25, 659.25, 783.99, 1046.5, 1318.5, 1567.98], 0.085, decay=3.0),
            volume=0.58,
        )
        sounds["menu_move"] = self._to_sound_stdlib(
            self._tone_stdlib(620, 740, 0.035, "sine", decay=9.0),
            volume=0.30,
        )
        sounds["menu_select"] = self._to_sound_stdlib(
            self._arpeggio_stdlib([587.33, 880.0], 0.05, decay=5.0),
            volume=0.40,
        )
        return sounds

    def _build_sounds(self) -> None:
        if not HAS_NUMPY:
            self._sounds = self._build_sounds_stdlib()
            return

        bounce = (
            self._tone_np(980, 620, 0.048, "sine", decay=11.0) * 0.85
            + self._noise_pop_np(0.014, decay=16.0) * 0.25
        )
        self._sounds["bounce"] = self._to_sound_np(bounce, volume=0.45)

        self._sounds[f"hit_{SHOT_TOPSPIN}"] = self._to_sound_np(
            self._tone_np(340, 540, 0.085, "tri", decay=8.0) * 0.8
            + self._noise_pop_np(0.032, decay=14.0) * 0.45,
            volume=0.52,
        )
        self._sounds[f"hit_{SHOT_SLICE}"] = self._to_sound_np(
            self._tone_np(660, 420, 0.095, "sine", decay=7.5) * 0.75
            + self._noise_pop_np(0.04, decay=12.0) * 0.40,
            volume=0.50,
        )
        self._sounds[f"hit_{SHOT_FLAT}"] = self._to_sound_np(
            self._tone_np(420, 190, 0.11, "square", decay=9.0) * 0.65
            + self._noise_pop_np(0.045, decay=10.0) * 0.55,
            volume=0.55,
        )
        self._sounds[f"hit_{SHOT_LOB}"] = self._to_sound_np(
            self._tone_np(480, 790, 0.12, "sine", decay=6.5) * 0.85
            + self._noise_pop_np(0.025, decay=15.0) * 0.25,
            volume=0.48,
        )
        self._sounds[f"hit_{SHOT_SPECIAL}"] = self._to_sound_np(
            np.concatenate([
                self._tone_np(320, 140, 0.09, "square", decay=6.0) * 0.75 + self._noise_pop_np(0.06, 8.0) * 0.5,
                self._arpeggio_np([523.25, 659.25, 783.99, 1046.5], 0.045, decay=4.5) * 0.75,
            ]),
            volume=0.62,
        )
        self._sounds["hit_smash"] = self._to_sound_np(
            self._tone_np(520, 160, 0.14, "square", decay=7.5) * 0.80
            + self._noise_pop_np(0.055, decay=9.0) * 0.60,
            volume=0.62,
        )
        self._sounds["star_spawn"] = self._to_sound_np(
            self._arpeggio_np([783.99, 987.77, 1318.51], 0.055, decay=4.5),
            volume=0.38,
        )
        self._sounds["powerup"] = self._to_sound_np(
            self._arpeggio_np([523.25, 659.25, 783.99, 987.77, 1046.5], 0.042, decay=4.0),
            volume=0.48,
        )
        self._sounds["point_win"] = self._to_sound_np(
            self._arpeggio_np([523.25, 659.25, 783.99, 1046.5], 0.075, decay=4.0),
            volume=0.50,
        )
        self._sounds["point_lose"] = self._to_sound_np(
            self._arpeggio_np([440.0, 392.0, 329.63], 0.095, decay=4.5),
            volume=0.44,
        )
        self._sounds["match_win"] = self._to_sound_np(
            self._arpeggio_np([523.25, 659.25, 783.99, 1046.5, 1318.5, 1567.98], 0.085, decay=3.0),
            volume=0.58,
        )
        self._sounds["menu_move"] = self._to_sound_np(
            self._tone_np(620, 740, 0.035, "sine", decay=9.0),
            volume=0.30,
        )
        self._sounds["menu_select"] = self._to_sound_np(
            self._arpeggio_np([587.33, 880.0], 0.05, decay=5.0),
            volume=0.40,
        )

    def play(self, name: str) -> None:
        if not self.enabled or self.muted:
            return
        snd = self._sounds.get(name)
        if snd is not None:
            try:
                snd.play()
            except Exception:
                pass
