"""Automated verification suite for Super Ping-Pong Tennis."""

from __future__ import annotations

import math
import os
import sys
import time
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

import cv2
import numpy as np
import pygame

from game.camera_controller import CameraController
from game.config import (
    CAM_MODE_COLOR,
    CAM_MODE_HAND,
    CAM_MODE_MOTION,
    CHARACTERS,
    CONTROL_CAMERA,
    CONTROL_KEYBOARD,
    ITEM_FIRE,
    ITEM_LIGHTNING,
    ITEM_MUSHROOM,
    ITEM_STAR,
    NET_HEIGHT,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SHOT_FLAT,
    SHOT_LOB,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
)
from game.entities import CharacterEntity
from game.physics import CourtPhysics
from main import PingPongGame, compute_server, is_match_over


class DummyKeys:
    """Safe dict-like key state wrapper for headless gameplay stepping."""

    def __init__(self, pressed: set[int] | None = None) -> None:
        self.pressed = pressed or set()

    def __getitem__(self, key: int) -> bool:
        return key in self.pressed


class TestPhysicsAndShots(unittest.TestCase):
    def _simulate_shot_until_bounce(
        self,
        shot_type: str,
        hitter: str = "player",
        aim_x: float = 0.45,
        aim_depth: int = 0,
        on_star_spot: bool = False,
    ):
        phys = CourtPhysics(items_enabled=False)
        phys.ball.x = -0.3 if hitter == "player" else 0.3
        phys.ball.y = 0.96 if hitter == "player" else -0.96
        phys.ball.z = 0.22
        phys.launch_shot(
            hitter=hitter,
            shot_type=shot_type,
            charge=0.65,
            aim_x=aim_x,
            aim_depth=aim_depth,
            power_mult=1.05,
            spin_mult=1.15,
            on_star_spot=on_star_spot,
        )

        z_at_net = None
        prev_y = phys.ball.y
        bounce_pos = None
        bounce_vy_before = None
        bounce_vy_after = None

        dt = 1.0 / 120.0
        for _ in range(360):
            vy_pre = phys.ball.vy
            events = phys.update(dt)
            cur_y = phys.ball.y
            if z_at_net is None and ((prev_y > 0 and cur_y <= 0) or (prev_y < 0 and cur_y >= 0)):
                z_at_net = phys.ball.z
            prev_y = cur_y

            for ev in events:
                if ev.kind == "bounce":
                    bounce_pos = (ev.x, ev.y)
                    bounce_vy_before = abs(vy_pre)
                    bounce_vy_after = abs(phys.ball.vy)
                    break
            if bounce_pos is not None:
                break

        return z_at_net, bounce_pos, bounce_vy_before, bounce_vy_after, phys.ball

    def test_all_shots_clear_net_and_land_on_table(self) -> None:
        cases = [
            (SHOT_TOPSPIN, 0, False),
            (SHOT_SLICE, 0, False),
            (SHOT_FLAT, 0, False),
            (SHOT_FLAT, 1, True),   # Star Smash
            (SHOT_LOB, 1, False),   # High Lob
            (SHOT_LOB, -1, False),  # Drop Shot
            (SHOT_SPECIAL, 1, False),
        ]
        for shot_type, depth, on_star in cases:
            with self.subTest(shot=shot_type, depth=depth, star=on_star):
                z_net, b_pos, _, _, _ = self._simulate_shot_until_bounce(
                    shot_type, hitter="player", aim_x=0.5, aim_depth=depth, on_star_spot=on_star
                )
                self.assertIsNotNone(z_net, f"{shot_type} did not cross net")
                self.assertGreater(z_net, NET_HEIGHT, f"{shot_type} clipped net: {z_net}")
                self.assertIsNotNone(b_pos, f"{shot_type} did not bounce on receiver table")
                bx, by = b_pos
                self.assertLessEqual(abs(bx), 1.03)
                self.assertTrue(-1.03 <= by < 0.0, f"Unexpected bounce y={by}")

    def test_topspin_kick_and_slice_curve(self) -> None:
        _, _, vy_before, vy_after, _ = self._simulate_shot_until_bounce(SHOT_TOPSPIN)
        self.assertGreater(vy_after, vy_before * 1.10, "Topspin should accelerate forward post-bounce")

        _, _, _, _, slice_ball = self._simulate_shot_until_bounce(SHOT_SLICE, aim_x=0.6)
        self.assertNotAlmostEqual(slice_ball.ax_curve, 0.0, places=2)


class TestMatchRulesAndPowerUps(unittest.TestCase):
    def test_service_rotation_and_deuce(self) -> None:
        # 11-pt game: 2 serves each until 10-10
        servers = [compute_server(i, 0, 11) for i in range(6)]
        self.assertEqual(servers, ["player", "player", "ai", "ai", "player", "player"])
        self.assertEqual(compute_server(10, 10, 11), "player")
        self.assertEqual(compute_server(11, 10, 11), "ai")
        self.assertEqual(compute_server(11, 11, 11), "player")

        self.assertIsNone(is_match_over(10, 9, 11))
        self.assertIsNone(is_match_over(11, 10, 11))
        self.assertEqual(is_match_over(11, 9, 11), "player")
        self.assertEqual(is_match_over(10, 12, 11), "ai")

    def test_powerup_effects_and_expiry(self) -> None:
        p = CharacterEntity(CHARACTERS[0], "player")
        ai = CharacterEntity(CHARACTERS[3], "ai")
        base_reach = p.effective_reach_x()
        base_ai_speed = ai.effective_speed()

        p.apply_item(ITEM_MUSHROOM, ai)
        self.assertGreater(p.effective_reach_x(), base_reach * 1.35)

        p.apply_item(ITEM_LIGHTNING, ai)
        self.assertLess(ai.effective_speed(), base_ai_speed * 0.85)

        p.apply_item(ITEM_FIRE, ai)
        self.assertTrue(p.consume_fire_buff())
        self.assertFalse(p.consume_fire_buff())

        p.apply_item(ITEM_STAR, ai)
        self.assertGreater(p.star_timer, 6.0)

        p.update_timers(9.0)
        ai.update_timers(9.0)
        self.assertAlmostEqual(p.effective_reach_x(), base_reach, places=4)
        self.assertAlmostEqual(ai.effective_speed(), base_ai_speed, places=4)


class TestRallySimulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def test_ai_vs_auto_player_rally_simulation(self) -> None:
        game = PingPongGame(
            control_mode=CONTROL_CAMERA,
            difficulty_id="normal",
            quick_start=True,
            start_camera_thread=False,
        )
        try:
            game.auto_swing = True
            game._execute_player_serve(SHOT_TOPSPIN)
            self.assertEqual(game.phase, "rally")

            empty_keys = DummyKeys()
            dt = 1.0 / 60.0
            for _ in range(360):
                # Emulate camera tracking ball X smoothly in auto-test
                if game.physics.ball.target_side == "player":
                    game.player.move_toward(
                        game.physics.ball.predicted_landing[0],
                        1.0,
                        dt,
                        speed_factor=1.35,
                    )
                game.step_gameplay(dt, keys_override=empty_keys)
                self.assertFalse(math.isnan(game.physics.ball.x))
                self.assertFalse(math.isnan(game.physics.ball.y))
                self.assertFalse(math.isnan(game.physics.ball.z))

            self.assertGreaterEqual(game.match_stats["max_rally"], 1)
        finally:
            game.close()


class TestCameraController(unittest.TestCase):
    def test_hand_landmarker_loads_and_processes_frames(self) -> None:
        cam = CameraController(initial_mode=CAM_MODE_HAND, start_thread=False)
        try:
            self.assertIsNone(cam._landmarker)
            blank = np.zeros((240, 320, 3), dtype=np.uint8)
            s1 = cam.process_frame(blank, already_mirrored=True, timestamp_ms=10)
            self.assertTrue(cam._mediapipe_ready, f"MediaPipe failed: {cam._mediapipe_error}")
            s2 = cam.process_frame(blank, already_mirrored=True, timestamp_ms=10)  # same ts guarded
            self.assertEqual(s1.mode, CAM_MODE_HAND)
            self.assertIsNotNone(s2.preview_rgb)
            self.assertEqual(s2.preview_rgb.shape, (135, 180, 3))
        finally:
            cam.stop()

    def test_color_mode_tracks_moving_paddle_and_swing_velocity(self) -> None:
        cam = CameraController(initial_mode=CAM_MODE_COLOR, start_thread=False)
        try:
            xs = [60, 110, 160, 220, 265]
            states = []
            for idx, cx in enumerate(xs):
                frame = np.zeros((240, 320, 3), dtype=np.uint8)
                # Bright green circle (BGR = (40, 235, 40))
                cv2.circle(frame, (cx, 120), 22, (40, 235, 40), -1)
                st = cam.process_frame(frame, already_mirrored=True, timestamp_ms=100 + idx * 33)
                states.append(st)
                time.sleep(0.025)

            self.assertTrue(states[0].tracking)
            self.assertTrue(states[-1].tracking)
            self.assertLess(states[0].target_x, -0.35)
            self.assertGreater(states[-1].target_x, 0.35)
            self.assertGreater(states[-1].swing_speed, 0.5)
        finally:
            cam.stop()

    def test_sample_color_at_custom_hsv(self) -> None:
        cam = CameraController(initial_mode=CAM_MODE_COLOR, start_thread=False)
        try:
            frame = np.zeros((240, 320, 3), dtype=np.uint8)
            # Purple/Magenta object at (x=240, y=120) -> u=0.75, v=0.5
            cv2.circle(frame, (240, 120), 24, (220, 40, 210), -1)
            ok = cam.sample_color_at(0.75, 0.50, bgr_frame=frame)
            self.assertTrue(ok)
            st = cam.process_frame(frame, already_mirrored=True, timestamp_ms=50)
            self.assertTrue(st.tracking)
            self.assertEqual(st.color_preset_name, "Cor Personalizada")
            self.assertGreater(st.target_x, 0.35)
        finally:
            cam.stop()

    def test_motion_mode_tracks_moving_blob(self) -> None:
        cam = CameraController(initial_mode=CAM_MODE_MOTION, start_thread=False)
        try:
            bg = np.full((240, 320, 3), 25, dtype=np.uint8)
            for idx in range(4):
                cam.process_frame(bg, already_mirrored=True, timestamp_ms=10 + idx * 20)

            moving = bg.copy()
            cv2.rectangle(moving, (215, 75), (275, 165), (240, 240, 240), -1)
            st = cam.process_frame(moving, already_mirrored=True, timestamp_ms=120)
            self.assertTrue(st.tracking)
            self.assertGreater(st.target_x, 0.25)
        finally:
            cam.stop()

    def test_graceful_missing_camera_device(self) -> None:
        cam = CameraController(initial_mode=CAM_MODE_COLOR, camera_index=99, start_thread=True)
        try:
            time.sleep(0.15)
            st = cam.get_state()
            self.assertFalse(st.connected)
        finally:
            cam.stop()


class TestFallbacksAndLazyInit(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        pygame.init()
        pygame.display.set_mode((SCREEN_WIDTH, SCREEN_HEIGHT))

    @classmethod
    def tearDownClass(cls) -> None:
        pygame.quit()

    def test_keyboard_mode_does_not_initialize_mediapipe(self) -> None:
        game = PingPongGame(
            control_mode=CONTROL_KEYBOARD,
            difficulty_id="normal",
            quick_start=False,
            start_camera_thread=True,
        )
        try:
            self.assertIsNone(game.camera._landmarker)
            self.assertFalse(game.camera._mediapipe_attempted)
        finally:
            game.close()

    def test_audio_stdlib_fallback_synthesizes_sounds(self) -> None:
        import game.audio as audio_mod

        orig_has_numpy = audio_mod.HAS_NUMPY
        try:
            audio_mod.HAS_NUMPY = False
            mgr = audio_mod.SoundManager()
            pcm = mgr._tone_stdlib(440.0, 660.0, 0.04, "tri")
            self.assertGreater(len(pcm), 500)
            # Verify full stdlib sound dict builds cleanly if mixer initialized
            try:
                if not pygame.mixer.get_init():
                    pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
                sounds = mgr._build_sounds_stdlib()
                self.assertIn("bounce", sounds)
                self.assertIn("hit_special", sounds)
                self.assertIn("match_win", sounds)
            except Exception:
                # No audio device in headless container; verify pure synthesis arrays still succeed
                arp = mgr._arpeggio_stdlib([523.25, 659.25], 0.03)
                self.assertGreater(len(arp), 1000)
        finally:
            audio_mod.HAS_NUMPY = orig_has_numpy

    def test_tkinter_fallback_runs_frames(self) -> None:
        import tkinter as tk
        from game.tk_fallback import PingPongTkApp

        try:
            root = tk.Tk()
            root.withdraw()
        except tk.TclError:
            self.skipTest("No X display available for tkinter")
            return

        app = PingPongTkApp(root, difficulty_id="normal", quick_start=True)
        try:
            app._execute_player_serve(SHOT_TOPSPIN)
            for _ in range(24):
                app.step_once(1.0 / 60.0)
                app.render()
            self.assertEqual(app.state, "playing")
            self.assertFalse(math.isnan(app.physics.ball.x))
        finally:
            app.close()

    def test_mouse_click_serves_and_space_disabled_in_gameplay(self) -> None:
        game = PingPongGame(
            control_mode=CONTROL_KEYBOARD,
            difficulty_id="normal",
            quick_start=True,
            start_camera_thread=False,
        )
        try:
            pygame.event.clear()
            pygame.event.post(pygame.event.Event(pygame.KEYDOWN, {"key": pygame.K_SPACE}))
            game.handle_events()
            self.assertEqual(game.phase, "serve_wait")

            pygame.event.post(
                pygame.event.Event(pygame.MOUSEBUTTONDOWN, {"button": 1, "pos": (640, 400)})
            )
            game.handle_events()
            self.assertEqual(game.phase, "rally")
            self.assertTrue(game.physics.ball.active)
        finally:
            game.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
