"""2.5D Ping-Pong + Mario Tennis physics engine, shot solver, Star Spots, and Power-Ups."""

from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import List, Optional, Tuple

from game.config import (
    FLOOR_Z,
    ITEM_FIRE,
    ITEM_LIGHTNING,
    ITEM_MUSHROOM,
    ITEM_STAR,
    NET_HEIGHT,
    SHOT_FLAT,
    SHOT_LOB,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
    TABLE_HALF_LENGTH,
    TABLE_HALF_WIDTH,
)


@dataclass
class StarSpot:
    """Glowing Mario-Tennis style Star Spot granting a Star Smash on return."""

    x: float
    y: float
    side: str  # "player" or "ai"
    radius: float = 0.27
    pulse: float = 0.0


@dataclass
class PowerUpItem:
    """Floating Mario-style item orb hovering over the mid-court."""

    kind: str
    x: float
    y: float
    z: float = 0.22
    radius: float = 0.25
    bob_phase: float = 0.0


@dataclass
class PhysicsEvent:
    kind: str  # "bounce", "point_end", "item_collected", "net_clip"
    x: float = 0.0
    y: float = 0.0
    z: float = 0.0
    shot_type: str = SHOT_TOPSPIN
    winner: str = ""
    reason: str = ""
    item_kind: str = ""
    collector: str = ""


class Ball:
    """Represents the ping-pong ball in 2.5D logical court space."""

    def __init__(self) -> None:
        self.x: float = 0.0
        self.y: float = 0.85
        self.z: float = 0.20
        self.vx: float = 0.0
        self.vy: float = 0.0
        self.vz: float = 0.0
        self.ax_curve: float = 0.0
        self.gravity: float = 3.0
        self.bounce_factor: float = 0.72
        self.post_bounce_speed_mult: float = 1.0
        self.shot_type: str = SHOT_TOPSPIN
        self.last_hitter: str = "player"
        self.target_side: str = "ai"
        self.bounces_on_receiver: int = 0
        self.is_serve: bool = False
        self.is_star_smash: bool = False
        self.is_fire_shot: bool = False
        self.predicted_landing: Tuple[float, float] = (0.0, -0.75)
        self.active: bool = False
        self.spin_angle: float = 0.0


class CourtPhysics:
    """Manages ball kinematics, bounces, Star Spots, and optional Power-Up orbs."""

    def __init__(self, items_enabled: bool = True, seed: int = 7) -> None:
        self.ball = Ball()
        self.star_spot: Optional[StarSpot] = None
        self.powerup: Optional[PowerUpItem] = None
        self.items_enabled: bool = items_enabled
        self.rally_timer: float = 0.0
        self._next_item_time: float = 7.5
        self._rng = random.Random(seed)

    def reset_for_serve(self, server: str) -> None:
        self.ball = Ball()
        self.ball.last_hitter = server
        self.ball.target_side = "ai" if server == "player" else "player"
        self.ball.x = 0.0
        self.ball.y = 0.96 if server == "player" else -0.96
        self.ball.z = 0.24
        self.ball.active = False
        self.star_spot = None
        self.powerup = None
        self.rally_timer = 0.0
        self._next_item_time = 6.5

    def launch_shot(
        self,
        hitter: str,
        shot_type: str,
        charge: float = 0.0,
        aim_x: float = 0.0,
        aim_depth: int = 0,
        power_mult: float = 1.0,
        spin_mult: float = 1.0,
        on_star_spot: bool = False,
        is_serve: bool = False,
        fire_buff: bool = False,
        star_buff: bool = False,
    ) -> Tuple[float, float]:
        """Compute exact kinematic arc so shot clears the net and lands cleanly."""
        b = self.ball
        receiver = "ai" if hitter == "player" else "player"
        sign_y = -1.0 if hitter == "player" else 1.0
        charge = max(0.0, min(1.0, charge))
        if star_buff:
            charge = max(charge, 0.9)

        # Target lateral X inside safe table bounds
        aim_x_clamped = max(-1.0, min(1.0, aim_x))
        target_x = aim_x_clamped * 0.80
        if is_serve:
            target_x = aim_x_clamped * 0.68

        # Defaults per shot type
        speed_boost = (1.0 + 0.24 * charge) * (0.85 + 0.15 * power_mult)
        if fire_buff:
            speed_boost *= 1.18
        if star_buff:
            speed_boost *= 1.10

        curve_dir = 1.0 if aim_x_clamped >= 0 else -1.0
        if abs(aim_x_clamped) < 0.12:
            curve_dir = -1.0 if b.x >= 0 else 1.0

        if is_serve:
            target_y = 0.72 * sign_y
            flight_t = 0.72 / max(0.92, min(1.22, speed_boost))
            gravity = 3.1
            ax_curve = 0.0
            bounce_factor = 0.72
            post_bounce_mult = 1.04
            min_net_clear = 0.055
            star_worthy = False
        elif shot_type == SHOT_SPECIAL:
            target_y = 0.82 * sign_y
            flight_t = 0.37 / (0.95 + 0.10 * power_mult)
            gravity = 2.8
            ax_curve = curve_dir * 0.65 * spin_mult
            bounce_factor = 0.76
            post_bounce_mult = 1.16
            min_net_clear = 0.042
            star_worthy = False
        elif shot_type == SHOT_TOPSPIN:
            target_y = (0.86 if aim_depth > 0 else 0.74) * sign_y
            flight_t = 0.63 / speed_boost
            gravity = 3.9
            ax_curve = 0.0
            bounce_factor = 0.78
            post_bounce_mult = 1.22
            min_net_clear = 0.055
            star_worthy = charge < 0.22 and not fire_buff
        elif shot_type == SHOT_SLICE:
            target_y = (0.68 if aim_depth >= 0 else 0.52) * sign_y
            flight_t = 0.73 / speed_boost
            gravity = 2.55
            ax_curve = curve_dir * (1.35 + 0.45 * charge) * spin_mult
            bounce_factor = 0.56
            post_bounce_mult = 0.92
            min_net_clear = 0.05
            star_worthy = charge < 0.25 and not fire_buff
        elif shot_type == SHOT_LOB:
            if aim_depth < 0:
                # Tricky Drop Shot right behind the net!
                target_y = 0.30 * sign_y
                flight_t = 0.68
                gravity = 3.2
                ax_curve = curve_dir * 0.25
                bounce_factor = 0.46
                post_bounce_mult = 0.72
                min_net_clear = 0.05
                star_worthy = False
            else:
                # High Lob over net-rusher
                target_y = 0.86 * sign_y
                flight_t = 0.96
                gravity = 3.4
                ax_curve = 0.0
                bounce_factor = 0.82
                post_bounce_mult = 0.94
                min_net_clear = 0.26
                star_worthy = True
        else:
            # SHOT_FLAT (or Star Smash if standing on Star Spot!)
            target_y = 0.80 * sign_y
            base_t = 0.42 if on_star_spot else 0.50
            flight_t = base_t / speed_boost
            gravity = 2.95
            ax_curve = 0.0
            bounce_factor = 0.72
            post_bounce_mult = 1.12 if on_star_spot else 1.05
            min_net_clear = 0.038
            star_worthy = False

        flight_t = max(0.30, min(1.08, flight_t))

        # Ensure lateral landing stays comfortably on the table even with curve
        target_x = max(-0.84, min(0.84, target_x))

        # Solve initial velocities from (b.x, b.y, b.z) -> (target_x, target_y, 0.0) in flight_t
        vy = (target_y - b.y) / flight_t
        vx = (target_x - b.x - 0.5 * ax_curve * (flight_t ** 2)) / flight_t

        # Verify net clearance at y = 0.0 if crossing the net
        if (b.y > 0.0 and target_y < 0.0) or (b.y < 0.0 and target_y > 0.0):
            t_net = -b.y / vy
            if 0.02 < t_net < flight_t - 0.02:
                denom = 0.5 * t_net * (flight_t - t_net)
                if denom > 1e-5:
                    z_required = NET_HEIGHT + min_net_clear
                    z_current = b.z * (1.0 - t_net / flight_t) + gravity * denom
                    if z_current < z_required:
                        gravity = (z_required - b.z * (1.0 - t_net / flight_t)) / denom

        vz = (-b.z + 0.5 * gravity * (flight_t ** 2)) / flight_t

        b.vx = vx
        b.vy = vy
        b.vz = vz
        b.ax_curve = ax_curve
        b.gravity = gravity
        b.bounce_factor = bounce_factor
        b.post_bounce_speed_mult = post_bounce_mult
        b.shot_type = shot_type
        b.last_hitter = hitter
        b.target_side = receiver
        b.bounces_on_receiver = 0
        b.is_serve = is_serve
        b.is_star_smash = bool(on_star_spot and shot_type == SHOT_FLAT)
        b.is_fire_shot = fire_buff
        b.predicted_landing = (target_x, target_y)
        b.active = True

        # Manage Star Spot on receiver's half
        if self.star_spot is not None and self.star_spot.side == hitter:
            # Hitter consumed or missed their side's star spot
            self.star_spot = None
        if star_worthy and not is_serve:
            self.star_spot = StarSpot(x=target_x, y=target_y, side=receiver)

        return target_x, target_y

    def _spawn_random_powerup(self) -> None:
        kinds = [ITEM_MUSHROOM, ITEM_LIGHTNING, ITEM_FIRE, ITEM_STAR]
        kind = self._rng.choice(kinds)
        self.powerup = PowerUpItem(
            kind=kind,
            x=self._rng.uniform(-0.62, 0.62),
            y=self._rng.uniform(-0.24, 0.24),
            z=0.23,
        )

    def update(self, dt: float) -> List[PhysicsEvent]:
        """Step physics using 4 sub-steps for crisp collision accuracy."""
        events: List[PhysicsEvent] = []
        if self.star_spot is not None:
            self.star_spot.pulse += dt * 5.0
        if self.powerup is not None:
            self.powerup.bob_phase += dt * 3.5

        b = self.ball
        if not b.active:
            return events

        self.rally_timer += dt
        if self.items_enabled and self.powerup is None and self.rally_timer >= self._next_item_time:
            self._spawn_random_powerup()
            self._next_item_time = self.rally_timer + self._rng.uniform(8.0, 12.0)

        substeps = 4
        sub_dt = dt / substeps

        for _ in range(substeps):
            b.x += b.vx * sub_dt
            b.y += b.vy * sub_dt
            b.z += b.vz * sub_dt
            b.vx += b.ax_curve * sub_dt
            b.vz -= b.gravity * sub_dt
            b.spin_angle += dt * 10.0 / substeps

            # Check Power-Up pickup
            if self.powerup is not None:
                p = self.powerup
                pz = p.z + math.sin(p.bob_phase) * 0.03
                dist = ((b.x - p.x) ** 2 + (b.y - p.y) ** 2 + (b.z - pz) ** 2) ** 0.5
                if dist <= p.radius:
                    events.append(
                        PhysicsEvent(
                            kind="item_collected",
                            x=p.x,
                            y=p.y,
                            z=pz,
                            item_kind=p.kind,
                            collector=b.last_hitter,
                        )
                    )
                    self.powerup = None

            # Table surface bounce check
            on_table_xy = (
                abs(b.x) <= TABLE_HALF_WIDTH + 0.035
                and abs(b.y) <= TABLE_HALF_LENGTH + 0.035
            )
            if b.z <= 0.0 and b.vz < 0.0 and on_table_xy:
                bounce_side = "player" if b.y >= 0.0 else "ai"
                if bounce_side != b.last_hitter:
                    b.bounces_on_receiver += 1
                    b.z = 0.002
                    b.vz = max(0.74, abs(b.vz) * b.bounce_factor)
                    b.vy *= b.post_bounce_speed_mult
                    b.ax_curve *= 0.35
                    events.append(
                        PhysicsEvent(
                            kind="bounce",
                            x=b.x,
                            y=b.y,
                            z=0.0,
                            shot_type=b.shot_type,
                        )
                    )
                    if b.bounces_on_receiver >= 2:
                        b.active = False
                        events.append(
                            PhysicsEvent(
                                kind="point_end",
                                x=b.x,
                                y=b.y,
                                z=0.0,
                                winner=b.last_hitter,
                                reason="2 quiques!",
                            )
                        )
                        return events
                else:
                    # Bounced on hitter's own side (only possible on wild blocks)
                    b.active = False
                    receiver = "ai" if b.last_hitter == "player" else "player"
                    events.append(
                        PhysicsEvent(
                            kind="point_end",
                            x=b.x,
                            y=b.y,
                            z=0.0,
                            winner=receiver,
                            reason="Bola na própria mesa!",
                        )
                    )
                    return events

            # Floor / Out-of-bounds termination
            if b.z <= FLOOR_Z or abs(b.y) > 1.56 or abs(b.x) > 1.72:
                b.active = False
                if b.bounces_on_receiver >= 1:
                    winner = b.last_hitter
                    reason = "Ponto!" if b.is_serve else "Ponto vencedor!"
                else:
                    winner = "ai" if b.last_hitter == "player" else "player"
                    reason = "Bola fora!"
                events.append(
                    PhysicsEvent(
                        kind="point_end",
                        x=b.x,
                        y=b.y,
                        z=max(0.0, b.z),
                        winner=winner,
                        reason=reason,
                    )
                )
                return events

        return events
