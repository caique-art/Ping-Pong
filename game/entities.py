"""Player & AI character entities, power-up buffs, hit detection, and AI logic."""

from __future__ import annotations

import math
import random
from typing import Optional, Tuple

from game.config import (
    AI_MAX_Y,
    AI_MIN_Y,
    COURT_MAX_X,
    ENERGY_CHARGED_BONUS,
    ENERGY_PER_HIT,
    ENERGY_STAR_BONUS,
    FLOOR_Z,
    ITEM_FIRE,
    ITEM_LIGHTNING,
    ITEM_MUSHROOM,
    ITEM_STAR,
    MAX_ENERGY,
    PLAYER_MAX_Y,
    PLAYER_MIN_Y,
    SHOT_FLAT,
    SHOT_LOB,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
    CharacterSpec,
    DifficultySpec,
)
from game.physics import Ball, StarSpot


class CharacterEntity:
    """Shared state and kinematics for both Player and AI characters."""

    BASE_SPEED = 1.68
    BASE_REACH_X = 0.30
    CAMERA_REACH_X = 0.35
    BASE_REACH_Y = 0.35

    def __init__(self, spec: CharacterSpec, side: str) -> None:
        self.spec = spec
        self.side = side  # "player" or "ai"
        self.x: float = 0.0
        self.y: float = 1.02 if side == "player" else -1.02
        self.vx: float = 0.0
        self.vy: float = 0.0

        # Mario Tennis gauges & animations
        self.energy: float = 0.0
        self.charge: float = 0.0
        self.charging_shot: Optional[str] = None
        self.swing_timer: float = 0.0
        self.swing_duration: float = 0.24
        self.swing_dir: float = 1.0  # +1 forehand (right), -1 backhand (left)
        self.last_shot_type: str = SHOT_TOPSPIN
        self.walk_phase: float = 0.0
        self.knockback_timer: float = 0.0

        # Power-Up timers
        self.mushroom_timer: float = 0.0
        self.lightning_timer: float = 0.0
        self.star_timer: float = 0.0
        self.has_fire_buff: bool = False

    def reset_for_point(self, is_server: bool = False) -> None:
        self.x = 0.0
        self.y = 1.02 if self.side == "player" else -1.02
        self.vx = 0.0
        self.vy = 0.0
        self.charge = 0.0
        self.charging_shot = None
        self.swing_timer = 0.0
        self.knockback_timer = 0.0

    def reset_for_match(self) -> None:
        self.reset_for_point()
        self.energy = 0.0
        self.mushroom_timer = 0.0
        self.lightning_timer = 0.0
        self.star_timer = 0.0
        self.has_fire_buff = False

    def apply_item(self, item_kind: str, opponent: "CharacterEntity") -> None:
        if item_kind == ITEM_MUSHROOM:
            self.mushroom_timer = 8.0
        elif item_kind == ITEM_LIGHTNING:
            opponent.lightning_timer = 6.0
        elif item_kind == ITEM_FIRE:
            self.has_fire_buff = True
        elif item_kind == ITEM_STAR:
            self.star_timer = 7.0

    def consume_fire_buff(self) -> bool:
        if self.has_fire_buff:
            self.has_fire_buff = False
            return True
        return False

    def effective_speed(self) -> float:
        mult = self.spec.speed
        if self.star_timer > 0.0:
            mult *= 1.24
        if self.lightning_timer > 0.0:
            mult *= 0.78
        if self.charging_shot is not None:
            mult *= 0.76
        return self.BASE_SPEED * mult

    def effective_reach_x(self, camera_assist: bool = False) -> float:
        base = self.CAMERA_REACH_X if camera_assist else self.BASE_REACH_X
        mult = self.spec.reach
        if self.mushroom_timer > 0.0:
            mult *= 1.44
        if self.lightning_timer > 0.0:
            mult *= 0.76
        return base * mult

    def visual_scale(self) -> float:
        if self.mushroom_timer > 0.0:
            return 1.24
        if self.lightning_timer > 0.0:
            return 0.80
        return 1.0

    def update_timers(self, dt: float) -> None:
        if self.mushroom_timer > 0.0:
            self.mushroom_timer = max(0.0, self.mushroom_timer - dt)
        if self.lightning_timer > 0.0:
            self.lightning_timer = max(0.0, self.lightning_timer - dt)
        if self.star_timer > 0.0:
            self.star_timer = max(0.0, self.star_timer - dt)
        if self.swing_timer > 0.0:
            self.swing_timer = max(0.0, self.swing_timer - dt)
        if self.knockback_timer > 0.0:
            self.knockback_timer = max(0.0, self.knockback_timer - dt)
        if self.charging_shot is not None:
            self.charge = min(1.0, self.charge + dt / 0.62)

    def move_keyboard(self, dx: float, dy: float, dt: float) -> None:
        if self.knockback_timer > 0.0:
            return
        spd = self.effective_speed()
        mag = math.hypot(dx, dy)
        if mag > 1e-4:
            dx /= mag
            dy /= mag
        target_vx = dx * spd
        target_vy = dy * spd
        accel = min(1.0, dt * 16.0)
        self.vx += (target_vx - self.vx) * accel
        self.vy += (target_vy - self.vy) * accel
        self.x += self.vx * dt
        self.y += self.vy * dt
        self._clamp_bounds()
        move_mag = math.hypot(self.vx, self.vy)
        if move_mag > 0.08:
            self.walk_phase += dt * move_mag * 7.5

    def move_toward(
        self,
        target_x: float,
        target_y: float,
        dt: float,
        speed_factor: float = 1.0,
        snap_gain: float = 12.0,
    ) -> None:
        if self.knockback_timer > 0.0:
            return
        dx = target_x - self.x
        dy = target_y - self.y
        dist = math.hypot(dx, dy)
        max_step = self.effective_speed() * speed_factor * dt
        if dist <= 1e-4:
            self.vx *= max(0.0, 1.0 - dt * 10.0)
            self.vy *= max(0.0, 1.0 - dt * 10.0)
            return
        step = min(dist, max(max_step * 0.5, min(max_step, dist * min(1.0, dt * snap_gain))))
        self.vx = (dx / dist) * (step / max(dt, 1e-4))
        self.vy = (dy / dist) * (step / max(dt, 1e-4))
        self.x += (dx / dist) * step
        self.y += (dy / dist) * step
        self._clamp_bounds()
        if dist > 0.02:
            self.walk_phase += dt * min(self.effective_speed(), dist * 6.0) * 6.5

    def _clamp_bounds(self) -> None:
        self.x = max(-COURT_MAX_X, min(COURT_MAX_X, self.x))
        if self.side == "player":
            self.y = max(PLAYER_MIN_Y, min(PLAYER_MAX_Y, self.y))
        else:
            self.y = max(AI_MIN_Y, min(AI_MAX_Y, self.y))

    def is_on_star_spot(self, star_spot: Optional[StarSpot]) -> bool:
        if star_spot is None or star_spot.side != self.side:
            return False
        return math.hypot(self.x - star_spot.x, self.y - star_spot.y) <= star_spot.radius + 0.14

    def can_hit_ball(self, ball: Ball, camera_assist: bool = False) -> bool:
        if not ball.active or ball.target_side != self.side:
            return False
        if self.side == "player":
            if ball.vy <= 0.0 or ball.y < 0.20:
                return False
        else:
            if ball.vy >= 0.0 or ball.y > -0.20:
                return False
        if ball.is_serve and ball.bounces_on_receiver < 1:
            return False
        if ball.z < FLOOR_Z + 0.03 or ball.z > 0.52:
            return False

        dx = abs(ball.x - self.x)
        dy = abs(ball.y - self.y)
        return dx <= self.effective_reach_x(camera_assist) and dy <= self.BASE_REACH_Y

    def trigger_swing(self, shot_type: str, ball_x: float) -> None:
        self.swing_timer = self.swing_duration
        self.last_shot_type = shot_type
        self.swing_dir = 1.0 if ball_x >= self.x else -1.0

    def add_hit_energy(self, charge_used: float, on_star_spot: bool) -> None:
        gain = ENERGY_PER_HIT
        if charge_used >= 0.55:
            gain += ENERGY_CHARGED_BONUS
        if on_star_spot:
            gain += ENERGY_STAR_BONUS
        self.energy = min(MAX_ENERGY, self.energy + gain)


class AIController:
    """Smart, difficulty-scaled AI rival inspired by Mario Tennis opponents."""

    def __init__(self, difficulty: DifficultySpec, seed: int = 99) -> None:
        self.difficulty = difficulty
        self._rng = random.Random(seed)
        self._reaction_elapsed: float = 0.0
        self._last_ball_hitter: str = ""
        self._aim_choice: float = 0.0
        self._shot_choice: str = SHOT_TOPSPIN
        self._shot_depth: int = 0
        self._wants_charge: bool = False

    def reset_for_point(self) -> None:
        self._reaction_elapsed = 0.0
        self._last_ball_hitter = ""
        self._aim_choice = 0.0
        self._shot_choice = SHOT_TOPSPIN
        self._shot_depth = 0
        self._wants_charge = False

    def _plan_return(self, ai: CharacterEntity, player: CharacterEntity, star_spot: Optional[StarSpot]) -> None:
        # Aim away from player's current X scaled by difficulty spread
        away_sign = -1.0 if player.x >= 0.0 else 1.0
        spread = self.difficulty.aim_spread
        self._aim_choice = away_sign * self._rng.uniform(0.35 * spread, 0.92 * spread)
        if self._rng.random() < 0.25:
            self._aim_choice = self._rng.uniform(-0.65 * spread, 0.65 * spread)

        on_star = ai.is_on_star_spot(star_spot)
        if self.difficulty.special_use and ai.energy >= MAX_ENERGY and self._rng.random() < 0.72:
            self._shot_choice = SHOT_SPECIAL
            self._shot_depth = 1
        elif on_star:
            self._shot_choice = SHOT_FLAT
            self._shot_depth = 1
        elif player.y < 0.65 and self._rng.random() < 0.45:
            # Player rushed forward -> Lob over them!
            self._shot_choice = SHOT_LOB
            self._shot_depth = 1
        else:
            r = self._rng.random()
            if r < 0.42:
                self._shot_choice = SHOT_TOPSPIN
                self._shot_depth = 0
            elif r < 0.72:
                self._shot_choice = SHOT_SLICE
                self._shot_depth = 0
            elif r < 0.88:
                self._shot_choice = SHOT_FLAT
                self._shot_depth = 0
            else:
                # Tricky Drop Shot when difficulty is Normal/Hard
                self._shot_choice = SHOT_LOB
                self._shot_depth = -1 if self.difficulty.id != "easy" else 1

        self._wants_charge = self._rng.random() < self.difficulty.charge_chance

    def update(
        self,
        dt: float,
        ai: CharacterEntity,
        player: CharacterEntity,
        ball: Ball,
        star_spot: Optional[StarSpot],
    ) -> Optional[Tuple[str, float, float, int]]:
        """Update AI positioning & charging; return (shot_type, charge, aim_x, depth) if striking."""
        if not ball.active:
            ai.charging_shot = None
            ai.charge = 0.0
            ai.move_toward(0.0, -1.00, dt, speed_factor=self.difficulty.ai_speed)
            return None

        if ball.target_side == "ai" and ball.vy < 0.0:
            if self._last_ball_hitter != "player":
                self._last_ball_hitter = "player"
                self._reaction_elapsed = 0.0
                self._plan_return(ai, player, star_spot)

            self._reaction_elapsed += dt
            if self._reaction_elapsed < self.difficulty.reaction_delay:
                return None

            # Intercept target: Star Spot if present and Normal/Hard, else predicted landing / ball trajectory
            tx, ty = ball.predicted_landing
            if star_spot is not None and star_spot.side == "ai" and self.difficulty.id != "easy":
                tx, ty = star_spot.x, star_spot.y

            # Choose optimal Y behind bounce (or at bounce for short drop shot)
            intercept_y = max(AI_MIN_Y + 0.04, min(AI_MAX_Y - 0.02, ty - 0.14))
            if ball.bounces_on_receiver >= 1 and ball.y < ty:
                # Track live ball once it passed predicted bounce
                intercept_x = ball.x + ball.vx * 0.08
                intercept_y = max(AI_MIN_Y + 0.04, min(AI_MAX_Y, ball.y - 0.06))
            else:
                intercept_x = tx

            dist_to_target = math.hypot(intercept_x - ai.x, intercept_y - ai.y)
            if self._wants_charge and dist_to_target < 0.18 and ai.charging_shot is None:
                ai.charging_shot = self._shot_choice

            ai.move_toward(intercept_x, intercept_y, dt, speed_factor=self.difficulty.ai_speed)

            if ai.can_hit_ball(ball, camera_assist=False):
                # Strike cleanly when ball reaches optimal plane near AI or is dropping low
                should_strike = (ball.y <= ai.y + 0.14) or (ball.bounces_on_receiver >= 1 and ball.vz < 0.0 and ball.z < 0.14)
                if should_strike:
                    shot = self._shot_choice
                    used_charge = ai.charge
                    ai.charging_shot = None
                    ai.charge = 0.0
                    return (shot, used_charge, self._aim_choice, self._shot_depth)
        else:
            # Recover gracefully toward center baseline when player is receiving
            self._last_ball_hitter = "ai"
            ai.charging_shot = None
            ai.charge = 0.0
            recover_x = max(-0.35, min(0.35, ball.x * 0.28))
            ai.move_toward(recover_x, -1.00, dt, speed_factor=self.difficulty.ai_speed * 0.78)

        return None
