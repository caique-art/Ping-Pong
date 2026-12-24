"""Lightweight visual effects: comet ball trails, bounce rings, sparks, popups, shake."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import List, Tuple

import pygame

from game.config import SCREEN_HEIGHT, SCREEN_WIDTH, SHOT_COLORS, SHOT_SPECIAL, project_3d


@dataclass
class SparkParticle:
    x: float
    y: float
    z: float
    vx: float
    vy: float
    vz: float
    color: Tuple[int, int, int]
    life: float
    max_life: float
    size: float = 4.0


@dataclass
class BounceRing:
    x: float
    y: float
    color: Tuple[int, int, int]
    life: float = 0.34
    max_life: float = 0.34


@dataclass
class FloatingText:
    text: str
    sx: float
    sy: float
    color: Tuple[int, int, int]
    life: float = 0.95
    max_life: float = 0.95
    scale: float = 1.0


@dataclass
class ConfettiPiece:
    sx: float
    sy: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    size: int


class EffectsManager:
    """Manages fast 60 FPS particle effects, trail history, screen shake & hit-stop."""

    def __init__(self) -> None:
        self.trail: List[Tuple[float, float, float, str]] = []
        self.sparks: List[SparkParticle] = []
        self.rings: List[BounceRing] = []
        self.popups: List[FloatingText] = []
        self.confetti: List[ConfettiPiece] = []
        self.shake_timer: float = 0.0
        self.shake_intensity: float = 0.0
        self.hitstop_timer: float = 0.0
        self._rng = random.Random(123)
        self._rainbow_phase: float = 0.0

    def reset_rally(self) -> None:
        self.trail.clear()
        self.rings.clear()

    def clear_all(self) -> None:
        self.trail.clear()
        self.sparks.clear()
        self.rings.clear()
        self.popups.clear()
        self.confetti.clear()
        self.shake_timer = 0.0
        self.hitstop_timer = 0.0

    def add_trail_point(self, x: float, y: float, z: float, shot_type: str) -> None:
        self.trail.append((x, y, z, shot_type))
        if len(self.trail) > 15:
            self.trail.pop(0)

    def trigger_shake(self, intensity: float = 7.0, duration: float = 0.16) -> None:
        self.shake_intensity = max(self.shake_intensity, intensity)
        self.shake_timer = max(self.shake_timer, duration)

    def trigger_hitstop(self, duration: float = 0.045) -> None:
        self.hitstop_timer = max(self.hitstop_timer, duration)

    def spawn_bounce(self, x: float, y: float, shot_type: str) -> None:
        col = SHOT_COLORS.get(shot_type, (255, 255, 255))
        self.rings.append(BounceRing(x=x, y=y, color=col))
        for _ in range(5):
            ang = self._rng.uniform(0, 2 * math.pi)
            spd = self._rng.uniform(0.25, 0.65)
            self.sparks.append(
                SparkParticle(
                    x=x,
                    y=y,
                    z=0.01,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    vz=self._rng.uniform(0.35, 0.75),
                    color=col,
                    life=0.26,
                    max_life=0.26,
                    size=3.0,
                )
            )

    def spawn_hit_sparks(
        self,
        x: float,
        y: float,
        z: float,
        shot_type: str,
        count: int = 12,
        big: bool = False,
    ) -> None:
        base_col = SHOT_COLORS.get(shot_type, (255, 230, 80))
        for i in range(count):
            ang = (2.0 * math.pi * i / count) + self._rng.uniform(-0.2, 0.2)
            spd = self._rng.uniform(0.5, 1.45 if big else 0.95)
            col = base_col
            if shot_type == SHOT_SPECIAL:
                col = [
                    (255, 72, 72),
                    (255, 214, 52),
                    (64, 224, 118),
                    (58, 178, 255),
                    (204, 82, 255),
                ][i % 5]
            self.sparks.append(
                SparkParticle(
                    x=x,
                    y=y,
                    z=z,
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd * 0.6,
                    vz=self._rng.uniform(-0.2, 0.9),
                    color=col,
                    life=0.38 if big else 0.28,
                    max_life=0.38 if big else 0.28,
                    size=5.5 if big else 3.8,
                )
            )

    def spawn_popup(
        self,
        text: str,
        x: float,
        y: float,
        z: float,
        color: Tuple[int, int, int] = (255, 224, 64),
        scale: float = 1.0,
        duration: float = 0.95,
    ) -> None:
        sx, sy, _ = project_3d(x, y, z + 0.16)
        sx = max(140, min(SCREEN_WIDTH - 140, sx))
        sy = max(80, min(SCREEN_HEIGHT - 120, sy))
        self.popups.append(
            FloatingText(
                text=text,
                sx=float(sx),
                sy=float(sy),
                color=color,
                life=duration,
                max_life=duration,
                scale=scale,
            )
        )

    def spawn_confetti(self, count: int = 80) -> None:
        palette = [
            (255, 72, 72),
            (255, 214, 52),
            (64, 224, 118),
            (58, 178, 255),
            (204, 82, 255),
            (255, 255, 255),
        ]
        self.confetti.clear()
        for _ in range(count):
            self.confetti.append(
                ConfettiPiece(
                    sx=self._rng.uniform(80, SCREEN_WIDTH - 80),
                    sy=self._rng.uniform(-220, -10),
                    vx=self._rng.uniform(-55, 55),
                    vy=self._rng.uniform(110, 250),
                    color=self._rng.choice(palette),
                    size=self._rng.randint(5, 9),
                )
            )

    def update(self, dt: float) -> None:
        self._rainbow_phase += dt * 10.0

        if self.hitstop_timer > 0.0:
            self.hitstop_timer = max(0.0, self.hitstop_timer - dt)

        if self.shake_timer > 0.0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            if self.shake_timer <= 0.0:
                self.shake_intensity = 0.0

        # Sparks
        alive_sparks: List[SparkParticle] = []
        for p in self.sparks:
            p.life -= dt
            if p.life > 0:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.z = max(0.0, p.z + p.vz * dt)
                p.vz -= 2.2 * dt
                alive_sparks.append(p)
        self.sparks = alive_sparks

        # Rings
        alive_rings: List[BounceRing] = []
        for r in self.rings:
            r.life -= dt
            if r.life > 0:
                alive_rings.append(r)
        self.rings = alive_rings

        # Popups
        alive_popups: List[FloatingText] = []
        for pop in self.popups:
            pop.life -= dt
            if pop.life > 0:
                pop.sy -= 44.0 * dt
                alive_popups.append(pop)
        self.popups = alive_popups

        # Confetti
        for c in self.confetti:
            c.sx += c.vx * dt + math.sin(self._rainbow_phase + c.sy * 0.03) * 24.0 * dt
            c.sy += c.vy * dt
            if c.sy > SCREEN_HEIGHT + 20:
                c.sy = self._rng.uniform(-60, -10)
                c.sx = self._rng.uniform(80, SCREEN_WIDTH - 80)

    def get_shake_offset(self) -> Tuple[int, int]:
        if self.shake_timer <= 0.0 or self.shake_intensity <= 0.1:
            return 0, 0
        mag = int(self.shake_intensity * (self.shake_timer / 0.16))
        mag = max(1, min(14, mag))
        return self._rng.randint(-mag, mag), self._rng.randint(-mag, mag)

    def draw_table_effects(self, surface: pygame.Surface, ox: int = 0, oy: int = 0) -> None:
        # Bounce expanding ellipses on table
        for r in self.rings:
            prog = 1.0 - (r.life / r.max_life)
            sx, sy, persp = project_3d(r.x, r.y, 0.0)
            rx = max(6, int((10 + 28 * prog) * persp))
            ry = max(3, int((5 + 14 * prog) * persp))
            rect = pygame.Rect(sx + ox - rx, sy + oy - ry, rx * 2, ry * 2)
            pygame.draw.ellipse(surface, r.color, rect, width=max(1, int(3 * (1.0 - prog))))

        # Ball comet trail
        n_trail = len(self.trail)
        if n_trail >= 2:
            rainbow = [
                (255, 72, 72),
                (255, 198, 48),
                (72, 224, 118),
                (64, 182, 255),
                (198, 84, 255),
            ]
            for idx, (tx, ty, tz, shot_type) in enumerate(self.trail):
                frac = (idx + 1) / n_trail
                sx, sy, persp = project_3d(tx, ty, tz)
                rad = max(2, int((2.0 + 7.5 * frac) * persp))
                if shot_type == SHOT_SPECIAL:
                    col = rainbow[(idx + int(self._rainbow_phase)) % len(rainbow)]
                    rad = int(rad * 1.25)
                else:
                    base = SHOT_COLORS.get(shot_type, (255, 255, 255))
                    # Fade blend toward sky/table blue for crisp visibility
                    col = (
                        int(base[0] * (0.4 + 0.6 * frac)),
                        int(base[1] * (0.4 + 0.6 * frac)),
                        int(base[2] * (0.4 + 0.6 * frac)),
                    )
                pygame.draw.circle(surface, col, (sx + ox, sy + oy), rad)

    def draw_air_effects(self, surface: pygame.Surface, ox: int = 0, oy: int = 0) -> None:
        for p in self.sparks:
            frac = p.life / p.max_life
            sx, sy, persp = project_3d(p.x, p.y, p.z)
            rad = max(1, int(p.size * frac * persp))
            pygame.draw.circle(surface, p.color, (sx + ox, sy + oy), rad)

    def draw_popups(self, surface: pygame.Surface, font: pygame.font.Font, big_font: pygame.font.Font) -> None:
        for pop in self.popups:
            f = big_font if pop.scale >= 1.2 else font
            alpha = int(255 * min(1.0, (pop.life / pop.max_life) * 1.4))
            # Dark outline for high readability
            outline = f.render(pop.text, True, (18, 22, 34))
            txt = f.render(pop.text, True, pop.color)
            outline.set_alpha(alpha)
            txt.set_alpha(alpha)
            rect = txt.get_rect(center=(int(pop.sx), int(pop.sy)))
            for dx, dy in ((-2, 0), (2, 0), (0, -2), (0, 2)):
                surface.blit(outline, rect.move(dx, dy))
            surface.blit(txt, rect)

    def draw_confetti(self, surface: pygame.Surface) -> None:
        for c in self.confetti:
            pygame.draw.rect(
                surface,
                c.color,
                pygame.Rect(int(c.sx), int(c.sy), c.size, max(3, c.size // 2)),
            )
