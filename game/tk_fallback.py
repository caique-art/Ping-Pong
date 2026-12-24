"""100% Pure-Stdlib tkinter 2.5D fallback edition for Super Ping-Pong Tennis.

Runs directly on any stock Python 3 installation (zero pip packages needed).
"""

from __future__ import annotations

import math
import sys
import time
import tkinter as tk
from typing import Dict, List, Optional, Set, Tuple

from game.config import (
    CHARACTERS,
    DEFAULT_POINTS_TO_WIN,
    DIFFICULTIES,
    ICON_ICO_PATH,
    ICON_PNG_PATH,
    ITEM_INFO,
    MAX_ENERGY,
    NET_HEIGHT,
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
    project_3d,
)
from game.entities import AIController, CharacterEntity
from game.physics import CourtPhysics


def _rgb(col: Tuple[int, int, int]) -> str:
    return f"#{col[0]:02x}{col[1]:02x}{col[2]:02x}"


def _compute_server(score_player: int, score_ai: int, points_to_win: int) -> str:
    total = score_player + score_ai
    if score_player >= points_to_win - 1 and score_ai >= points_to_win - 1:
        return "player" if (total % 2 == 0) else "ai"
    return "player" if ((total // 2) % 2 == 0) else "ai"


def _is_match_over(score_player: int, score_ai: int, points_to_win: int) -> Optional[str]:
    if max(score_player, score_ai) >= points_to_win and abs(score_player - score_ai) >= 2:
        return "player" if score_player > score_ai else "ai"
    return None


class PingPongTkApp:
    """Tkinter 2.5D edition reusing the exact physics and AI modules."""

    SHOT_KEYS: Dict[str, str] = {
        "j": SHOT_TOPSPIN,
        "z": SHOT_TOPSPIN,
        "k": SHOT_SLICE,
        "x": SHOT_SLICE,
        "l": SHOT_FLAT,
        "c": SHOT_FLAT,
        "i": SHOT_LOB,
        "v": SHOT_LOB,
    }

    def __init__(
        self,
        root: tk.Tk,
        difficulty_id: str = "normal",
        quick_start: bool = False,
    ) -> None:
        self.root = root
        self.root.title(f"{TITLE} (Modo Nativo Tkinter)")
        self.root.resizable(False, False)

        self.canvas = tk.Canvas(
            root,
            width=SCREEN_WIDTH,
            height=SCREEN_HEIGHT,
            bg="#1a2642",
            highlightthickness=0,
        )
        self.canvas.pack()

        # Selection indices
        self.player_idx: int = 0
        self.ai_idx: int = 3
        self.diff_idx: int = next(
            (i for i, d in enumerate(DIFFICULTIES) if d.id == difficulty_id), 1
        )
        self.points_idx: int = POINT_OPTIONS.index(DEFAULT_POINTS_TO_WIN)
        self.items_enabled: bool = True

        # Game state
        self.state: str = "menu"  # "menu", "playing", "paused", "victory"
        self.auto_swing: bool = False
        self.running: bool = True
        self.keys_down: Set[str] = set()
        self._held_shot_key: Optional[str] = None
        self._anim_time: float = 0.0
        self._last_tick: float = time.monotonic()

        self.physics = CourtPhysics(items_enabled=self.items_enabled)
        self.player = CharacterEntity(CHARACTERS[self.player_idx], "player")
        self.ai = CharacterEntity(CHARACTERS[self.ai_idx], "ai")
        self.ai_ctrl = AIController(DIFFICULTIES[self.diff_idx])

        self.score_player: int = 0
        self.score_ai: int = 0
        self.server: str = "player"
        self.phase: str = "serve_wait"
        self.phase_timer: float = 0.0
        self.banner_text: str = ""
        self.popup_text: str = ""
        self.popup_timer: float = 0.0
        self.popup_color: str = "#ffd634"
        self.trail: List[Tuple[float, float, float, str]] = []
        self.rally_hits: int = 0
        self.stats: Dict[str, int] = {
            "max_rally": 0,
            "aces": 0,
            "star_smashes": 0,
            "specials": 0,
        }
        self._player_won: bool = True
        self._click_regions: List[Tuple[Tuple[int, int, int, int], str]] = []

        self.root.bind("<KeyPress>", self._on_key_down)
        self.root.bind("<KeyRelease>", self._on_key_up)
        self.canvas.bind("<Button-1>", self._on_click)
        self.root.protocol("WM_DELETE_WINDOW", self.close)

        if quick_start:
            self.start_match()

    @property
    def points_to_win(self) -> int:
        return POINT_OPTIONS[self.points_idx]

    def close(self) -> None:
        self.running = False
        try:
            self.root.destroy()
        except Exception:
            pass

    def _open_web_version(self) -> None:
        try:
            from abrir_versao_web import launch_web_in_background

            url = launch_web_in_background(open_browser=True)
            self._show_popup(f"Web aberta: {url}", "#40d6f8", 2.2)
        except Exception:
            self._show_popup("Abra super_ping_pong_web.html no navegador!", "#40d6f8", 2.2)

    def _show_popup(self, text: str, color: str = "#ffd634", duration: float = 1.0) -> None:
        self.popup_text = text
        self.popup_color = color
        self.popup_timer = duration

    def start_match(self) -> None:
        self.player = CharacterEntity(CHARACTERS[self.player_idx], "player")
        self.ai = CharacterEntity(CHARACTERS[self.ai_idx], "ai")
        self.ai_ctrl = AIController(DIFFICULTIES[self.diff_idx])
        self.physics = CourtPhysics(items_enabled=self.items_enabled)
        self.score_player = 0
        self.score_ai = 0
        self.stats = {"max_rally": 0, "aces": 0, "star_smashes": 0, "specials": 0}
        self._begin_point()
        self.state = "playing"

    def _begin_point(self) -> None:
        self.server = _compute_server(self.score_player, self.score_ai, self.points_to_win)
        self.player.reset_for_point(self.server == "player")
        self.ai.reset_for_point(self.server == "ai")
        self.ai_ctrl.reset_for_point()
        self.physics.reset_for_serve(self.server)
        self.trail.clear()
        self.rally_hits = 0
        self._held_shot_key = None
        self.phase = "serve_wait"
        self.phase_timer = 0.0 if self.server == "player" else 0.85
        self.banner_text = (
            "SUA VEZ DE SACAR! [Clique Esq / J / K / L]"
            if self.server == "player"
            else f"SAQUE DE {self.ai.spec.name.upper()}..."
        )

    def _get_aim_axes(self) -> Tuple[float, int]:
        aim_x = 0.0
        if "a" in self.keys_down or "left" in self.keys_down:
            aim_x -= 0.85
        if "d" in self.keys_down or "right" in self.keys_down:
            aim_x += 0.85
        aim_depth = 0
        if "s" in self.keys_down or "down" in self.keys_down:
            aim_depth = -1
        elif "w" in self.keys_down or "up" in self.keys_down:
            aim_depth = 1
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
        self.phase = "rally"
        self.banner_text = ""

    def _execute_player_strike(
        self, shot_type: str, charge_used: float, aim_x: float, aim_depth: int
    ) -> None:
        b = self.physics.ball
        incoming_special = b.shot_type == SHOT_SPECIAL
        on_star = self.player.is_on_star_spot(self.physics.star_spot)
        fire_buff = self.player.consume_fire_buff()
        star_buff = self.player.star_timer > 0.0

        if shot_type == SHOT_SPECIAL:
            if self.player.energy >= MAX_ENERGY:
                self.player.energy = 0.0
                self.stats["specials"] += 1
            else:
                shot_type = SHOT_TOPSPIN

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
            self._show_popup("DEFESA NO LIMITE!", "#ffa540")
        elif on_star and shot_type == SHOT_FLAT:
            self.stats["star_smashes"] += 1
            self._show_popup("SMASH ESTRELA!", "#ffd634")
        elif shot_type == SHOT_SPECIAL:
            self._show_popup(f"{self.player.spec.special_name.upper()}!", "#ffd634")
        elif charge_used >= 0.7 or fire_buff:
            lbl = "CURTINHA!" if (shot_type == SHOT_LOB and aim_depth < 0) else SHOT_LABELS_PT.get(shot_type, "")
            self._show_popup(lbl, _rgb(SHOT_COLORS.get(shot_type, (255, 214, 52))))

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
        self.rally_hits += 1
        self.stats["max_rally"] = max(self.stats["max_rally"], self.rally_hits)

    def _execute_ai_strike(
        self, shot_type: str, charge_used: float, aim_x: float, aim_depth: int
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
        self.rally_hits += 1
        self.stats["max_rally"] = max(self.stats["max_rally"], self.rally_hits)

    def _finish_point(self, winner: str, reason: str) -> None:
        if self.phase == "point_pause":
            return
        if self.rally_hits == 0:
            self.stats["aces"] += 1
        if winner == "player":
            self.score_player += 1
            self.banner_text = f"PONTO SEU! ({reason})"
        else:
            self.score_ai += 1
            self.banner_text = f"PONTO DE {self.ai.spec.name.upper()}! ({reason})"
        self.phase = "point_pause"
        self.phase_timer = 1.2

    def step_once(self, dt: float) -> None:
        self._anim_time += dt
        if self.popup_timer > 0.0:
            self.popup_timer = max(0.0, self.popup_timer - dt)

        if self.state != "playing":
            return

        self.player.update_timers(dt)
        self.ai.update_timers(dt)

        dx, dy = 0.0, 0.0
        if "a" in self.keys_down or "left" in self.keys_down:
            dx -= 1.0
        if "d" in self.keys_down or "right" in self.keys_down:
            dx += 1.0
        if "w" in self.keys_down or "up" in self.keys_down:
            dy -= 1.0
        if "s" in self.keys_down or "down" in self.keys_down:
            dy += 1.0
        self.player.move_keyboard(dx, dy, dt)

        if self.phase == "serve_wait":
            if self.server == "player":
                self.physics.ball.x = self.player.x
                self.physics.ball.y = self.player.y - 0.08
                self.physics.ball.z = 0.24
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
                    self.phase = "rally"
                    self.banner_text = ""
            return

        if self.phase == "point_pause":
            self.phase_timer -= dt
            if self.phase_timer <= 0.0:
                champ = _is_match_over(self.score_player, self.score_ai, self.points_to_win)
                if champ is not None:
                    self._player_won = champ == "player"
                    self.state = "victory"
                else:
                    self._begin_point()
            return

        b = self.physics.ball
        events = self.physics.update(dt)
        if b.active:
            self.trail.append((b.x, b.y, b.z, b.shot_type))
            if len(self.trail) > 12:
                self.trail.pop(0)

        for ev in events:
            if ev.kind == "item_collected":
                collector = self.player if ev.collector == "player" else self.ai
                opponent = self.ai if ev.collector == "player" else self.player
                collector.apply_item(ev.item_kind, opponent)
                lbl, col = ITEM_INFO.get(ev.item_kind, ("POWER-UP!", (255, 214, 52)))
                self._show_popup(lbl, _rgb(col), 1.2)
            elif ev.kind == "point_end":
                self._finish_point(ev.winner, ev.reason)
                return

        ai_act = self.ai_ctrl.update(dt, self.ai, self.player, b, self.physics.star_spot)
        if ai_act is not None:
            self._execute_ai_strike(*ai_act)

        if self.player.can_hit_ball(b, camera_assist=False):
            aim_x, aim_depth = self._get_aim_axes()
            in_prime = (b.y >= self.player.y - 0.06) or (
                b.bounces_on_receiver >= 1 and b.vz < 0.0 and b.z < 0.14
            )
            if self.player.charging_shot is not None and in_prime:
                shot = self.player.charging_shot
                chg = self.player.charge
                self.player.charging_shot = None
                self.player.charge = 0.0
                self._held_shot_key = None
                self._execute_player_strike(shot, chg, aim_x, aim_depth)
                return
            if self.auto_swing and self.player.charging_shot is None and in_prime:
                shot = SHOT_FLAT if self.player.is_on_star_spot(self.physics.star_spot) else SHOT_TOPSPIN
                self._execute_player_strike(shot, 0.4, aim_x, aim_depth)

    def _on_key_down(self, event: tk.Event) -> None:
        k = event.keysym.lower()
        self.keys_down.add(k)

        if self.state == "menu":
            if k in ("return", "space"):
                self.start_match()
            elif k in ("left", "a"):
                self.player_idx = (self.player_idx - 1) % len(CHARACTERS)
            elif k in ("right", "d"):
                self.player_idx = (self.player_idx + 1) % len(CHARACTERS)
            elif k in ("up", "w"):
                self.diff_idx = (self.diff_idx - 1) % len(DIFFICULTIES)
            elif k in ("down", "s"):
                self.diff_idx = (self.diff_idx + 1) % len(DIFFICULTIES)
            elif k == "o":
                self._open_web_version()
            elif k == "escape":
                self.close()
            return

        if self.state == "paused":
            if k in ("escape", "p"):
                self.state = "playing"
            elif k == "r":
                self.start_match()
            elif k == "m":
                self.state = "menu"
            return

        if self.state == "victory":
            if k in ("return", "space"):
                self.start_match()
            elif k in ("m", "escape"):
                self.state = "menu"
            return

        # Playing
        if k in ("escape", "p"):
            self.state = "paused"
            return
        if k == "t":
            self.auto_swing = not self.auto_swing
            self._show_popup(f"Auto-Rebate: {'ON' if self.auto_swing else 'OFF'}", "#40d6f8")
            return

        if k == "e":
            if self.phase == "serve_wait" and self.server == "player":
                self._execute_player_serve(SHOT_TOPSPIN)
            elif self.phase == "rally":
                if self.player.can_hit_ball(self.physics.ball):
                    ax, ad = self._get_aim_axes()
                    shot = SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                    self._execute_player_strike(shot, self.player.charge, ax, ad)
                else:
                    self.player.charging_shot = (
                        SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                    )
                    self._held_shot_key = k
        elif k in self.SHOT_KEYS:
            shot = self.SHOT_KEYS[k]
            if self.phase == "serve_wait" and self.server == "player":
                self._execute_player_serve(shot)
            elif self.phase == "rally":
                if self.player.can_hit_ball(self.physics.ball):
                    ax, ad = self._get_aim_axes()
                    self._execute_player_strike(shot, self.player.charge, ax, ad)
                else:
                    self.player.charging_shot = shot
                    self._held_shot_key = k

    def _on_key_up(self, event: tk.Event) -> None:
        k = event.keysym.lower()
        self.keys_down.discard(k)
        if self.state == "playing" and self._held_shot_key == k:
            shot = self.player.charging_shot
            chg = self.player.charge
            self.player.charging_shot = None
            self.player.charge = 0.0
            self._held_shot_key = None
            if shot is not None and self.phase == "rally" and self.player.can_hit_ball(self.physics.ball):
                ax, ad = self._get_aim_axes()
                self._execute_player_strike(shot, chg, ax, ad)

    def _on_click(self, event: tk.Event) -> None:
        x, y = event.x, event.y
        for (x0, y0, x1, y1), action in self._click_regions:
            if not (x0 <= x <= x1 and y0 <= y <= y1):
                continue
            if action.startswith("char_"):
                self.player_idx = int(action.split("_")[1])
            elif action.startswith("ai_"):
                self.ai_idx = int(action.split("_")[1])
            elif action.startswith("diff_"):
                self.diff_idx = int(action.split("_")[1])
            elif action.startswith("pts_"):
                self.points_idx = int(action.split("_")[1])
            elif action == "toggle_items":
                self.items_enabled = not self.items_enabled
            elif action == "start_match":
                self.start_match()
            elif action == "open_web":
                self._open_web_version()
            elif action == "pause_resume":
                self.state = "playing"
            elif action == "pause_restart":
                self.start_match()
            elif action == "pause_menu":
                self.state = "menu"
            elif action == "win_replay":
                self.start_match()
            elif action == "win_menu":
                self.state = "menu"
            return

        if self.state == "playing":
            if self.phase == "serve_wait" and self.server == "player":
                self._execute_player_serve(SHOT_TOPSPIN)
            elif self.phase == "rally" and self.player.can_hit_ball(self.physics.ball):
                ax, ad = self._get_aim_axes()
                shot = SHOT_SPECIAL if self.player.energy >= MAX_ENERGY else SHOT_TOPSPIN
                self._execute_player_strike(shot, self.player.charge, ax, ad)

    def _draw_court(self) -> None:
        c = self.canvas
        # Sky & hills
        c.create_rectangle(0, 0, SCREEN_WIDTH, 185, fill="#58a8f5", outline="")
        c.create_oval(70, 100, 390, 260, fill="#4ab860", outline="")
        c.create_oval(350, 90, 920, 270, fill="#3fa656", outline="")
        c.create_oval(840, 100, 1240, 260, fill="#4ab860", outline="")
        # Stadium wall & floor
        c.create_rectangle(0, 166, SCREEN_WIDTH, 194, fill="#d4543e", outline="#f8d44a", width=2)
        c.create_rectangle(0, 194, SCREEN_WIDTH, SCREEN_HEIGHT, fill="#348652", outline="")

        arena_pts = []
        for ax, ay in ((-1.75, -1.35), (1.75, -1.35), (1.85, 1.38), (-1.85, 1.38)):
            sx, sy, _ = project_3d(ax, ay, -0.18)
            arena_pts.extend([sx, sy])
        c.create_polygon(*arena_pts, fill="#cc6c48", outline="#eee0c8", width=3)

        # Table shadow & legs
        sh_pts = []
        for tx, ty in ((-1.04, -1.02), (1.04, -1.02), (1.06, 1.02), (-1.06, 1.02)):
            sx, sy, _ = project_3d(tx, ty, -0.175)
            sh_pts.extend([sx, sy])
        c.create_polygon(*sh_pts, fill="#844430", outline="")
        for lx, ly in ((-0.86, -0.86), (0.86, -0.86), (-0.86, 0.86), (0.86, 0.86)):
            x0, y0, _ = project_3d(lx, ly, -0.02)
            x1, y1, _ = project_3d(lx, ly, -0.17)
            c.create_line(x0, y0, x1, y1, fill="#262e3e", width=8)

        # Table surface & skirt
        tl = project_3d(-1.0, -1.0, 0.0)[:2]
        tr = project_3d(1.0, -1.0, 0.0)[:2]
        br = project_3d(1.0, 1.0, 0.0)[:2]
        bl = project_3d(-1.0, 1.0, 0.0)[:2]
        c.create_polygon(
            bl[0], bl[1], br[0], br[1], br[0], br[1] + 14, bl[0], bl[1] + 14,
            fill="#12408a", outline="",
        )
        c.create_polygon(
            tl[0], tl[1], tr[0], tr[1], br[0], br[1], bl[0], bl[1],
            fill="#1e6ad0", outline="#f8fcff", width=3,
        )
        cf = project_3d(0.0, -1.0, 0.0)[:2]
        cn = project_3d(0.0, 1.0, 0.0)[:2]
        c.create_line(cf[0], cf[1], cn[0], cn[1], fill="#e2f0ff", width=2)

    def _draw_net(self) -> None:
        lb = project_3d(-1.08, 0.0, 0.0)[:2]
        rb = project_3d(1.08, 0.0, 0.0)[:2]
        lt = project_3d(-1.08, 0.0, NET_HEIGHT)[:2]
        rt = project_3d(1.08, 0.0, NET_HEIGHT)[:2]
        self.canvas.create_polygon(
            lt[0], lt[1], rt[0], rt[1], rb[0], rb[1], lb[0], lb[1],
            fill="#dce8fa", stipple="gray50", outline="",
        )
        self.canvas.create_line(lb[0], lb[1], lt[0], lt[1] - 4, fill="#2a3448", width=5)
        self.canvas.create_line(rb[0], rb[1], rt[0], rt[1] - 4, fill="#2a3448", width=5)
        self.canvas.create_line(lt[0], lt[1], rt[0], rt[1], fill="#ffffff", width=4)

    def _draw_char(self, char: CharacterEntity, is_near: bool) -> None:
        sx, sy, persp = project_3d(char.x, char.y, -0.17)
        sc = persp * char.visual_scale()
        c = self.canvas
        if char.charge > 0.05 and char.charging_shot is not None:
            col = _rgb(SHOT_COLORS.get(char.charging_shot, (255, 214, 52)))
            rx, ry = int((34 + 12 * char.charge) * sc), int((14 + 5 * char.charge) * sc)
            c.create_oval(sx - rx, sy - ry, sx + rx, sy + ry, outline=col, width=3)

        c.create_oval(sx - int(24 * sc), sy - int(9 * sc), sx + int(24 * sc), sy + int(9 * sc), fill="#763e2c", outline="")
        bob = abs(math.sin(char.walk_phase)) * 5.0 * sc
        by = sy - int(36 * sc + bob)
        c.create_oval(
            sx - int(19 * sc), by, sx + int(19 * sc), sy - int(8 * sc + bob),
            fill=_rgb(char.spec.primary_color), outline="#141822", width=2,
            stipple="gray75" if is_near else "",
        )
        hy = by - int(16 * sc)
        hr = int(17 * sc)
        c.create_oval(sx - hr, hy - hr, sx + hr, hy + hr, fill=_rgb(char.spec.skin_color), outline="#141822", width=2)
        c.create_arc(
            sx - hr, hy - hr - int(4 * sc), sx + hr, hy + int(4 * sc),
            start=0, extent=180, fill=_rgb(char.spec.primary_color), outline="#141822",
        )
        # Paddle
        side_dir = char.swing_dir if char.swing_timer > 0 else (1.0 if self.physics.ball.x >= char.x else -1.0)
        pad_x = sx + int(side_dir * 32 * sc)
        pad_y = by + int(8 * sc)
        pr = max(7, int(12 * sc * (1.35 if char.mushroom_timer > 0 else 1.0)))
        c.create_line(sx + int(side_dir * 16 * sc), by + int(14 * sc), pad_x, pad_y, fill="#b07638", width=4)
        c.create_oval(pad_x - pr, pad_y - pr, pad_x + pr, pad_y + pr, fill="#e82e2e" if is_near else "#242a36", outline="#eece94", width=2)

    def _draw_ball(self) -> None:
        b = self.physics.ball
        c = self.canvas
        for idx, (tx, ty, tz, st) in enumerate(self.trail):
            sx, sy, tp = project_3d(tx, ty, tz)
            r = max(2, int((2 + 6 * ((idx + 1) / max(1, len(self.trail)))) * tp))
            col = _rgb(SHOT_COLORS.get(st, (255, 255, 255)))
            c.create_oval(sx - r, sy - r, sx + r, sy + r, fill=col, outline="")

        sz = 0.0 if (abs(b.x) <= 1.03 and abs(b.y) <= 1.03) else -0.175
        shx, shy, shp = project_3d(b.x, b.y, sz)
        srx, sry = max(4, int(10 * shp)), max(2, int(4 * shp))
        c.create_oval(shx - srx, shy - sry, shx + srx, shy + sry, fill="#102e66", outline="")

        bx, by, bp = project_3d(b.x, b.y, b.z)
        r = max(5, int(10 * bp))
        glow = _rgb(SHOT_COLORS.get(b.shot_type, (255, 255, 255)))
        c.create_oval(bx - r - 3, by - r - 3, bx + r + 3, by + r + 3, fill=glow, outline="")
        c.create_oval(bx - r, by - r, bx + r, by + r, fill="#fff6d6", outline="")

    def render(self) -> None:
        c = self.canvas
        c.delete("all")
        self._click_regions.clear()

        self._draw_court()
        if self.physics.star_spot is not None:
            sp = self.physics.star_spot
            sx, sy, p = project_3d(sp.x, sp.y, 0.0)
            c.create_oval(sx - int(28 * p), sy - int(14 * p), sx + int(28 * p), sy + int(14 * p), outline="#ffe03a", width=3)
            c.create_text(sx, sy, text="★", fill="#ffe844", font=("DejaVu Sans", max(14, int(20 * p)), "bold"))

        self._draw_char(self.ai, is_near=False)
        if self.physics.ball.y < 0:
            self._draw_ball()
        self._draw_net()
        if self.physics.powerup is not None:
            pw = self.physics.powerup
            px, py, pp = project_3d(pw.x, pw.y, pw.z)
            _, col = ITEM_INFO.get(pw.kind, ("ITEM", (255, 214, 52)))
            pr = max(12, int(18 * pp))
            c.create_oval(px - pr, py - pr, px + pr, py + pr, fill=_rgb(col), outline="#ffffff", width=3)
        if self.physics.ball.y >= 0:
            self._draw_ball()
        self._draw_char(self.player, is_near=True)

        # HUD
        c.create_rectangle(18, 14, 348, 102, fill="#161e34", outline="#567cc6", width=2)
        c.create_text(34, 38, anchor="w", text=f"{self.player.spec.name}", fill="#ffffff", font=("DejaVu Sans", 14, "bold"))
        c.create_text(312, 38, text=str(self.score_player), fill="#ffd634", font=("DejaVu Sans", 24, "bold"))
        c.create_text(34, 76, anchor="w", text=f"{self.ai.spec.name} (IA)", fill="#bccae4", font=("DejaVu Sans", 14, "bold"))
        c.create_text(312, 76, text=str(self.score_ai), fill="#ffffff", font=("DejaVu Sans", 24, "bold"))

        c.create_rectangle(368, 14, 628, 102, fill="#161e34", outline="#567cc6", width=2)
        c.create_text(382, 28, anchor="w", text="ENERGIA ESPECIAL", fill="#ffd634", font=("DejaVu Sans", 11, "bold"))
        c.create_rectangle(382, 44, 614, 66, fill="#12182a", outline="#567cc6")
        if self.player.energy > 1:
            fw = int(230 * min(1.0, self.player.energy / MAX_ENERGY))
            c.create_rectangle(383, 45, 383 + fw, 65, fill="#ffd634" if self.player.energy >= MAX_ENERGY else "#40ccff", outline="")
        c.create_text(498, 55, text=f"Você: {int(self.player.energy)}%", fill="#ffffff" if self.player.energy < MAX_ENERGY else "#141822", font=("DejaVu Sans", 10, "bold"))
        c.create_text(498, 84, text=f"Rival: {int(self.ai.energy)}%", fill="#ff985a", font=("DejaVu Sans", 10, "bold"))

        c.create_rectangle(850, 14, 1262, 76, fill="#161e34", outline="#567cc6", width=2)
        c.create_text(1056, 30, text="MODO PYTHON NATIVO (TKINTER)", fill="#40d6f8", font=("DejaVu Sans", 12, "bold"))
        c.create_text(1056, 56, text=f"[ESC] Pausa  [T] Auto-Rebate: {'ON' if self.auto_swing else 'OFF'}", fill="#bccae4", font=("DejaVu Sans", 10, "bold"))

        if self.banner_text and self.state == "playing":
            c.create_rectangle(SCREEN_WIDTH // 2 - 220, 118, SCREEN_WIDTH // 2 + 220, 160, fill="#161e38", outline="#ffd634", width=2)
            c.create_text(SCREEN_WIDTH // 2, 139, text=self.banner_text, fill="#ffd634", font=("DejaVu Sans", 14, "bold"))

        if self.popup_timer > 0.0 and self.popup_text:
            c.create_text(SCREEN_WIDTH // 2, 235, text=self.popup_text, fill=self.popup_color, font=("DejaVu Sans", 22, "bold"))

        c.create_rectangle(18, 676, 860, 708, fill="#161e34", outline="#567cc6")
        c.create_text(
            32, 692, anchor="w",
            text="[WASD/Setas] Mover  [J/Z] Topspin  [K/X] Curva  [L/C] Smash  [I/V] Lob  [Clique/E] Especial",
            fill="#ffffff", font=("DejaVu Sans", 11, "bold"),
        )

        if self.state == "menu":
            self._draw_menu_overlay()
        elif self.state == "paused":
            self._draw_pause_overlay()
        elif self.state == "victory":
            self._draw_victory_overlay()

    def _draw_menu_overlay(self) -> None:
        c = self.canvas
        c.create_rectangle(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, fill="#121e3c", stipple="gray75", outline="")
        c.create_text(SCREEN_WIDTH // 2, 48, text="SUPER PING-PONG TENNIS", fill="#ffd634", font=("DejaVu Sans", 30, "bold"))
        c.create_text(SCREEN_WIDTH // 2, 84, text="Modo Python Nativo (Sem instalar bibliotecas!) • Teclado ou Web + Webcam", fill="#ffffff", font=("DejaVu Sans", 12, "bold"))

        c.create_rectangle(100, 120, 1180, 588, fill="#1c2644", outline="#567cc6", width=3)
        c.create_text(136, 148, anchor="w", text="1. SEU PERSONAGEM:", fill="#ffd634", font=("DejaVu Sans", 15, "bold"))
        for idx, ch in enumerate(CHARACTERS):
            x0 = 136 + idx * 204
            y0, x1, y1 = 176, x0 + 188, 250
            sel = idx == self.player_idx
            c.create_rectangle(x0, y0, x1, y1, fill="#345498" if sel else "#1a243e", outline="#ffd634" if sel else "#4c6292", width=3 if sel else 1)
            c.create_text((x0 + x1) // 2, y0 + 26, text=ch.name, fill="#ffffff", font=("DejaVu Sans", 13, "bold"))
            c.create_text((x0 + x1) // 2, y0 + 52, text=ch.archetype, fill="#bccae4", font=("DejaVu Sans", 10))
            self._click_regions.append(((x0, y0, x1, y1), f"char_{idx}"))

        c.create_text(136, 282, anchor="w", text="2. RIVAL (IA):", fill="#ffd634", font=("DejaVu Sans", 15, "bold"))
        for idx, ch in enumerate(CHARACTERS):
            x0 = 136 + idx * 204
            y0, x1, y1 = 308, x0 + 188, 352
            sel = idx == self.ai_idx
            c.create_rectangle(x0, y0, x1, y1, fill="#6c2c3e" if sel else "#1a243e", outline="#ee4238" if sel else "#4c6292", width=2)
            c.create_text((x0 + x1) // 2, (y0 + y1) // 2, text=ch.name, fill="#ffffff", font=("DejaVu Sans", 12, "bold"))
            self._click_regions.append(((x0, y0, x1, y1), f"ai_{idx}"))

        c.create_text(136, 386, anchor="w", text="3. COPA (DIFICULDADE):", fill="#ffd634", font=("DejaVu Sans", 15, "bold"))
        for idx, diff in enumerate(DIFFICULTIES):
            x0 = 136 + idx * 342
            y0, x1, y1 = 412, x0 + 320, 474
            sel = idx == self.diff_idx
            c.create_rectangle(x0, y0, x1, y1, fill="#2c4880" if sel else "#1a243e", outline=_rgb(diff.badge_color) if sel else "#4c6292", width=3 if sel else 1)
            c.create_text((x0 + x1) // 2, (y0 + y1) // 2, text=diff.name, fill=_rgb(diff.badge_color), font=("DejaVu Sans", 13, "bold"))
            self._click_regions.append(((x0, y0, x1, y1), f"diff_{idx}"))

        c.create_text(136, 514, anchor="w", text="4. PONTOS & ITENS:", fill="#ffd634", font=("DejaVu Sans", 14, "bold"))
        for idx, pts in enumerate(POINT_OPTIONS):
            x0 = 360 + idx * 116
            y0, x1, y1 = 496, x0 + 102, 540
            sel = idx == self.points_idx
            c.create_rectangle(x0, y0, x1, y1, fill="#346298" if sel else "#1a243e", outline="#ffd634" if sel else "#4c6292", width=2)
            c.create_text((x0 + x1) // 2, (y0 + y1) // 2, text=f"{pts} pts", fill="#ffffff", font=("DejaVu Sans", 12, "bold"))
            self._click_regions.append(((x0, y0, x1, y1), f"pts_{idx}"))

        c.create_rectangle(730, 496, 1040, 540, fill="#2c7648" if self.items_enabled else "#3e2a30", outline="#3ad268", width=2)
        c.create_text(885, 518, text=f"Itens Mario: {'LIGADO' if self.items_enabled else 'DESLIGADO'}", fill="#ffffff", font=("DejaVu Sans", 12, "bold"))
        self._click_regions.append(((730, 496, 1040, 540), "toggle_items"))

        # Bottom CTAs
        c.create_rectangle(100, 616, 440, 676, fill="#22588a", outline="#40d6f8", width=2)
        c.create_text(270, 646, text="Abrir Versão Web + Webcam [O]", fill="#ffffff", font=("DejaVu Sans", 13, "bold"))
        self._click_regions.append(((100, 616, 440, 676), "open_web"))

        c.create_rectangle(480, 610, 960, 682, fill="#26a84a", outline="#ffd634", width=3)
        c.create_text(720, 646, text="INICIAR PARTIDA  [ENTER]", fill="#ffffff", font=("DejaVu Sans", 19, "bold"))
        self._click_regions.append(((480, 610, 960, 682), "start_match"))

    def _draw_pause_overlay(self) -> None:
        c = self.canvas
        c.create_rectangle(420, 190, 860, 520, fill="#1c2644", outline="#ffd634", width=3)
        c.create_text(640, 232, text="JOGO PAUSADO", fill="#ffd634", font=("DejaVu Sans", 22, "bold"))
        btns = [
            ("pause_resume", "Continuar  [ESC / P]", "#2ea44e"),
            ("pause_restart", "Reiniciar Partida  [R]", "#b07826"),
            ("pause_menu", "Voltar ao Menu  [M]", "#a83838"),
        ]
        for idx, (act, lbl, col) in enumerate(btns):
            y0 = 280 + idx * 66
            c.create_rectangle(480, y0, 800, y0 + 48, fill=col, outline="#ffffff", width=2)
            c.create_text(640, y0 + 24, text=lbl, fill="#ffffff", font=("DejaVu Sans", 13, "bold"))
            self._click_regions.append(((480, y0, 800, y0 + 48), act))

    def _draw_victory_overlay(self) -> None:
        c = self.canvas
        c.create_rectangle(360, 140, 920, 560, fill="#1c2644", outline="#ffd634" if self._player_won else "#ee4238", width=3)
        head = f"VITÓRIA DE {self.player.spec.name.upper()}!" if self._player_won else f"{self.ai.spec.name.upper()} VENCEU!"
        c.create_text(640, 190, text=head, fill="#ffd634" if self._player_won else "#ee4238", font=("DejaVu Sans", 22, "bold"))
        c.create_text(640, 250, text=f"Placar Final: {self.score_player} x {self.score_ai}", fill="#ffffff", font=("DejaVu Sans", 28, "bold"))
        c.create_text(640, 320, text=f"Maior Rally: {self.stats['max_rally']}   |   Aces: {self.stats['aces']}   |   Especiais: {self.stats['specials']}", fill="#bccae4", font=("DejaVu Sans", 13, "bold"))
        c.create_rectangle(420, 440, 620, 496, fill="#2ea84e", outline="#ffd634", width=2)
        c.create_text(520, 468, text="Jogar de Novo", fill="#ffffff", font=("DejaVu Sans", 13, "bold"))
        self._click_regions.append(((420, 440, 620, 496), "win_replay"))
        c.create_rectangle(660, 440, 860, 496, fill="#365ca2", outline="#ffffff", width=2)
        c.create_text(760, 468, text="Menu [M]", fill="#ffffff", font=("DejaVu Sans", 13, "bold"))
        self._click_regions.append(((660, 440, 860, 496), "win_menu"))

    def tick(self) -> None:
        if not self.running:
            return
        now = time.monotonic()
        dt = min(0.05, max(0.005, now - self._last_tick))
        self._last_tick = now
        self.step_once(dt)
        self.render()
        if self.running:
            self.root.after(16, self.tick)


def run_tk_game(difficulty_id: str = "normal", quick_start: bool = False) -> int:
    root = tk.Tk()
    try:
        if sys.platform.startswith("win") and ICON_ICO_PATH.exists():
            root.iconbitmap(str(ICON_ICO_PATH))
        elif ICON_PNG_PATH.exists():
            icon_img = tk.PhotoImage(file=str(ICON_PNG_PATH))
            root.iconphoto(True, icon_img)
            root._icon_img = icon_img  # type: ignore[attr-defined]
    except Exception:
        pass
    app = PingPongTkApp(root, difficulty_id=difficulty_id, quick_start=quick_start)
    root.after(16, app.tick)
    root.mainloop()
    return 0
