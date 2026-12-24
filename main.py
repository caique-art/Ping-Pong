"""Main entry point and 60 FPS match engine for Super Ping-Pong Tennis."""

from __future__ import annotations

import argparse
import math
import sys
from typing import Dict, Optional, Tuple

try:
    import pygame

    HAS_PYGAME = True
except Exception:
    pygame = None  # type: ignore[assignment]
    HAS_PYGAME = False

from game.camera_controller import CameraController
from game.config import (
    CAMERA_MODES,
    CHARACTERS,
    COL_GOLD,
    CONTROL_CAMERA,
    CONTROL_HYBRID,
    CONTROL_KEYBOARD,
    CONTROL_MODES,
    DEFAULT_POINTS_TO_WIN,
    DIFFICULTIES,
    FPS,
    ICON_PNG_PATH,
    ITEM_INFO,
    MAX_ENERGY,
    POINT_OPTIONS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SHOT_COLORS,
    SHOT_FLAT,
    SHOT_LABELS_PT,
    SHOT_LOB,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
    TITLE,
)
from game.entities import AIController, CharacterEntity
from game.physics import CourtPhysics

if HAS_PYGAME:
    from game.audio import SoundManager
    from game.effects import EffectsManager

    SHOT_KEY_MAP: Dict[int, str] = {
        pygame.K_j: SHOT_TOPSPIN,
        pygame.K_z: SHOT_TOPSPIN,
        pygame.K_k: SHOT_SLICE,
        pygame.K_x: SHOT_SLICE,
        pygame.K_l: SHOT_FLAT,
        pygame.K_c: SHOT_FLAT,
        pygame.K_i: SHOT_LOB,
        pygame.K_v: SHOT_LOB,
    }
    # Standard Xbox / PlayStation / Switch Pro button mapping via pygame.joystick
    GAMEPAD_SHOT_BUTTONS: Dict[int, str] = {
        0: SHOT_TOPSPIN,   # A / Cross
        1: SHOT_SLICE,     # B / Circle
        2: SHOT_FLAT,      # X / Square
        3: SHOT_LOB,       # Y / Triangle
    }
    GAMEPAD_BTN_AUTO_SWING = 4  # LB / L1
    GAMEPAD_BTN_SPECIAL = 5     # RB / R1
    GAMEPAD_BTN_PAUSE = 7       # Start / Options (common on Xbox/XInput)
    GAMEPAD_BTN_START_ALT = 9   # Start / Options (common on DirectInput/PlayStation)
    GAMEPAD_DEADZONE = 0.22
else:
    SoundManager = None  # type: ignore[assignment]
    EffectsManager = None  # type: ignore[assignment]
    SHOT_KEY_MAP = {}
    GAMEPAD_SHOT_BUTTONS = {}
    GAMEPAD_BTN_AUTO_SWING = 4
    GAMEPAD_BTN_SPECIAL = 5
    GAMEPAD_BTN_PAUSE = 7
    GAMEPAD_BTN_START_ALT = 9
    GAMEPAD_DEADZONE = 0.22


def compute_server(score_player: int, score_ai: int, points_to_win: int) -> str:
    """Table-tennis serve rotation: every 2 points, or every 1 point in deuce."""
    total = score_player + score_ai
    if score_player >= points_to_win - 1 and score_ai >= points_to_win - 1:
        return "player" if (total % 2 == 0) else "ai"
    return "player" if ((total // 2) % 2 == 0) else "ai"


def is_match_over(score_player: int, score_ai: int, points_to_win: int) -> Optional[str]:
    """Return 'player' or 'ai' when match target is reached with a 2-point lead."""
    if max(score_player, score_ai) >= points_to_win and abs(score_player - score_ai) >= 2:
        return "player" if score_player > score_ai else "ai"
    return None


class PingPongGame:
    """Coordinates screens, keyboard & webcam input, physics, AI, audio, and rendering."""

    def __init__(
        self,
        control_mode: str = CONTROL_KEYBOARD,
        camera_mode: str = CAMERA_MODES[0][0],
        camera_index: int = 0,
        difficulty_id: str = "normal",
        quick_start: bool = False,
        start_camera_thread: bool = True,
        renderer=None,
    ) -> None:
        self.screen_surface = pygame.display.get_surface()
        self.clock = pygame.time.Clock()
        self.audio = SoundManager()
        self.effects = EffectsManager()

        if renderer is None:
            from game.renderer import GameRenderer

            self.renderer = GameRenderer()
        else:
            self.renderer = renderer

        # Menu selections
        self.player_char_idx: int = 0
        self.ai_char_idx: int = 3  # Rei Koopa default rival!
        self.diff_idx: int = next(
            (i for i, d in enumerate(DIFFICULTIES) if d.id == difficulty_id), 1
        )
        self.control_idx: int = next(
            (i for i, (cid, _) in enumerate(CONTROL_MODES) if cid == control_mode), 0
        )
        self.cam_mode_idx: int = next(
            (i for i, (mid, _) in enumerate(CAMERA_MODES) if mid == camera_mode), 0
        )
        self.points_idx: int = POINT_OPTIONS.index(DEFAULT_POINTS_TO_WIN)
        self.items_enabled: bool = True

        # Camera controller (starts lazily if keyboard-only, or immediately if requested)
        need_cam_now = control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
        self.camera = CameraController(
            initial_mode=CAMERA_MODES[self.cam_mode_idx][0],
            camera_index=camera_index,
            start_thread=bool(start_camera_thread and need_cam_now),
        )
        self._sync_cam_mode_idx_from_controller()

        # Runtime state
        self.state: str = "menu"  # "menu", "playing", "paused", "calibration", "victory"
        self._calib_return_state: str = "menu"
        self.show_pip: bool = True
        self.auto_swing: bool = control_mode == CONTROL_CAMERA
        self.running: bool = True

        # Match objects
        self.physics = CourtPhysics(items_enabled=self.items_enabled)
        self.player = CharacterEntity(CHARACTERS[self.player_char_idx], "player")
        self.ai = CharacterEntity(CHARACTERS[self.ai_char_idx], "ai")
        self.ai_ctrl = AIController(DIFFICULTIES[self.diff_idx])

        # Match score & rally phase
        self.score_player: int = 0
        self.score_ai: int = 0
        self.server: str = "player"
        self.phase: str = "serve_wait"  # "serve_wait", "rally", "point_pause"
        self.phase_timer: float = 0.0
        self.banner_text: str = ""
        self.rally_hits: int = 0
        self.match_stats: Dict[str, int] = {
            "max_rally": 0,
            "aces": 0,
            "star_smashes": 0,
            "specials": 0,
        }
        self._held_shot_key: Optional[int] = None
        self._held_gamepad_btn: Optional[int] = None
        self._joysticks: Dict[int, object] = {}
        self._gamepad_rt_down: bool = False
        self._init_joysticks()
        self._player_won: bool = True

        if quick_start:
            self.start_match()

    def _init_joysticks(self) -> None:
        if not HAS_PYGAME or pygame is None:
            return
        try:
            if not pygame.joystick.get_init():
                pygame.joystick.init()
            self._joysticks.clear()
            for i in range(pygame.joystick.get_count()):
                joy = pygame.joystick.Joystick(i)
                joy.init()
                self._joysticks[joy.get_instance_id()] = joy
        except Exception:
            pass

    @property
    def gamepad_connected(self) -> bool:
        return len(self._joysticks) > 0

    def _get_gamepad_axes(self) -> Tuple[float, float]:
        """Read normalized (dx, dy) from connected gamepads (left stick + D-pad)."""
        dx, dy = 0.0, 0.0
        for joy in list(self._joysticks.values()):
            try:
                if joy.get_numaxes() >= 2:
                    ax = float(joy.get_axis(0))
                    ay = float(joy.get_axis(1))
                    if abs(ax) >= GAMEPAD_DEADZONE:
                        dx = ax
                    if abs(ay) >= GAMEPAD_DEADZONE:
                        dy = ay
                if joy.get_numhats() >= 1:
                    hx, hy = joy.get_hat(0)
                    if hx != 0:
                        dx = float(hx)
                    if hy != 0:
                        dy = float(-hy)  # hat y=+1 is UP, screen y=-1 is UP
                if abs(dx) > 0.0 or abs(dy) > 0.0:
                    break
            except Exception:
                continue
        return dx, dy

    def _start_or_fire_shot(self, shot: str, held_id: Optional[int] = None, is_gamepad: bool = False) -> None:
        if self.phase == "serve_wait" and self.server == "player":
            self._execute_player_serve(shot)
        elif self.phase == "rally":
            cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
            if self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                aim_x, aim_depth = self._get_aim_axes()
                self._execute_player_strike(shot, self.player.charge, aim_x, aim_depth)
            else:
                self.player.charging_shot = shot
                if is_gamepad:
                    self._held_gamepad_btn = held_id
                else:
                    self._held_shot_key = held_id

    def _release_held_shot(self, is_gamepad: bool = False) -> None:
        shot = self.player.charging_shot
        chg = self.player.charge
        self.player.charging_shot = None
        self.player.charge = 0.0
        if is_gamepad:
            self._held_gamepad_btn = None
        else:
            self._held_shot_key = None
        if self.phase == "rally" and shot is not None:
            cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
            if self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                aim_x, aim_depth = self._get_aim_axes()
                self._execute_player_strike(shot, chg, aim_x, aim_depth)

    def _sync_cam_mode_idx_from_controller(self) -> None:
        for i, (mid, _) in enumerate(CAMERA_MODES):
            if mid == self.camera.mode:
                self.cam_mode_idx = i
                break

    @property
    def control_mode(self) -> str:
        return CONTROL_MODES[self.control_idx][0]

    @property
    def points_to_win(self) -> int:
        return POINT_OPTIONS[self.points_idx]

    def _ensure_camera_running_if_needed(self) -> None:
        if self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID) or self.state == "calibration":
            self.camera.start()

    def start_match(self) -> None:
        if self.ai_char_idx == self.player_char_idx:
            # Pick distinct rival look if same slot
            pass
        self.player = CharacterEntity(CHARACTERS[self.player_char_idx], "player")
        self.ai = CharacterEntity(CHARACTERS[self.ai_char_idx], "ai")
        self.ai_ctrl = AIController(DIFFICULTIES[self.diff_idx])
        self.physics = CourtPhysics(items_enabled=self.items_enabled)
        self.effects.clear_all()

        self.score_player = 0
        self.score_ai = 0
        self.match_stats = {
            "max_rally": 0,
            "aces": 0,
            "star_smashes": 0,
            "specials": 0,
        }
        self.auto_swing = self.control_mode == CONTROL_CAMERA
        self._ensure_camera_running_if_needed()
        self._begin_point(is_first=True)
        self.state = "playing"

    def _begin_point(self, is_first: bool = False) -> None:
        self.server = compute_server(self.score_player, self.score_ai, self.points_to_win)
        self.player.reset_for_point(self.server == "player")
        self.ai.reset_for_point(self.server == "ai")
        self.ai_ctrl.reset_for_point()
        self.physics.reset_for_serve(self.server)
        self.effects.reset_rally()
        self.rally_hits = 0
        self._held_shot_key = None
        self.phase = "serve_wait"
        self.phase_timer = 0.0 if self.server == "player" else 0.85
        if self.server == "player":
            self.banner_text = "SUA VEZ DE SACAR! [Clique Esq / J / K / L]"
        else:
            self.banner_text = f"SAQUE DE {self.ai.spec.name.upper()}..."

    def _get_aim_axes(self) -> Tuple[float, int]:
        keys = pygame.key.get_pressed()
        aim_x = 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            aim_x -= 0.85
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            aim_x += 0.85

        aim_depth = 0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            aim_depth = -1
        elif keys[pygame.K_w] or keys[pygame.K_UP]:
            aim_depth = 1

        if aim_x == 0.0 or aim_depth == 0:
            gdx, gdy = self._get_gamepad_axes()
            if aim_x == 0.0 and abs(gdx) >= GAMEPAD_DEADZONE:
                aim_x = max(-0.85, min(0.85, gdx * 0.95))
            if aim_depth == 0:
                if gdy > 0.35:
                    aim_depth = -1
                elif gdy < -0.35:
                    aim_depth = 1

        if aim_x == 0.0 and self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID):
            # Subtle natural cross-court aim from current player side
            aim_x = -0.55 if self.player.x >= 0.1 else (0.55 if self.player.x <= -0.1 else 0.25)

        return aim_x, aim_depth

    def _execute_player_serve(self, shot_type: str = SHOT_TOPSPIN) -> None:
        if self.phase != "serve_wait" or self.server != "player":
            return
        b = self.physics.ball
        b.x = self.player.x
        b.y = self.player.y - 0.08
        b.z = 0.24
        aim_x, aim_depth = self._get_aim_axes()
        use_shot = SHOT_TOPSPIN if shot_type == SHOT_SPECIAL else shot_type
        self.physics.launch_shot(
            hitter="player",
            shot_type=use_shot,
            charge=0.25,
            aim_x=aim_x,
            aim_depth=aim_depth,
            power_mult=self.player.spec.power,
            spin_mult=self.player.spec.spin,
            is_serve=True,
        )
        self.player.trigger_swing(use_shot, b.x)
        self.audio.play(f"hit_{use_shot}")
        self.effects.spawn_hit_sparks(b.x, b.y, b.z, use_shot, count=8)
        self.phase = "rally"
        self.banner_text = ""

    def _execute_player_strike(
        self,
        shot_type: str,
        charge_used: float,
        aim_x: float,
        aim_depth: int,
    ) -> None:
        b = self.physics.ball
        incoming_special = b.shot_type == SHOT_SPECIAL
        on_star = self.player.is_on_star_spot(self.physics.star_spot)
        fire_buff = self.player.consume_fire_buff()
        star_buff = self.player.star_timer > 0.0

        if shot_type == SHOT_SPECIAL:
            if self.player.energy >= MAX_ENERGY:
                self.player.energy = 0.0
                self.match_stats["specials"] += 1
            else:
                shot_type = SHOT_TOPSPIN

        # Late block knockback when defending a Super Special uncharged
        late_block = (
            incoming_special
            and shot_type != SHOT_SPECIAL
            and charge_used < 0.45
            and not star_buff
        )
        if late_block:
            shot_type = SHOT_LOB
            aim_depth = 1
            self.player.knockback_timer = 0.28
            self.effects.trigger_shake(8.0, 0.18)
            self.effects.spawn_popup("DEFESA NO LIMITE!", self.player.x, self.player.y, 0.28, (255, 165, 64))
        elif incoming_special:
            self.effects.spawn_popup("CONTRA-ATAQUE!", self.player.x, self.player.y, 0.28, COL_GOLD, scale=1.2)

        if on_star and shot_type == SHOT_FLAT:
            self.match_stats["star_smashes"] += 1
            self.effects.trigger_hitstop(0.045)
            self.effects.trigger_shake(9.0, 0.18)
            self.effects.spawn_popup("SMASH ESTRELA!", b.x, b.y, b.z, COL_GOLD, scale=1.25)
            self.audio.play("hit_smash")
        elif shot_type == SHOT_SPECIAL:
            self.effects.trigger_hitstop(0.055)
            self.effects.trigger_shake(12.0, 0.22)
            self.effects.spawn_popup(
                f"{self.player.spec.special_name.upper()}!",
                b.x,
                b.y,
                b.z,
                COL_GOLD,
                scale=1.35,
            )
            self.audio.play(f"hit_{SHOT_SPECIAL}")
        else:
            if not late_block:
                lbl = "CURTINHA!" if (shot_type == SHOT_LOB and aim_depth < 0) else SHOT_LABELS_PT.get(shot_type, "")
                if charge_used >= 0.70 or fire_buff:
                    self.effects.spawn_popup(lbl, b.x, b.y, b.z, SHOT_COLORS.get(shot_type, COL_GOLD))
            self.audio.play(f"hit_{shot_type}")

        self.physics.launch_shot(
            hitter="player",
            shot_type=shot_type,
            charge=charge_used,
            aim_x=aim_x,
            aim_depth=aim_depth,
            power_mult=self.player.spec.power,
            spin_mult=self.player.spec.spin,
            on_star_spot=on_star,
            is_serve=False,
            fire_buff=fire_buff,
            star_buff=star_buff,
        )
        self.player.trigger_swing(shot_type, b.x)
        if shot_type != SHOT_SPECIAL:
            self.player.add_hit_energy(charge_used, on_star)
        self.effects.spawn_hit_sparks(
            b.x,
            b.y,
            b.z,
            shot_type,
            count=16 if (shot_type == SHOT_SPECIAL or on_star) else 10,
            big=(shot_type == SHOT_SPECIAL or on_star),
        )
        self.rally_hits += 1
        self.match_stats["max_rally"] = max(self.match_stats["max_rally"], self.rally_hits)

    def _execute_ai_strike(
        self,
        shot_type: str,
        charge_used: float,
        aim_x: float,
        aim_depth: int,
    ) -> None:
        b = self.physics.ball
        incoming_special = b.shot_type == SHOT_SPECIAL
        on_star = self.ai.is_on_star_spot(self.physics.star_spot)
        fire_buff = self.ai.consume_fire_buff()
        star_buff = self.ai.star_timer > 0.0

        if shot_type == SHOT_SPECIAL:
            if self.ai.energy >= MAX_ENERGY:
                self.ai.energy = 0.0
            else:
                shot_type = SHOT_TOPSPIN

        if incoming_special and shot_type != SHOT_SPECIAL and charge_used < 0.45 and not star_buff:
            shot_type = SHOT_LOB
            aim_depth = 1
            self.ai.knockback_timer = 0.25
            self.effects.spawn_popup("BLOQUEIO!", self.ai.x, self.ai.y, 0.25, (255, 165, 64))

        if shot_type == SHOT_SPECIAL:
            self.effects.trigger_hitstop(0.045)
            self.effects.trigger_shake(10.0, 0.20)
            self.effects.spawn_popup(f"{self.ai.spec.special_name.upper()}!", b.x, b.y, b.z, COL_GOLD, scale=1.25)
            self.audio.play(f"hit_{SHOT_SPECIAL}")
        elif on_star and shot_type == SHOT_FLAT:
            self.effects.trigger_shake(7.0, 0.14)
            self.audio.play("hit_smash")
        else:
            self.audio.play(f"hit_{shot_type}")

        self.physics.launch_shot(
            hitter="ai",
            shot_type=shot_type,
            charge=charge_used,
            aim_x=aim_x,
            aim_depth=aim_depth,
            power_mult=self.ai.spec.power,
            spin_mult=self.ai.spec.spin,
            on_star_spot=on_star,
            is_serve=False,
            fire_buff=fire_buff,
            star_buff=star_buff,
        )
        self.ai.trigger_swing(shot_type, b.x)
        if shot_type != SHOT_SPECIAL:
            self.ai.add_hit_energy(charge_used, on_star)
        self.effects.spawn_hit_sparks(b.x, b.y, b.z, shot_type, count=12 if shot_type == SHOT_SPECIAL else 8)
        if self.physics.star_spot is not None and self.physics.star_spot.side == "player":
            self.audio.play("star_spawn")
        self.rally_hits += 1
        self.match_stats["max_rally"] = max(self.match_stats["max_rally"], self.rally_hits)

    def _finish_point(self, winner: str, reason: str) -> None:
        if self.phase == "point_pause":
            return
        if self.rally_hits == 0:
            self.match_stats["aces"] += 1
        if winner == "player":
            self.score_player += 1
            self.audio.play("point_win")
            self.banner_text = f"PONTO SEU! ({reason})"
        else:
            self.score_ai += 1
            self.audio.play("point_lose")
            self.banner_text = f"PONTO DE {self.ai.spec.name.upper()}! ({reason})"
        self.phase = "point_pause"
        self.phase_timer = 1.25

    def step_gameplay(self, dt: float, keys_override=None) -> None:
        """Advance one simulation frame (usable both live and in unit tests)."""
        self.effects.update(dt)
        if self.effects.hitstop_timer > 0.0:
            return

        cam_state = self.camera.get_state()
        self.player.update_timers(dt)
        self.ai.update_timers(dt)

        keys = keys_override if keys_override is not None else pygame.key.get_pressed()

        # Player movement
        dx, dy = 0.0, 0.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            dx -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            dx += 1.0
        if keys[pygame.K_w] or keys[pygame.K_UP]:
            dy -= 1.0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            dy += 1.0

        manual_move = abs(dx) > 0.0 or abs(dy) > 0.0
        if not manual_move:
            gdx, gdy = self._get_gamepad_axes()
            if abs(gdx) > 0.0 or abs(gdy) > 0.0:
                dx, dy = gdx, gdy
                manual_move = True

        if manual_move:
            self.player.move_keyboard(dx, dy, dt)
        elif self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID) and cam_state.tracking:
            tgt_x = cam_state.target_x
            tgt_y = cam_state.target_y
            if not cam_state.depth_2d_enabled and self.phase == "rally":
                # Subtle comfortable depth assist for short drop shots or Star Spots
                spot = self.physics.star_spot
                if spot is not None and spot.side == "player" and abs(spot.x - self.player.x) < 0.45:
                    tgt_y = max(0.50, min(1.06, spot.y + 0.08))
                elif self.physics.ball.target_side == "player" and self.physics.ball.predicted_landing[1] < 0.50:
                    tgt_y = max(0.45, self.physics.ball.predicted_landing[1] + 0.12)
            self.player.move_toward(tgt_x, tgt_y, dt, speed_factor=1.35, snap_gain=16.0)
        else:
            self.player.move_keyboard(0.0, 0.0, dt)

        # Serve Wait Phase
        if self.phase == "serve_wait":
            if self.server == "player":
                self.physics.ball.x = self.player.x
                self.physics.ball.y = self.player.y - 0.08
                self.physics.ball.z = 0.24
                if (
                    self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
                    and cam_state.swing_triggered
                ):
                    self._execute_player_serve(cam_state.suggested_shot)
            else:
                self.phase_timer -= dt
                self.physics.ball.x = self.ai.x
                self.physics.ball.y = self.ai.y + 0.08
                self.physics.ball.z = 0.24
                if self.phase_timer <= 0.0:
                    self.physics.launch_shot(
                        hitter="ai",
                        shot_type=SHOT_TOPSPIN,
                        charge=0.25,
                        aim_x=0.35 if self.player.x < 0 else -0.35,
                        power_mult=self.ai.spec.power,
                        spin_mult=self.ai.spec.spin,
                        is_serve=True,
                    )
                    self.ai.trigger_swing(SHOT_TOPSPIN, self.physics.ball.x)
                    self.audio.play(f"hit_{SHOT_TOPSPIN}")
                    self.phase = "rally"
                    self.banner_text = ""
            return

        # Point End Pause
        if self.phase == "point_pause":
            self.phase_timer -= dt
            if self.phase_timer <= 0.0:
                champ = is_match_over(self.score_player, self.score_ai, self.points_to_win)
                if champ is not None:
                    self._player_won = champ == "player"
                    self.state = "victory"
                    if self._player_won:
                        self.effects.spawn_confetti(90)
                        self.audio.play("match_win")
                else:
                    self._begin_point()
            return

        # Rally Phase
        b = self.physics.ball
        events = self.physics.update(dt)
        if b.active:
            self.effects.add_trail_point(b.x, b.y, b.z, b.shot_type)

        for ev in events:
            if ev.kind == "bounce":
                self.audio.play("bounce")
                self.effects.spawn_bounce(ev.x, ev.y, ev.shot_type)
            elif ev.kind == "item_collected":
                self.audio.play("powerup")
                collector = self.player if ev.collector == "player" else self.ai
                opponent = self.ai if ev.collector == "player" else self.player
                collector.apply_item(ev.item_kind, opponent)
                label, col = ITEM_INFO.get(ev.item_kind, ("POWER-UP!", COL_GOLD))
                self.effects.spawn_popup(label, ev.x, ev.y, ev.z, col, scale=1.2)
            elif ev.kind == "point_end":
                self._finish_point(ev.winner, ev.reason)
                return

        # AI Update & Strike
        ai_action = self.ai_ctrl.update(dt, self.ai, self.player, b, self.physics.star_spot)
        if ai_action is not None:
            self._execute_ai_strike(*ai_action)

        # Player Strike Check (held charge release or auto-swing or camera flick)
        cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
        if self.player.can_hit_ball(b, camera_assist=cam_assist):
            aim_x, aim_depth = self._get_aim_axes()

            # 1. Held charge auto-fires when ball reaches prime strike plane so player doesn't whiff
            if self.player.charging_shot is not None:
                in_prime = (b.y >= self.player.y - 0.06) or (
                    b.bounces_on_receiver >= 1 and b.vz < 0.0 and b.z < 0.14
                )
                if in_prime:
                    shot = self.player.charging_shot
                    chg = self.player.charge
                    self.player.charging_shot = None
                    self.player.charge = 0.0
                    self._held_shot_key = None
                    self._execute_player_strike(shot, chg, aim_x, aim_depth)
                    return

            # 2. Camera fast swing strike anywhere in hit window
            if cam_assist and cam_state.swing_triggered:
                chosen = cam_state.suggested_shot
                if chosen == SHOT_SPECIAL and self.player.energy < MAX_ENERGY:
                    chosen = SHOT_FLAT if self.player.is_on_star_spot(self.physics.star_spot) else SHOT_TOPSPIN
                self._execute_player_strike(chosen, 0.35, aim_x, aim_depth)
                return

            # 3. Auto-Swing (Camera Mode comfort assist or Toggled with T)
            if self.auto_swing and self.player.charging_shot is None:
                in_prime = (b.y >= self.player.y - 0.05) or (
                    b.bounces_on_receiver >= 1 and b.vz < 0.0 and b.z < 0.14
                )
                if in_prime:
                    if cam_state.special_gesture and self.player.energy >= MAX_ENERGY:
                        chosen = SHOT_SPECIAL
                    elif self.player.is_on_star_spot(self.physics.star_spot):
                        chosen = SHOT_FLAT
                    elif cam_assist and cam_state.swing_speed > 0.65:
                        chosen = cam_state.suggested_shot
                        if chosen == SHOT_SPECIAL and self.player.energy < MAX_ENERGY:
                            chosen = SHOT_TOPSPIN
                    else:
                        chosen = SHOT_TOPSPIN if (self.rally_hits % 2 == 0) else SHOT_SLICE
                    self._execute_player_strike(chosen, 0.45, aim_x, aim_depth)
                    return

    def _open_calibration(self, return_state: str) -> None:
        self._calib_return_state = return_state
        self.camera.start()
        self.state = "calibration"

    def _handle_menu_click(self, pos: Tuple[int, int]) -> None:
        for name, rect in self.renderer.hitboxes.items():
            if not rect.collidepoint(pos):
                continue
            self.audio.play("menu_select")
            if name.startswith("char_"):
                self.player_char_idx = int(name.split("_")[1])
            elif name.startswith("ai_"):
                self.ai_char_idx = int(name.split("_")[1])
            elif name.startswith("diff_"):
                self.diff_idx = int(name.split("_")[1])
            elif name.startswith("ctrl_"):
                self.control_idx = int(name.split("_")[1])
                if self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID):
                    self.camera.start()
            elif name.startswith("cammode_"):
                self.cam_mode_idx = int(name.split("_")[1])
                self.camera.set_mode(CAMERA_MODES[self.cam_mode_idx][0])
                self._sync_cam_mode_idx_from_controller()
            elif name == "open_calib":
                self._open_calibration("menu")
            elif name == "open_web":
                from abrir_versao_web import launch_web_in_background

                launch_web_in_background(open_browser=True)
            elif name.startswith("pts_"):
                self.points_idx = int(name.split("_")[1])
            elif name == "toggle_items":
                self.items_enabled = not self.items_enabled
            elif name == "toggle_mute":
                self.audio.toggle_mute()
            elif name == "start_match":
                self.start_match()
            return

    def _handle_calibration_click(self, pos: Tuple[int, int]) -> None:
        if self.renderer.calib_video_rect and self.renderer.calib_video_rect.collidepoint(pos):
            vr = self.renderer.calib_video_rect
            u = (pos[0] - vr.x) / float(vr.width)
            v = (pos[1] - vr.y) / float(vr.height)
            if self.camera.sample_color_at(u, v):
                self._sync_cam_mode_idx_from_controller()
                self.audio.play("menu_select")
            return

        for name, rect in self.renderer.hitboxes.items():
            if not rect.collidepoint(pos):
                continue
            self.audio.play("menu_select")
            if name.startswith("cal_mode_"):
                mode = name.replace("cal_mode_", "")
                self.camera.set_mode(mode)
                self._sync_cam_mode_idx_from_controller()
            elif name == "cal_color":
                self.camera.cycle_color_preset()
            elif name == "cal_cam":
                self.camera.cycle_camera()
            elif name == "cal_sens_down":
                self.camera.adjust_sensitivity(-0.10)
            elif name == "cal_sens_up":
                self.camera.adjust_sensitivity(0.10)
            elif name == "cal_depth":
                self.camera.toggle_depth_2d()
            elif name == "cal_close":
                self.state = self._calib_return_state
            return

    def handle_events(self) -> None:
        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                self.running = False
                return

            # Gamepad hot-plug support
            if hasattr(pygame, "JOYDEVICEADDED") and ev.type == pygame.JOYDEVICEADDED:
                try:
                    joy = pygame.joystick.Joystick(ev.device_index)
                    joy.init()
                    self._joysticks[joy.get_instance_id()] = joy
                except Exception:
                    pass
                continue
            if hasattr(pygame, "JOYDEVICEREMOVED") and ev.type == pygame.JOYDEVICEREMOVED:
                self._joysticks.pop(ev.instance_id, None)
                continue

            # Gamepad D-pad navigation in menus
            if ev.type == pygame.JOYHATMOTION and self.state == "menu":
                hx, hy = ev.value
                if hx < 0:
                    self.player_char_idx = (self.player_char_idx - 1) % len(CHARACTERS)
                    self.audio.play("menu_move")
                elif hx > 0:
                    self.player_char_idx = (self.player_char_idx + 1) % len(CHARACTERS)
                    self.audio.play("menu_move")
                elif hy > 0:
                    self.diff_idx = (self.diff_idx - 1) % len(DIFFICULTIES)
                    self.audio.play("menu_move")
                elif hy < 0:
                    self.diff_idx = (self.diff_idx + 1) % len(DIFFICULTIES)
                    self.audio.play("menu_move")
                continue

            # Gamepad buttons (Xbox: A=0, B=1, X=2, Y=3, LB=4, RB=5, Start=7/9)
            if ev.type == pygame.JOYBUTTONDOWN:
                btn = ev.button
                if self.state == "menu":
                    if btn in (0, GAMEPAD_BTN_PAUSE, GAMEPAD_BTN_START_ALT):
                        self.audio.play("menu_select")
                        self.start_match()
                elif self.state == "calibration":
                    if btn in (0, 1, GAMEPAD_BTN_PAUSE, GAMEPAD_BTN_START_ALT):
                        self.state = self._calib_return_state
                elif self.state == "paused":
                    if btn in (0, 1, GAMEPAD_BTN_PAUSE, GAMEPAD_BTN_START_ALT):
                        self.state = "playing"
                    elif btn == 2:
                        self.start_match()
                    elif btn == 3:
                        self.state = "menu"
                elif self.state == "victory":
                    if btn in (0, GAMEPAD_BTN_PAUSE, GAMEPAD_BTN_START_ALT):
                        self.start_match()
                    elif btn == 1:
                        self.state = "menu"
                elif self.state == "playing":
                    if btn in (GAMEPAD_BTN_PAUSE, GAMEPAD_BTN_START_ALT):
                        self.state = "paused"
                    elif btn == GAMEPAD_BTN_AUTO_SWING:
                        self.auto_swing = not self.auto_swing
                    elif btn == GAMEPAD_BTN_SPECIAL:
                        shot = SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                        self._start_or_fire_shot(shot, btn, is_gamepad=True)
                    elif btn in GAMEPAD_SHOT_BUTTONS:
                        self._start_or_fire_shot(GAMEPAD_SHOT_BUTTONS[btn], btn, is_gamepad=True)
                continue

            if ev.type == pygame.JOYBUTTONUP:
                if self.state == "playing" and self._held_gamepad_btn == ev.button:
                    self._release_held_shot(is_gamepad=True)
                continue

            # Right trigger (RT / R2) as Special / Topspin shortcut
            if ev.type == pygame.JOYAXISMOTION and self.state == "playing" and ev.axis == 5:
                pressed = ev.value > 0.4
                if pressed and not self._gamepad_rt_down:
                    self._gamepad_rt_down = True
                    shot = SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                    self._start_or_fire_shot(shot, 105, is_gamepad=True)
                elif not pressed and self._gamepad_rt_down:
                    self._gamepad_rt_down = False
                    if self._held_gamepad_btn == 105:
                        self._release_held_shot(is_gamepad=True)
                continue

            # Global function keys
            if ev.type == pygame.KEYDOWN:
                if ev.key == pygame.K_F2:
                    self.camera.cycle_camera()
                    continue
                if ev.key == pygame.K_F4:
                    self.audio.toggle_mute()
                    continue

            if self.state == "menu":
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    self._handle_menu_click(ev.pos)
                elif ev.type == pygame.KEYDOWN:
                    if ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self.audio.play("menu_select")
                        self.start_match()
                    elif ev.key in (pygame.K_LEFT, pygame.K_a):
                        self.player_char_idx = (self.player_char_idx - 1) % len(CHARACTERS)
                        self.audio.play("menu_move")
                    elif ev.key in (pygame.K_RIGHT, pygame.K_d):
                        self.player_char_idx = (self.player_char_idx + 1) % len(CHARACTERS)
                        self.audio.play("menu_move")
                    elif ev.key == pygame.K_UP:
                        self.diff_idx = (self.diff_idx - 1) % len(DIFFICULTIES)
                        self.audio.play("menu_move")
                    elif ev.key in (pygame.K_DOWN, pygame.K_s):
                        self.diff_idx = (self.diff_idx + 1) % len(DIFFICULTIES)
                        self.audio.play("menu_move")
                    elif ev.key == pygame.K_w:
                        from abrir_versao_web import launch_web_in_background

                        self.audio.play("menu_select")
                        launch_web_in_background(open_browser=True)
                    elif ev.key == pygame.K_TAB or ev.key == pygame.K_c:
                        self._open_calibration("menu")
                    elif ev.key == pygame.K_m:
                        self.audio.toggle_mute()
                    elif ev.key == pygame.K_ESCAPE:
                        self.running = False

            elif self.state == "calibration":
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    self._handle_calibration_click(ev.pos)
                elif ev.type == pygame.KEYDOWN:
                    if ev.key in (pygame.K_ESCAPE, pygame.K_RETURN):
                        self.state = self._calib_return_state
                    elif ev.key == pygame.K_m:
                        self.camera.cycle_mode()
                        self._sync_cam_mode_idx_from_controller()
                    elif ev.key == pygame.K_n:
                        self.camera.cycle_color_preset()
                    elif ev.key == pygame.K_g:
                        self.camera.toggle_depth_2d()
                    elif ev.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                        self.camera.adjust_sensitivity(0.10)
                    elif ev.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                        self.camera.adjust_sensitivity(-0.10)

            elif self.state == "playing":
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    # Click inside bottom-right PiP camera preview samples color!
                    if (
                        self.show_pip
                        and self.renderer.pip_rect is not None
                        and self.renderer.pip_rect.collidepoint(ev.pos)
                    ):
                        pr = self.renderer.pip_rect
                        u = (ev.pos[0] - pr.x) / float(pr.width)
                        v = (ev.pos[1] - pr.y) / float(pr.height)
                        if self.camera.sample_color_at(u, v):
                            self._sync_cam_mode_idx_from_controller()
                    else:
                        if self.phase == "serve_wait" and self.server == "player":
                            self._execute_player_serve(SHOT_TOPSPIN)
                        elif self.phase == "rally":
                            shot = SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                            cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
                            if self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                                aim_x, aim_depth = self._get_aim_axes()
                                self._execute_player_strike(shot, self.player.charge, aim_x, aim_depth)
                            else:
                                self.player.charging_shot = shot
                                self._held_shot_key = -1
                elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                    if self._held_shot_key == -1:
                        shot = self.player.charging_shot
                        chg = self.player.charge
                        self.player.charging_shot = None
                        self.player.charge = 0.0
                        self._held_shot_key = None
                        cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
                        if shot is not None and self.phase == "rally" and self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                            aim_x, aim_depth = self._get_aim_axes()
                            self._execute_player_strike(shot, chg, aim_x, aim_depth)
                elif ev.type == pygame.KEYDOWN:
                    if ev.key == pygame.K_ESCAPE or ev.key == pygame.K_p:
                        self.state = "paused"
                    elif ev.key == pygame.K_TAB or ev.key == pygame.K_F1:
                        self._open_calibration("playing")
                    elif ev.key == pygame.K_F3:
                        self.show_pip = not self.show_pip
                    elif ev.key == pygame.K_t:
                        self.auto_swing = not self.auto_swing
                    elif ev.key == pygame.K_g:
                        self.camera.toggle_depth_2d()
                    elif ev.key == pygame.K_e:
                        if self.phase == "serve_wait" and self.server == "player":
                            self._execute_player_serve(SHOT_TOPSPIN)
                        elif self.phase == "rally":
                            cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
                            if self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                                aim_x, aim_depth = self._get_aim_axes()
                                self._execute_player_strike(
                                    SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN,
                                    self.player.charge,
                                    aim_x,
                                    aim_depth,
                                )
                            else:
                                self.player.charging_shot = (
                                    SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                                )
                                self._held_shot_key = ev.key
                    elif ev.key in SHOT_KEY_MAP:
                        shot = SHOT_KEY_MAP[ev.key]
                        if self.phase == "serve_wait" and self.server == "player":
                            self._execute_player_serve(shot)
                        elif self.phase == "rally":
                            cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
                            if self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                                aim_x, aim_depth = self._get_aim_axes()
                                self._execute_player_strike(shot, self.player.charge, aim_x, aim_depth)
                            else:
                                self.player.charging_shot = shot
                                self._held_shot_key = ev.key

                elif ev.type == pygame.KEYUP:
                    if self._held_shot_key is not None and ev.key == self._held_shot_key:
                        if self.phase == "rally" and self.player.charging_shot is not None:
                            shot = self.player.charging_shot
                            chg = self.player.charge
                            self.player.charging_shot = None
                            self.player.charge = 0.0
                            self._held_shot_key = None
                            cam_assist = self.control_mode in (CONTROL_CAMERA, CONTROL_HYBRID)
                            if self.player.can_hit_ball(self.physics.ball, camera_assist=cam_assist):
                                aim_x, aim_depth = self._get_aim_axes()
                                self._execute_player_strike(shot, chg, aim_x, aim_depth)
                        else:
                            self.player.charging_shot = None
                            self.player.charge = 0.0
                            self._held_shot_key = None

            elif self.state == "paused":
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    for name, rect in self.renderer.hitboxes.items():
                        if rect.collidepoint(ev.pos):
                            self.audio.play("menu_select")
                            if name == "pause_resume":
                                self.state = "playing"
                            elif name == "pause_calib":
                                self._open_calibration("paused")
                            elif name == "pause_restart":
                                self.start_match()
                            elif name == "pause_menu":
                                self.state = "menu"
                            break
                elif ev.type == pygame.KEYDOWN:
                    if ev.key in (pygame.K_ESCAPE, pygame.K_p):
                        self.state = "playing"
                    elif ev.key == pygame.K_c:
                        self._open_calibration("paused")
                    elif ev.key == pygame.K_r:
                        self.start_match()
                    elif ev.key == pygame.K_m:
                        self.state = "menu"

            elif self.state == "victory":
                if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                    for name, rect in self.renderer.hitboxes.items():
                        if rect.collidepoint(ev.pos):
                            self.audio.play("menu_select")
                            if name == "win_replay":
                                self.start_match()
                            elif name == "win_menu":
                                self.state = "menu"
                            break
                elif ev.type == pygame.KEYDOWN:
                    if ev.key in (pygame.K_RETURN, pygame.K_SPACE):
                        self.start_match()
                    elif ev.key in (pygame.K_m, pygame.K_ESCAPE):
                        self.state = "menu"

    def render(self, dt: float) -> None:
        if self.screen_surface is None:
            return
        cam_state = self.camera.get_state()
        if self.state == "menu":
            self.renderer.draw_main_menu(
                self.screen_surface,
                dt,
                self.player_char_idx,
                self.ai_char_idx,
                self.diff_idx,
                self.control_idx,
                self.cam_mode_idx,
                self.points_idx,
                self.items_enabled,
                self.audio.muted,
                cam_state,
            )
        elif self.state == "calibration":
            if self._calib_return_state in ("playing", "paused"):
                self.renderer.draw_gameplay(
                    self.screen_surface,
                    0.0,
                    self.player,
                    self.ai,
                    self.physics.ball,
                    self.physics.star_spot,
                    self.physics.powerup,
                    self.effects,
                    cam_state,
                    self.control_mode,
                    self.auto_swing,
                    self.show_pip,
                    self.score_player,
                    self.score_ai,
                    self.server,
                    self.points_to_win,
                    DIFFICULTIES[self.diff_idx].name,
                    self.clock.get_fps(),
                    self.banner_text,
                )
            else:
                self.renderer.draw_main_menu(
                    self.screen_surface,
                    0.0,
                    self.player_char_idx,
                    self.ai_char_idx,
                    self.diff_idx,
                    self.control_idx,
                    self.cam_mode_idx,
                    self.points_idx,
                    self.items_enabled,
                    self.audio.muted,
                    cam_state,
                )
            self.renderer.draw_calibration_modal(self.screen_surface, cam_state)
        else:
            self.renderer.draw_gameplay(
                self.screen_surface,
                dt if self.state == "playing" else 0.0,
                self.player,
                self.ai,
                self.physics.ball,
                self.physics.star_spot,
                self.physics.powerup,
                self.effects,
                cam_state,
                self.control_mode,
                self.auto_swing,
                self.show_pip,
                self.score_player,
                self.score_ai,
                self.server,
                self.points_to_win,
                DIFFICULTIES[self.diff_idx].name,
                self.clock.get_fps(),
                self.banner_text,
            )
            if self.state == "paused":
                self.renderer.draw_pause_overlay(self.screen_surface)
            elif self.state == "victory":
                self.renderer.draw_victory_overlay(
                    self.screen_surface,
                    self.effects,
                    self._player_won,
                    self.player.spec.name,
                    self.ai.spec.name,
                    self.score_player,
                    self.score_ai,
                    self.match_stats,
                )

        pygame.display.flip()

    def run(self) -> None:
        try:
            while self.running:
                dt = min(self.clock.tick(FPS) / 1000.0, 0.05)
                self.handle_events()
                if self.state == "playing":
                    self.step_gameplay(dt)
                elif self.state == "victory":
                    self.effects.update(dt)
                self.render(dt)
        finally:
            self.close()

    def close(self) -> None:
        self.camera.stop()


def parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Super Ping-Pong Tennis (Mario Tennis Inspired)")
    parser.add_argument(
        "--control",
        choices=[CONTROL_KEYBOARD, CONTROL_CAMERA, CONTROL_HYBRID],
        default=CONTROL_KEYBOARD,
        help="Modo de controle inicial",
    )
    parser.add_argument(
        "--camera-mode",
        choices=[m[0] for m in CAMERA_MODES],
        default=CAMERA_MODES[0][0],
        help="Modo de rastreamento da câmera",
    )
    parser.add_argument("--camera-index", type=int, default=0, help="Índice da webcam (0, 1...)")
    parser.add_argument(
        "--difficulty",
        choices=[d.id for d in DIFFICULTIES],
        default="normal",
        help="Dificuldade da IA",
    )
    parser.add_argument(
        "--quick-start",
        action="store_true",
        help="Iniciar partida imediatamente pulando o menu",
    )
    parser.add_argument(
        "--tk",
        action="store_true",
        help="Usar interface nativa tkinter (100% Python padrão, sem bibliotecas externas)",
    )
    parser.add_argument(
        "--web",
        action="store_true",
        help="Abrir a versão Web HTML5 (Teclado, Mouse e Webcam) no navegador",
    )
    return parser.parse_args(argv)


def main(argv: Optional[list[str]] = None) -> int:
    args = parse_args(argv)
    if args.web:
        from abrir_versao_web import main as web_main

        return web_main([])

    if args.tk or not HAS_PYGAME:
        if not HAS_PYGAME and not args.tk:
            print("Pygame não encontrado: iniciando automaticamente no modo nativo Python (tkinter).")
        from game.tk_fallback import run_tk_game

        return run_tk_game(difficulty_id=args.difficulty, quick_start=args.quick_start)

    pygame.init()
    pygame.display.set_caption(TITLE)
    try:
        if ICON_PNG_PATH.exists():
            pygame.display.set_icon(pygame.image.load(str(ICON_PNG_PATH)))
    except Exception:
        pass
    pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))

    game = PingPongGame(
        control_mode=args.control,
        camera_mode=args.camera_mode,
        camera_index=args.camera_index,
        difficulty_id=args.difficulty,
        quick_start=args.quick_start,
        start_camera_thread=True,
    )
    try:
        game.run()
    finally:
        game.close()
        pygame.quit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
