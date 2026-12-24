"""Vibrant, lightweight 60 FPS Mario-Tennis-inspired renderer and Portuguese UI."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import pygame

if TYPE_CHECKING:
    import numpy as np

from game.camera_controller import CameraState
from game.config import (
    CAM_MODE_COLOR,
    CAM_MODE_HAND,
    CAM_MODE_MOTION,
    CAMERA_MODES,
    CHARACTERS,
    COL_BLACK,
    COL_CYAN,
    COL_DARK_UI,
    COL_FLOOR_INNER,
    COL_FLOOR_OUTER,
    COL_GOLD,
    COL_GREEN,
    COL_HILL_FAR,
    COL_HILL_NEAR,
    COL_NET_MESH,
    COL_NET_TOP,
    COL_PANEL_BG,
    COL_PANEL_BORDER,
    COL_RED,
    COL_SKY_BOT,
    COL_SKY_TOP,
    COL_STADIUM_TRIM,
    COL_STADIUM_WALL,
    COL_TABLE_EDGE,
    COL_TABLE_LEG,
    COL_TABLE_SIDE,
    COL_TABLE_TOP,
    COL_TABLE_TOP_LIGHT,
    COL_TEXT_MUTED,
    COL_WHITE,
    CONTROL_CAMERA,
    CONTROL_HYBRID,
    CONTROL_KEYBOARD,
    CONTROL_MODES,
    DIFFICULTIES,
    ITEM_FIRE,
    ITEM_INFO,
    ITEM_LIGHTNING,
    ITEM_MUSHROOM,
    ITEM_STAR,
    MAX_ENERGY,
    NET_HEIGHT,
    POINT_OPTIONS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SHOT_COLORS,
    SHOT_FLAT,
    SHOT_LOB,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
    CharacterSpec,
    project_3d,
)
from game.effects import EffectsManager
from game.entities import CharacterEntity
from game.physics import Ball, PowerUpItem, StarSpot


def _draw_rounded_rect_alpha(
    surface: pygame.Surface,
    rect: pygame.Rect,
    color: Tuple[int, int, int],
    alpha: int,
    radius: int = 12,
    border_color: Optional[Tuple[int, int, int]] = None,
    border_width: int = 2,
) -> None:
    panel = pygame.Surface((rect.width, rect.height), pygame.SRCALPHA)
    pygame.draw.rect(panel, (*color, alpha), panel.get_rect(), border_radius=radius)
    if border_color is not None and border_width > 0:
        pygame.draw.rect(
            panel,
            (*border_color, min(255, alpha + 45)),
            panel.get_rect(),
            width=border_width,
            border_radius=radius,
        )
    surface.blit(panel, rect.topleft)


def _draw_star_poly(
    surface: pygame.Surface,
    cx: int,
    cy: int,
    outer_r: float,
    inner_r: float,
    color: Tuple[int, int, int],
    outline: Optional[Tuple[int, int, int]] = None,
    rot: float = -math.pi / 2.0,
) -> None:
    pts = []
    for i in range(10):
        ang = rot + i * (math.pi / 5.0)
        r = outer_r if i % 2 == 0 else inner_r
        pts.append((int(cx + math.cos(ang) * r), int(cy + math.sin(ang) * r)))
    pygame.draw.polygon(surface, color, pts)
    if outline is not None:
        pygame.draw.polygon(surface, outline, pts, width=2)


class GameRenderer:
    """Renders stadium, 2.5D table, procedural characters, HUD, menus, and PiP cam."""

    def __init__(self) -> None:
        self.font_xs = pygame.font.SysFont("dejavusans,arial,sans", 13, bold=True)
        self.font_sm = pygame.font.SysFont("dejavusans,arial,sans", 16, bold=True)
        self.font_md = pygame.font.SysFont("dejavusans,arial,sans", 21, bold=True)
        self.font_lg = pygame.font.SysFont("dejavusans,arial,sans", 30, bold=True)
        self.font_xl = pygame.font.SysFont("dejavusans,arial,sans", 44, bold=True)
        self.font_score = pygame.font.SysFont("dejavusans,arial,sans", 38, bold=True)

        self.stadium_surface = self._build_stadium_surface()
        self.menu_bg_surface = self._build_menu_bg_surface()

        # Clickable hitboxes populated per screen
        self.hitboxes: Dict[str, pygame.Rect] = {}
        self.pip_rect: Optional[pygame.Rect] = None
        self.calib_video_rect: Optional[pygame.Rect] = None
        self._anim_time: float = 0.0

    def _build_stadium_surface(self) -> pygame.Surface:
        surf = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT)).convert()

        # Sky gradient
        for y in range(0, 195):
            t = y / 194.0
            col = (
                int(COL_SKY_TOP[0] + (COL_SKY_BOT[0] - COL_SKY_TOP[0]) * t),
                int(COL_SKY_TOP[1] + (COL_SKY_BOT[1] - COL_SKY_TOP[1]) * t),
                int(COL_SKY_TOP[2] + (COL_SKY_BOT[2] - COL_SKY_TOP[2]) * t),
            )
            pygame.draw.line(surf, col, (0, y), (SCREEN_WIDTH, y))

        # Cute cartoon clouds
        for cx, cy, sc in ((140, 56, 1.0), (410, 42, 0.85), (840, 52, 1.1), (1130, 68, 0.9)):
            for dx, dy, r in ((-28, 8, 22), (0, 0, 30), (30, 8, 22)):
                pygame.draw.circle(
                    surf,
                    (230, 245, 255),
                    (int(cx + dx * sc), int(cy + dy * sc) + 3),
                    int(r * sc),
                )
                pygame.draw.circle(
                    surf,
                    COL_WHITE,
                    (int(cx + dx * sc), int(cy + dy * sc)),
                    int(r * sc),
                )

        # Mushroom Kingdom rolling hills
        for hx, rx, ry, col in (
            (180, 240, 120, COL_HILL_FAR),
            (620, 320, 130, COL_HILL_FAR),
            (1080, 260, 125, COL_HILL_FAR),
            (60, 200, 95, COL_HILL_NEAR),
            (420, 220, 102, COL_HILL_NEAR),
            (870, 230, 104, COL_HILL_NEAR),
            (1210, 190, 92, COL_HILL_NEAR),
        ):
            pygame.draw.ellipse(surf, col, pygame.Rect(hx - rx, 190 - ry, rx * 2, ry * 2))
            pygame.draw.ellipse(
                surf,
                (min(255, col[0] + 24), min(255, col[1] + 28), min(255, col[2] + 22)),
                pygame.Rect(hx - rx // 2, 190 - ry + 14, rx // 2, ry // 3),
            )

        # Stadium perimeter wall & festive pennant banners
        pygame.draw.rect(surf, COL_STADIUM_WALL, pygame.Rect(0, 166, SCREEN_WIDTH, 28))
        pygame.draw.rect(surf, COL_STADIUM_TRIM, pygame.Rect(0, 164, SCREEN_WIDTH, 5))
        flag_colors = [(242, 68, 68), (255, 214, 52), (64, 210, 104), (64, 174, 255)]
        for i, fx in enumerate(range(16, SCREEN_WIDTH, 42)):
            fc = flag_colors[i % len(flag_colors)]
            pygame.draw.polygon(surf, fc, [(fx, 169), (fx + 30, 169), (fx + 15, 190)])

        # Stadium floor (outer green turf + inner terracotta arena)
        pygame.draw.rect(surf, COL_FLOOR_OUTER, pygame.Rect(0, 194, SCREEN_WIDTH, SCREEN_HEIGHT - 194))
        arena_pts = [
            project_3d(-1.75, -1.35, -0.18)[:2],
            project_3d(1.75, -1.35, -0.18)[:2],
            project_3d(1.85, 1.38, -0.18)[:2],
            project_3d(-1.85, 1.38, -0.18)[:2],
        ]
        pygame.draw.polygon(surf, COL_FLOOR_INNER, arena_pts)
        pygame.draw.polygon(surf, (238, 224, 200), arena_pts, width=3)

        # Table drop shadow & sturdy legs
        shadow_pts = [
            project_3d(-1.04, -1.02, -0.175)[:2],
            project_3d(1.04, -1.02, -0.175)[:2],
            project_3d(1.06, 1.02, -0.175)[:2],
            project_3d(-1.06, 1.02, -0.175)[:2],
        ]
        pygame.draw.polygon(surf, (132, 68, 48), shadow_pts)

        for lx, ly in ((-0.86, -0.86), (0.86, -0.86), (-0.86, 0.86), (0.86, 0.86)):
            top_pt = project_3d(lx, ly, -0.02)[:2]
            bot_pt = project_3d(lx, ly, -0.17)[:2]
            pygame.draw.line(surf, COL_TABLE_LEG, top_pt, bot_pt, 10)
            pygame.draw.line(surf, (74, 86, 110), top_pt, bot_pt, 3)

        # 3D Table Side Skirts (front & sides)
        tl = project_3d(-1.0, -1.0, 0.0)[:2]
        tr = project_3d(1.0, -1.0, 0.0)[:2]
        br = project_3d(1.0, 1.0, 0.0)[:2]
        bl = project_3d(-1.0, 1.0, 0.0)[:2]
        skirt_h = 16
        pygame.draw.polygon(
            surf,
            COL_TABLE_SIDE,
            [bl, br, (br[0], br[1] + skirt_h), (bl[0], bl[1] + skirt_h)],
        )
        pygame.draw.polygon(
            surf,
            (14, 52, 115),
            [tl, bl, (bl[0], bl[1] + skirt_h - 4), (tl[0], tl[1] + skirt_h - 4)],
        )
        pygame.draw.polygon(
            surf,
            (14, 52, 115),
            [tr, br, (br[0], br[1] + skirt_h - 4), (tr[0], tr[1] + skirt_h - 4)],
        )

        # Table Top Surface with crisp perspective stripes
        pygame.draw.polygon(surf, COL_TABLE_TOP, [tl, tr, br, bl])
        for sx in (-0.6, -0.2, 0.2, 0.6):
            p0 = project_3d(sx, -1.0, 0.0)[:2]
            p1 = project_3d(sx + 0.2, -1.0, 0.0)[:2]
            p2 = project_3d(sx + 0.2, 1.0, 0.0)[:2]
            p3 = project_3d(sx, 1.0, 0.0)[:2]
            pygame.draw.polygon(surf, COL_TABLE_TOP_LIGHT, [p0, p1, p2, p3])

        # Crisp white table borders & center doubles line
        pygame.draw.line(surf, COL_TABLE_EDGE, tl, tr, 3)
        pygame.draw.line(surf, COL_TABLE_EDGE, tr, br, 3)
        pygame.draw.line(surf, COL_TABLE_EDGE, br, bl, 4)
        pygame.draw.line(surf, COL_TABLE_EDGE, bl, tl, 3)

        center_far = project_3d(0.0, -1.0, 0.0)[:2]
        center_near = project_3d(0.0, 1.0, 0.0)[:2]
        pygame.draw.line(surf, (226, 240, 255), center_far, center_near, 2)

        return surf

    def _build_menu_bg_surface(self) -> pygame.Surface:
        surf = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT)).convert()
        for y in range(SCREEN_HEIGHT):
            t = y / float(SCREEN_HEIGHT - 1)
            col = (
                int(24 + 24 * t),
                int(68 + 68 * t),
                int(164 + 62 * t),
            )
            pygame.draw.line(surf, col, (0, y), (SCREEN_WIDTH, y))
        # Subtle cheerful diagonal court grid accents
        for x in range(-200, SCREEN_WIDTH + 200, 96):
            pygame.draw.line(surf, (46, 102, 204), (x, 0), (x + 180, SCREEN_HEIGHT), 2)
        return surf

    def _draw_text_shadow(
        self,
        surface: pygame.Surface,
        text: str,
        font: pygame.font.Font,
        color: Tuple[int, int, int],
        pos: Tuple[int, int],
        center: bool = False,
        shadow_col: Tuple[int, int, int] = (14, 18, 30),
        offset: int = 2,
    ) -> pygame.Rect:
        sh = font.render(text, True, shadow_col)
        fg = font.render(text, True, color)
        rect = fg.get_rect(center=pos) if center else fg.get_rect(topleft=pos)
        surface.blit(sh, rect.move(offset, offset))
        surface.blit(fg, rect)
        return rect

    def _draw_net(self, surface: pygame.Surface, ox: int = 0, oy: int = 0) -> None:
        l_bot = project_3d(-1.08, 0.0, 0.0)[:2]
        r_bot = project_3d(1.08, 0.0, 0.0)[:2]
        l_top = project_3d(-1.08, 0.0, NET_HEIGHT)[:2]
        r_top = project_3d(1.08, 0.0, NET_HEIGHT)[:2]

        lb = (l_bot[0] + ox, l_bot[1] + oy)
        rb = (r_bot[0] + ox, r_bot[1] + oy)
        lt = (l_top[0] + ox, l_top[1] + oy)
        rt = (r_top[0] + ox, r_top[1] + oy)

        # Semi-transparent dark blue mesh backing
        mesh_surf = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        pygame.draw.polygon(mesh_surf, (235, 245, 255, 115), [lt, rt, rb, lb])
        # Mesh lines
        steps_x = 22
        for i in range(steps_x + 1):
            u = i / float(steps_x)
            px0 = int(lt[0] + (rt[0] - lt[0]) * u)
            py0 = int(lt[1] + (rt[1] - lt[1]) * u)
            px1 = int(lb[0] + (rb[0] - lb[0]) * u)
            py1 = int(lb[1] + (rb[1] - lb[1]) * u)
            pygame.draw.line(mesh_surf, (*COL_NET_MESH, 145), (px0, py0), (px1, py1), 1)
        for v in (0.33, 0.66):
            p_left = (int(lt[0] + (lb[0] - lt[0]) * v), int(lt[1] + (lb[1] - lt[1]) * v))
            p_right = (int(rt[0] + (rb[0] - rt[0]) * v), int(rt[1] + (rb[1] - rt[1]) * v))
            pygame.draw.line(mesh_surf, (*COL_NET_MESH, 150), p_left, p_right, 1)
        surface.blit(mesh_surf, (0, 0))

        # Net posts & crisp white top tape
        pygame.draw.line(surface, (42, 52, 72), lb, (lt[0], lt[1] - 4), 6)
        pygame.draw.line(surface, (42, 52, 72), rb, (rt[0], rt[1] - 4), 6)
        pygame.draw.line(surface, COL_NET_TOP, lt, rt, 4)

    def _draw_star_spot(self, surface: pygame.Surface, spot: StarSpot, ox: int = 0, oy: int = 0) -> None:
        sx, sy, persp = project_3d(spot.x, spot.y, 0.0)
        sx += ox
        sy += oy
        pulse = 1.0 + 0.14 * math.sin(spot.pulse)
        rx = int(34 * persp * pulse)
        ry = int(17 * persp * pulse)
        glow_rect = pygame.Rect(sx - rx, sy - ry, rx * 2, ry * 2)
        pygame.draw.ellipse(surface, (255, 224, 58), glow_rect, width=3)
        _draw_star_poly(
            surface,
            sx,
            sy,
            outer_r=15 * persp * pulse,
            inner_r=7 * persp * pulse,
            color=(255, 232, 68),
            outline=(235, 134, 18),
            rot=-math.pi / 2.0 + math.sin(spot.pulse * 0.4) * 0.15,
        )

    def _draw_powerup(self, surface: pygame.Surface, item: PowerUpItem, ox: int = 0, oy: int = 0) -> None:
        bz = item.z + math.sin(item.bob_phase) * 0.03
        sx, sy, persp = project_3d(item.x, item.y, bz)
        gx, gy, _ = project_3d(item.x, item.y, 0.0)
        sx += ox
        sy += oy
        gx += ox
        gy += oy

        # Shadow on table
        pygame.draw.ellipse(
            surface,
            (18, 56, 128),
            pygame.Rect(gx - int(14 * persp), gy - int(6 * persp), int(28 * persp), int(12 * persp)),
        )

        _, col = ITEM_INFO.get(item.kind, ("ITEM", COL_GOLD))
        r = max(14, int(20 * persp))
        pygame.draw.circle(surface, COL_WHITE, (sx, sy), r + 3)
        pygame.draw.circle(surface, col, (sx, sy), r)

        if item.kind == ITEM_MUSHROOM:
            # Cute Mushroom icon
            pygame.draw.circle(surface, COL_WHITE, (sx, sy + 4), max(5, r // 2))
            pygame.draw.ellipse(
                surface,
                (238, 46, 46),
                pygame.Rect(sx - r + 3, sy - r + 2, (r - 3) * 2, r),
            )
            pygame.draw.circle(surface, COL_WHITE, (sx - 5, sy - 5), 3)
            pygame.draw.circle(surface, COL_WHITE, (sx + 5, sy - 4), 3)
        elif item.kind == ITEM_LIGHTNING:
            pts = [
                (sx + 3, sy - r + 4),
                (sx - 6, sy + 1),
                (sx + 1, sy + 1),
                (sx - 3, sy + r - 4),
                (sx + 7, sy - 2),
                (sx, sy - 2),
            ]
            pygame.draw.polygon(surface, (255, 255, 210), pts)
        elif item.kind == ITEM_FIRE:
            pygame.draw.circle(surface, (255, 238, 92), (sx, sy - 2), max(5, r // 2))
            pygame.draw.circle(surface, (255, 92, 32), (sx, sy - 2), max(3, r // 3))
            pygame.draw.rect(surface, (52, 198, 72), pygame.Rect(sx - 2, sy + 4, 4, 7))
        else:
            _draw_star_poly(
                surface,
                sx,
                sy,
                outer_r=r * 0.78,
                inner_r=r * 0.36,
                color=(255, 250, 140),
                outline=(210, 130, 15),
            )

    def _draw_ball_and_shadow(
        self, surface: pygame.Surface, ball: Ball, ox: int = 0, oy: int = 0
    ) -> None:
        # Predicted landing ring on receiver side
        if ball.active:
            tx, ty = ball.predicted_landing
            lx, ly, l_persp = project_3d(tx, ty, 0.0)
            lx += ox
            ly += oy
            ring_col = SHOT_COLORS.get(ball.shot_type, COL_WHITE)
            rx = max(8, int(18 * l_persp))
            ry = max(4, int(9 * l_persp))
            pygame.draw.ellipse(surface, ring_col, pygame.Rect(lx - rx, ly - ry, rx * 2, ry * 2), 2)

        # Ground/Table shadow directly below ball
        shadow_z = 0.0 if (abs(ball.x) <= 1.03 and abs(ball.y) <= 1.03) else -0.175
        sh_x, sh_y, sh_p = project_3d(ball.x, ball.y, shadow_z)
        sh_x += ox
        sh_y += oy
        sh_factor = max(0.35, 1.0 - ball.z * 0.9)
        srx = max(4, int(11 * sh_p * sh_factor))
        sry = max(2, int(5 * sh_p * sh_factor))
        pygame.draw.ellipse(surface, (16, 46, 102), pygame.Rect(sh_x - srx, sh_y - sry, srx * 2, sry * 2))

        # Ball body
        bx, by, bp = project_3d(ball.x, ball.y, ball.z)
        bx += ox
        by += oy
        rad = max(5, int(10 * bp))
        glow_col = SHOT_COLORS.get(ball.shot_type, COL_WHITE)
        if ball.is_fire_shot:
            glow_col = (255, 118, 36)
        elif ball.shot_type == SHOT_SPECIAL:
            glow_col = (255, 232, 68)

        pygame.draw.circle(surface, glow_col, (bx, by), rad + 3)
        pygame.draw.circle(surface, (255, 246, 214) if ball.shot_type != SHOT_SPECIAL else (255, 255, 150), (bx, by), rad)
        pygame.draw.circle(surface, COL_WHITE, (bx - max(1, rad // 3), by - max(1, rad // 3)), max(2, rad // 3))

    def _draw_character(
        self,
        surface: pygame.Surface,
        char: CharacterEntity,
        ball: Ball,
        ox: int = 0,
        oy: int = 0,
        translucent_near: bool = False,
    ) -> None:
        sx, sy, persp = project_3d(char.x, char.y, -0.17)
        sx += ox
        sy += oy
        sc = persp * char.visual_scale()

        # Aura / Star / Fire floor rings
        if char.charge > 0.05 and char.charging_shot is not None:
            aura_col = SHOT_COLORS.get(char.charging_shot, COL_GOLD)
            if char.charge >= 0.85:
                aura_col = COL_GOLD
            arx = int((34 + 14 * char.charge) * sc)
            ary = int((15 + 6 * char.charge) * sc)
            pygame.draw.ellipse(surface, aura_col, pygame.Rect(sx - arx, sy - ary, arx * 2, ary * 2), 4)

        if char.star_timer > 0.0:
            pulse = 1.0 + 0.1 * math.sin(self._anim_time * 14.0)
            pygame.draw.ellipse(
                surface,
                (255, 236, 72),
                pygame.Rect(sx - int(42 * sc * pulse), sy - int(18 * sc * pulse), int(84 * sc * pulse), int(36 * sc * pulse)),
                3,
            )

        # Shadow
        pygame.draw.ellipse(
            surface,
            (118, 62, 44),
            pygame.Rect(sx - int(26 * sc), sy - int(10 * sc), int(52 * sc), int(20 * sc)),
        )

        # Draw character onto a small local sprite surface so near player can be gently translucent
        w_loc, h_loc = int(150 * sc) + 20, int(170 * sc) + 20
        w_loc = max(90, w_loc)
        h_loc = max(100, h_loc)
        loc = pygame.Surface((w_loc, h_loc), pygame.SRCALPHA)
        cx = w_loc // 2
        foot_y = h_loc - 16

        spec: CharacterSpec = char.spec
        bob = abs(math.sin(char.walk_phase)) * 6.0 * sc
        foot_l = math.sin(char.walk_phase) * 7.0 * sc
        foot_r = -foot_l

        # Shoes
        shoe_col = (130, 68, 28) if spec.id != "dino" else (52, 186, 255)
        pygame.draw.ellipse(
            loc,
            shoe_col,
            pygame.Rect(int(cx - 18 * sc), int(foot_y - 10 * sc + foot_l * 0.4), int(16 * sc), int(10 * sc)),
        )
        pygame.draw.ellipse(
            loc,
            shoe_col,
            pygame.Rect(int(cx + 2 * sc), int(foot_y - 10 * sc + foot_r * 0.4), int(16 * sc), int(10 * sc)),
        )

        # Torso / Overalls
        body_y = int(foot_y - 46 * sc - bob)
        body_rect = pygame.Rect(int(cx - 21 * sc), body_y, int(42 * sc), int(38 * sc))
        pygame.draw.ellipse(loc, spec.primary_color, body_rect)
        # Overalls / dress accent
        over_rect = pygame.Rect(int(cx - 17 * sc), int(body_y + 13 * sc), int(34 * sc), int(25 * sc))
        pygame.draw.ellipse(loc, spec.secondary_color, over_rect)
        pygame.draw.circle(loc, spec.accent_color, (int(cx - 8 * sc), int(body_y + 18 * sc)), max(2, int(3.5 * sc)))
        pygame.draw.circle(loc, spec.accent_color, (int(cx + 8 * sc), int(body_y + 18 * sc)), max(2, int(3.5 * sc)))

        # Head
        head_y = int(body_y - 18 * sc)
        head_r = int(20 * sc)
        pygame.draw.circle(loc, spec.skin_color, (cx, head_y), head_r)
        pygame.draw.circle(loc, COL_BLACK, (cx, head_y), head_r, width=2)

        # Eyes looking gently toward ball
        look_dx = max(-4.0, min(4.0, (ball.x - char.x) * 4.0)) * sc
        if char.side == "ai":
            pygame.draw.circle(loc, COL_WHITE, (int(cx - 7 * sc + look_dx), int(head_y - 1 * sc)), max(2, int(4 * sc)))
            pygame.draw.circle(loc, COL_WHITE, (int(cx + 7 * sc + look_dx), int(head_y - 1 * sc)), max(2, int(4 * sc)))
            pygame.draw.circle(loc, COL_BLACK, (int(cx - 7 * sc + look_dx * 1.2), int(head_y - 1 * sc)), max(1, int(2.2 * sc)))
            pygame.draw.circle(loc, COL_BLACK, (int(cx + 7 * sc + look_dx * 1.2), int(head_y - 1 * sc)), max(1, int(2.2 * sc)))

        # Hat / Crown / Horns / Crest
        if spec.hat_style == "cap":
            pygame.draw.arc(
                loc,
                spec.primary_color,
                pygame.Rect(cx - head_r - 2, head_y - head_r - 7, (head_r + 2) * 2, head_r * 2),
                0.0,
                math.pi,
                max(5, int(12 * sc)),
            )
            pygame.draw.ellipse(
                loc,
                spec.primary_color,
                pygame.Rect(cx - head_r, head_y - head_r - 6, head_r * 2, int(18 * sc)),
            )
            pygame.draw.circle(loc, COL_WHITE, (cx, int(head_y - head_r * 0.58)), max(3, int(6 * sc)))
        elif spec.hat_style == "crown":
            crown_pts = [
                (int(cx - 14 * sc), int(head_y - head_r + 3)),
                (int(cx - 11 * sc), int(head_y - head_r - 12 * sc)),
                (int(cx - 4 * sc), int(head_y - head_r - 4 * sc)),
                (cx, int(head_y - head_r - 15 * sc)),
                (int(cx + 4 * sc), int(head_y - head_r - 4 * sc)),
                (int(cx + 11 * sc), int(head_y - head_r - 12 * sc)),
                (int(cx + 14 * sc), int(head_y - head_r + 3)),
            ]
            pygame.draw.polygon(loc, COL_GOLD, crown_pts)
            pygame.draw.polygon(loc, (180, 120, 12), crown_pts, 2)
        elif spec.hat_style == "horns":
            # Koopa horns & crest
            pygame.draw.polygon(
                loc,
                (255, 248, 210),
                [
                    (int(cx - 14 * sc), int(head_y - 10 * sc)),
                    (int(cx - 22 * sc), int(head_y - 26 * sc)),
                    (int(cx - 6 * sc), int(head_y - 16 * sc)),
                ],
            )
            pygame.draw.polygon(
                loc,
                (255, 248, 210),
                [
                    (int(cx + 14 * sc), int(head_y - 10 * sc)),
                    (int(cx + 22 * sc), int(head_y - 26 * sc)),
                    (int(cx + 6 * sc), int(head_y - 16 * sc)),
                ],
            )
            pygame.draw.circle(loc, (226, 48, 42), (cx, int(head_y - head_r)), max(3, int(7 * sc)))
        else:
            # Dino spikes
            for idx, dx in enumerate((-8, 0, 8)):
                pygame.draw.circle(loc, (240, 88, 42), (int(cx + dx * sc), int(head_y - head_r + idx)), max(3, int(6 * sc)))

        # Animated Ping-Pong Paddle
        pad_scale = 1.40 if char.mushroom_timer > 0.0 else 1.0
        swing_prog = 0.0
        if char.swing_timer > 0.0:
            swing_prog = 1.0 - (char.swing_timer / char.swing_duration)

        side_dir = char.swing_dir if char.swing_timer > 0.0 else (1.0 if ball.x >= char.x else -1.0)
        base_ang = (-0.55 if char.side == "player" else 2.55) + side_dir * (-0.9 + 1.8 * math.sin(swing_prog * math.pi))
        hand_x = cx + int(side_dir * 26 * sc)
        hand_y = body_y + int(16 * sc)
        pad_cx = int(hand_x + math.cos(base_ang) * 18 * sc * pad_scale)
        pad_cy = int(hand_y + math.sin(base_ang) * 18 * sc * pad_scale)

        # Handle & rubber face
        pygame.draw.line(loc, (176, 118, 56), (hand_x, hand_y), (pad_cx, pad_cy), max(3, int(5 * sc)))
        pad_r = max(7, int(13 * sc * pad_scale))
        pad_col = (232, 46, 46) if char.side == "player" else (36, 42, 54)
        pygame.draw.circle(loc, (238, 206, 148), (pad_cx, pad_cy), pad_r + 2)
        pygame.draw.circle(loc, pad_col, (pad_cx, pad_cy), pad_r)

        if char.has_fire_buff:
            pygame.draw.circle(loc, (255, 130, 32), (pad_cx, pad_cy), pad_r + 5, 3)

        if translucent_near:
            loc.set_alpha(205)

        surface.blit(loc, (sx - cx, sy - foot_y))

    def _draw_energy_bar(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        label: str,
        energy: float,
        is_player: bool,
    ) -> None:
        frac = max(0.0, min(1.0, energy / MAX_ENERGY))
        ready = energy >= MAX_ENERGY - 0.1
        pygame.draw.rect(surface, (18, 24, 42), rect, border_radius=8)
        if frac > 0.01:
            fill_w = max(8, int((rect.width - 4) * frac))
            if ready:
                pulse = int(35 * math.sin(self._anim_time * 10.0))
                bar_col = (255, min(255, 215 + pulse), 48)
            else:
                bar_col = (64, 204, 255) if is_player else (255, 118, 58)
            pygame.draw.rect(
                surface,
                bar_col,
                pygame.Rect(rect.x + 2, rect.y + 2, fill_w, rect.height - 4),
                border_radius=6,
            )
        border_col = COL_GOLD if ready else COL_PANEL_BORDER
        pygame.draw.rect(surface, border_col, rect, width=2, border_radius=8)
        txt = f"{label}: {int(energy)}%"
        if ready and is_player:
            txt = "* ESPECIAL PRONTO! [CLIQUE / E] *"
        self._draw_text_shadow(
            surface,
            txt,
            self.font_xs,
            COL_BLACK if (ready and is_player) else COL_WHITE,
            rect.center,
            center=True,
            shadow_col=(255, 255, 255) if (ready and is_player) else (10, 14, 24),
            offset=1,
        )

    def _blit_preview_rgb(
        self, surface: pygame.Surface, preview_rgb: Any, dest_rect: pygame.Rect
    ) -> None:
        h, w = preview_rgb.shape[:2]
        cam_surf = pygame.image.frombuffer(preview_rgb.tobytes(), (w, h), "RGB")
        if (w, h) != (dest_rect.width, dest_rect.height):
            cam_surf = pygame.transform.smoothscale(cam_surf, (dest_rect.width, dest_rect.height))
        surface.blit(cam_surf, dest_rect.topleft)

    def draw_gameplay(
        self,
        surface: pygame.Surface,
        dt: float,
        player: CharacterEntity,
        ai: CharacterEntity,
        ball: Ball,
        star_spot: Optional[StarSpot],
        powerup: Optional[PowerUpItem],
        effects: EffectsManager,
        cam_state: CameraState,
        control_mode: str,
        auto_swing: bool,
        show_pip: bool,
        score_player: int,
        score_ai: int,
        server: str,
        points_to_win: int,
        difficulty_name: str,
        fps: float,
        banner_text: str = "",
    ) -> None:
        self._anim_time += dt
        self.hitboxes.clear()
        ox, oy = effects.get_shake_offset()

        # 1. Cached stadium + table
        surface.blit(self.stadium_surface, (ox, oy))

        # 2. Star spot & table effects
        if star_spot is not None:
            self._draw_star_spot(surface, star_spot, ox, oy)
        effects.draw_table_effects(surface, ox, oy)

        # 3. Depth-sorted entities & net
        self._draw_character(surface, ai, ball, ox, oy, translucent_near=False)
        if ball.y < 0.0:
            self._draw_ball_and_shadow(surface, ball, ox, oy)
            effects.draw_air_effects(surface, ox, oy)

        self._draw_net(surface, ox, oy)

        if powerup is not None:
            self._draw_powerup(surface, powerup, ox, oy)

        if ball.y >= 0.0:
            self._draw_ball_and_shadow(surface, ball, ox, oy)
            effects.draw_air_effects(surface, ox, oy)

        self._draw_character(surface, player, ball, ox, oy, translucent_near=True)
        effects.draw_popups(surface, self.font_md, self.font_lg)

        # 4. Top-Left Scoreboard
        sb_rect = pygame.Rect(18, 14, 342, 90)
        _draw_rounded_rect_alpha(surface, sb_rect, COL_DARK_UI, 215, 14, COL_PANEL_BORDER, 2)

        # Player row
        pygame.draw.circle(surface, player.spec.primary_color, (40, 38), 11)
        pygame.draw.circle(surface, COL_WHITE, (40, 38), 11, 2)
        self._draw_text_shadow(surface, player.spec.name, self.font_sm, COL_WHITE, (58, 28))
        if server == "player":
            pygame.draw.circle(surface, COL_GOLD, (254, 38), 6)
        self._draw_text_shadow(surface, str(score_player), self.font_lg, COL_GOLD, (315, 38), center=True)

        # AI row
        pygame.draw.circle(surface, ai.spec.primary_color, (40, 76), 11)
        pygame.draw.circle(surface, COL_WHITE, (40, 76), 11, 2)
        self._draw_text_shadow(surface, f"{ai.spec.name} (IA)", self.font_sm, COL_TEXT_MUTED, (58, 66))
        if server == "ai":
            pygame.draw.circle(surface, COL_GOLD, (254, 76), 6)
        self._draw_text_shadow(surface, str(score_ai), self.font_lg, COL_WHITE, (315, 76), center=True)

        # Deuce / Match point pill below scoreboard
        status_badge = ""
        if score_player >= points_to_win - 1 and score_ai >= points_to_win - 1:
            if score_player == score_ai:
                status_badge = "EMPATE! VAI A DOIS!"
            else:
                status_badge = "VANTAGEM!"
        elif score_player >= points_to_win - 1 or score_ai >= points_to_win - 1:
            status_badge = "MATCH POINT!"
        if status_badge:
            b_rect = pygame.Rect(18, 108, 200, 26)
            _draw_rounded_rect_alpha(surface, b_rect, (220, 62, 48), 230, 8, COL_GOLD, 2)
            self._draw_text_shadow(surface, status_badge, self.font_xs, COL_WHITE, b_rect.center, center=True)

        # 5. Energy Gauges
        en_rect = pygame.Rect(374, 14, 268, 90)
        _draw_rounded_rect_alpha(surface, en_rect, COL_DARK_UI, 210, 14, COL_PANEL_BORDER, 2)
        self._draw_text_shadow(surface, "ENERGIA ESPECIAL", self.font_xs, COL_GOLD, (388, 20))
        self._draw_energy_bar(surface, pygame.Rect(386, 40, 244, 24), "Você", player.energy, True)
        self._draw_energy_bar(surface, pygame.Rect(386, 70, 244, 22), "Rival", ai.energy, False)

        # Active Power-Up badges under Energy Bar
        active_buffs = []
        if player.mushroom_timer > 0:
            active_buffs.append((f"Cogumelo {player.mushroom_timer:.0f}s", (240, 74, 74)))
        if player.star_timer > 0:
            active_buffs.append((f"Estrela {player.star_timer:.0f}s", COL_GOLD))
        if player.has_fire_buff:
            active_buffs.append(("Flor de Fogo!", (255, 128, 36)))
        if player.lightning_timer > 0:
            active_buffs.append((f"Raio -{player.lightning_timer:.0f}s", (235, 205, 50)))
        for idx, (btxt, bcol) in enumerate(active_buffs[:3]):
            br = pygame.Rect(374 + idx * 124, 108, 118, 24)
            _draw_rounded_rect_alpha(surface, br, COL_DARK_UI, 220, 8, bcol, 2)
            self._draw_text_shadow(surface, btxt, self.font_xs, bcol, br.center, center=True)

        # 6. Top-Right Control & FPS Pill
        ctrl_rect = pygame.Rect(838, 14, 424, 64)
        _draw_rounded_rect_alpha(surface, ctrl_rect, COL_DARK_UI, 210, 14, COL_PANEL_BORDER, 2)
        ctrl_label = {
            CONTROL_KEYBOARD: "MODO: TECLADO",
            CONTROL_CAMERA: f"CÂMERA: {cam_state.mode_label.upper()}",
            CONTROL_HYBRID: f"HÍBRIDO: {cam_state.mode_label.upper()}",
        }.get(control_mode, "TECLADO")
        self._draw_text_shadow(surface, ctrl_label, self.font_sm, COL_CYAN, (854, 23))
        self._draw_text_shadow(surface, f"{int(fps)} FPS", self.font_xs, COL_GREEN, (1200, 25))
        auto_str = "ON" if auto_swing else "OFF"
        self._draw_text_shadow(
            surface,
            f"[ESC] Pausa  [Tab] Câmera  [T] Auto-Rebate: {auto_str}",
            self.font_xs,
            COL_TEXT_MUTED,
            (854, 50),
        )

        # 7. Serve / Point Banner
        if banner_text:
            ban_rect = pygame.Rect(SCREEN_WIDTH // 2 - 220, 118, 440, 44)
            _draw_rounded_rect_alpha(surface, ban_rect, (22, 30, 56), 225, 12, COL_GOLD, 2)
            self._draw_text_shadow(surface, banner_text, self.font_md, COL_GOLD, ban_rect.center, center=True)

        # 8. Bottom-Left Shot Legend
        leg_rect = pygame.Rect(18, 672, 920, 34)
        _draw_rounded_rect_alpha(surface, leg_rect, COL_DARK_UI, 200, 10, COL_PANEL_BORDER, 1)
        self._draw_text_shadow(
            surface,
            "[WASD/Setas/Analógico] Mover  •  [J/A] Topspin  •  [K/B] Curva  •  [L/X] Smash  •  [I/Y] Lob  •  [Clique/E/RB] Especial",
            self.font_xs,
            COL_WHITE,
            (32, 681),
        )

        # 9. Bottom-Right PiP Webcam Preview
        self.pip_rect = None
        if control_mode in (CONTROL_CAMERA, CONTROL_HYBRID) and show_pip:
            pip_box = pygame.Rect(1078, 540, 188, 166)
            _draw_rounded_rect_alpha(surface, pip_box, COL_DARK_UI, 225, 12, COL_CYAN if cam_state.tracking else COL_PANEL_BORDER, 2)
            vid_rect = pygame.Rect(pip_box.x + 4, pip_box.y + 24, 180, 135)
            self.pip_rect = vid_rect
            header = f"CÂMERA {'ATIVA' if cam_state.tracking else 'PRONTO'} [F3]"
            self._draw_text_shadow(
                surface,
                header,
                self.font_xs,
                COL_GREEN if cam_state.tracking else COL_GOLD,
                (pip_box.x + 10, pip_box.y + 5),
            )
            if cam_state.preview_rgb is not None:
                self._blit_preview_rgb(surface, cam_state.preview_rgb, vid_rect)
            else:
                pygame.draw.rect(surface, (18, 22, 34), vid_rect)
                self._draw_text_shadow(
                    surface,
                    "Sem Webcam" if not cam_state.connected else "Iniciando...",
                    self.font_xs,
                    COL_TEXT_MUTED,
                    vid_rect.center,
                    center=True,
                )

    def _draw_mini_portrait(self, surface: pygame.Surface, ch: CharacterSpec, cx: int, cy: int) -> None:
        pygame.draw.circle(surface, ch.skin_color, (cx, cy + 4), 16)
        pygame.draw.circle(surface, COL_BLACK, (cx, cy + 4), 16, 2)
        if ch.hat_style == "cap":
            pygame.draw.ellipse(surface, ch.primary_color, pygame.Rect(cx - 17, cy - 15, 34, 16))
            pygame.draw.circle(surface, COL_WHITE, (cx, cy - 8), 5)
        elif ch.hat_style == "crown":
            pts = [(cx - 11, cy - 9), (cx - 9, cy - 20), (cx - 3, cy - 13), (cx, cy - 22), (cx + 3, cy - 13), (cx + 9, cy - 20), (cx + 11, cy - 9)]
            pygame.draw.polygon(surface, COL_GOLD, pts)
        elif ch.hat_style == "horns":
            pygame.draw.polygon(surface, (255, 248, 210), [(cx - 11, cy - 6), (cx - 18, cy - 19), (cx - 5, cy - 11)])
            pygame.draw.polygon(surface, (255, 248, 210), [(cx + 11, cy - 6), (cx + 18, cy - 19), (cx + 5, cy - 11)])
            pygame.draw.circle(surface, (226, 48, 42), (cx, cy - 11), 5)
        else:
            for dx in (-6, 0, 6):
                pygame.draw.circle(surface, (240, 88, 42), (cx + dx, cy - 12), 4)
        pygame.draw.circle(surface, COL_BLACK, (cx - 5, cy + 4), 2)
        pygame.draw.circle(surface, COL_BLACK, (cx + 5, cy + 4), 2)

    def draw_main_menu(
        self,
        surface: pygame.Surface,
        dt: float,
        player_idx: int,
        ai_idx: int,
        diff_idx: int,
        control_idx: int,
        cam_mode_idx: int,
        points_idx: int,
        items_enabled: bool,
        muted: bool,
        cam_state: CameraState,
    ) -> None:
        self._anim_time += dt
        self.hitboxes.clear()
        surface.blit(self.menu_bg_surface, (0, 0))

        # Title Header
        self._draw_text_shadow(
            surface,
            "SUPER PING-PONG TENNIS",
            self.font_xl,
            COL_GOLD,
            (SCREEN_WIDTH // 2, 46),
            center=True,
            offset=4,
        )
        self._draw_text_shadow(
            surface,
            "Edição Reino Cogumelo  •  Teclado, Controle (Gamepad) & Câmera",
            self.font_sm,
            COL_WHITE,
            (SCREEN_WIDTH // 2, 86),
            center=True,
        )

        # Left Panel: Characters & Rival
        left_panel = pygame.Rect(44, 114, 584, 488)
        _draw_rounded_rect_alpha(surface, left_panel, COL_PANEL_BG, 232, 18, COL_PANEL_BORDER, 2)

        self._draw_text_shadow(surface, "1. SEU PERSONAGEM", self.font_md, COL_GOLD, (66, 130))
        for idx, ch in enumerate(CHARACTERS):
            card = pygame.Rect(64 + idx * 110, 166, 100, 92)
            self.hitboxes[f"char_{idx}"] = card
            selected = idx == player_idx
            bg = (52, 84, 152) if selected else (26, 36, 62)
            border = COL_GOLD if selected else (76, 98, 146)
            _draw_rounded_rect_alpha(surface, card, bg, 240, 12, border, 3 if selected else 1)
            self._draw_mini_portrait(surface, ch, card.centerx, card.y + 38)
            self._draw_text_shadow(surface, ch.name, self.font_xs, COL_WHITE, (card.centerx, card.y + 74), center=True)

        # Selected character details & stat bars
        sel_ch = CHARACTERS[player_idx]
        detail_box = pygame.Rect(64, 268, 544, 126)
        _draw_rounded_rect_alpha(surface, detail_box, (20, 28, 50), 220, 12, sel_ch.primary_color, 2)
        self._draw_text_shadow(
            surface,
            f"{sel_ch.name} — {sel_ch.archetype}",
            self.font_sm,
            COL_GOLD,
            (80, 278),
        )
        self._draw_text_shadow(
            surface,
            f"Especial: {sel_ch.special_name}",
            self.font_xs,
            COL_CYAN,
            (80, 302),
        )

        stats = [
            ("Velocidade", sel_ch.speed / 1.3),
            ("Potência", sel_ch.power / 1.3),
            ("Curva", sel_ch.spin / 1.4),
            ("Alcance", sel_ch.reach / 1.25),
        ]
        for i, (sname, sval) in enumerate(stats):
            col_i = i % 2
            row_i = i // 2
            bx = 80 + col_i * 260
            by = 332 + row_i * 28
            self._draw_text_shadow(surface, sname, self.font_xs, COL_TEXT_MUTED, (bx, by))
            bar_bg = pygame.Rect(bx + 86, by + 2, 150, 14)
            pygame.draw.rect(surface, (36, 48, 76), bar_bg, border_radius=6)
            pygame.draw.rect(
                surface,
                COL_GREEN,
                pygame.Rect(bar_bg.x, bar_bg.y, int(bar_bg.width * min(1.0, sval)), 14),
                border_radius=6,
            )

        # Rival & Cup Difficulty
        self._draw_text_shadow(surface, "2. RIVAL (IA) & COPA", self.font_md, COL_GOLD, (66, 408))
        for idx, ch in enumerate(CHARACTERS):
            rbtn = pygame.Rect(64 + idx * 110, 442, 100, 42)
            self.hitboxes[f"ai_{idx}"] = rbtn
            sel = idx == ai_idx
            _draw_rounded_rect_alpha(
                surface,
                rbtn,
                (108, 44, 62) if sel else (26, 36, 62),
                235,
                10,
                COL_RED if sel else (72, 92, 136),
                2,
            )
            self._draw_text_shadow(surface, ch.name, self.font_xs, COL_WHITE, rbtn.center, center=True)

        for idx, diff in enumerate(DIFFICULTIES):
            dbtn = pygame.Rect(64 + idx * 184, 498, 174, 82)
            self.hitboxes[f"diff_{idx}"] = dbtn
            sel = idx == diff_idx
            _draw_rounded_rect_alpha(
                surface,
                dbtn,
                (44, 72, 128) if sel else (26, 36, 62),
                235,
                12,
                diff.badge_color if sel else (72, 92, 136),
                3 if sel else 1,
            )
            self._draw_text_shadow(
                surface,
                diff.name.split(" (")[0],
                self.font_sm,
                diff.badge_color,
                (dbtn.centerx, dbtn.y + 28),
                center=True,
            )
            self._draw_text_shadow(
                surface,
                f"({diff.short_name})",
                self.font_xs,
                COL_WHITE,
                (dbtn.centerx, dbtn.y + 56),
                center=True,
            )

        # Right Panel: Control, Camera, Rules
        right_panel = pygame.Rect(652, 114, 584, 488)
        _draw_rounded_rect_alpha(surface, right_panel, COL_PANEL_BG, 232, 18, COL_PANEL_BORDER, 2)

        self._draw_text_shadow(surface, "3. CONTROLE & CÂMERA", self.font_md, COL_GOLD, (674, 130))
        short_ctrl_labels = {
            CONTROL_KEYBOARD: ("Teclado", "WASD / Setas"),
            CONTROL_CAMERA: ("Câmera", "Com Assistência"),
            CONTROL_HYBRID: ("Híbrido", "Câmera + Teclado"),
        }
        for idx, (cid, _) in enumerate(CONTROL_MODES):
            cbtn = pygame.Rect(674 + idx * 182, 166, 172, 54)
            self.hitboxes[f"ctrl_{idx}"] = cbtn
            sel = idx == control_idx
            _draw_rounded_rect_alpha(
                surface,
                cbtn,
                (42, 108, 146) if sel else (26, 36, 62),
                235,
                10,
                COL_CYAN if sel else (72, 92, 136),
                3 if sel else 1,
            )
            t_main, t_sub = short_ctrl_labels.get(cid, (cid, ""))
            self._draw_text_shadow(surface, t_main, self.font_sm, COL_WHITE, (cbtn.centerx, cbtn.y + 18), center=True)
            self._draw_text_shadow(surface, t_sub, self.font_xs, COL_TEXT_MUTED, (cbtn.centerx, cbtn.y + 39), center=True)

        self._draw_text_shadow(surface, "Modo da Câmera:", self.font_sm, COL_TEXT_MUTED, (674, 234))
        for idx, (_, mlabel) in enumerate(CAMERA_MODES):
            mbtn = pygame.Rect(674 + idx * 182, 262, 172, 46)
            self.hitboxes[f"cammode_{idx}"] = mbtn
            sel = idx == cam_mode_idx
            _draw_rounded_rect_alpha(
                surface,
                mbtn,
                (50, 96, 136) if sel else (26, 36, 62),
                235,
                10,
                COL_GREEN if sel else (72, 92, 136),
                2,
            )
            self._draw_text_shadow(surface, mlabel, self.font_xs, COL_WHITE, mbtn.center, center=True)

        cal_btn = pygame.Rect(674, 320, 540, 44)
        self.hitboxes["open_calib"] = cal_btn
        _draw_rounded_rect_alpha(surface, cal_btn, (36, 78, 128), 235, 10, COL_CYAN, 2)
        cam_status = (
            f"Webcam #{cam_state.camera_index}: Conectada (Clique p/ Calibrar)"
            if cam_state.connected
            else "Calibrar / Testar Câmera  [C]"
        )
        self._draw_text_shadow(surface, cam_status, self.font_sm, COL_WHITE, cal_btn.center, center=True)

        # Rules
        self._draw_text_shadow(surface, "4. REGRAS DA PARTIDA", self.font_md, COL_GOLD, (674, 382))
        self._draw_text_shadow(surface, "Pontos:", self.font_sm, COL_TEXT_MUTED, (674, 424))
        for idx, pts in enumerate(POINT_OPTIONS):
            pbtn = pygame.Rect(752 + idx * 78, 414, 68, 38)
            self.hitboxes[f"pts_{idx}"] = pbtn
            sel = idx == points_idx
            _draw_rounded_rect_alpha(
                surface,
                pbtn,
                (52, 98, 152) if sel else (26, 36, 62),
                235,
                8,
                COL_GOLD if sel else (72, 92, 136),
                2,
            )
            self._draw_text_shadow(surface, f"{pts} pts", self.font_xs, COL_WHITE, pbtn.center, center=True)

        item_btn = pygame.Rect(994, 414, 220, 38)
        self.hitboxes["toggle_items"] = item_btn
        _draw_rounded_rect_alpha(
            surface,
            item_btn,
            (44, 118, 72) if items_enabled else (62, 42, 48),
            235,
            8,
            COL_GREEN if items_enabled else (140, 82, 82),
            2,
        )
        self._draw_text_shadow(
            surface,
            f"Itens Mario: {'LIGADO' if items_enabled else 'DESLIGADO'}",
            self.font_xs,
            COL_WHITE,
            item_btn.center,
            center=True,
        )

        # Mini controls guide
        tip_box = pygame.Rect(674, 466, 540, 114)
        _draw_rounded_rect_alpha(surface, tip_box, (18, 26, 46), 220, 12, (64, 92, 144), 1)
        tips = [
            "Teclado: WASD/Setas mover • J/Z Topspin • K/X Curva • L/C Smash • I/V Lob",
            "Controle: Analógico/D-Pad • A/× Top • B/○ Curva • X/□ Smash • Y/△ Lob",
            "Especial: 100% Energia + Clique Esq / E / RB (R1) / RT (R2)!",
            "Câmera: Mova sua mão ou raquete colorida; gesto rápido rebate!",
        ]
        for i, line in enumerate(tips):
            self._draw_text_shadow(surface, line, self.font_xs, COL_TEXT_MUTED, (690, 478 + i * 24))

        # Bottom Action Buttons
        web_btn = pygame.Rect(44, 631, 300, 46)
        self.hitboxes["open_web"] = web_btn
        _draw_rounded_rect_alpha(surface, web_btn, (34, 88, 138), 235, 12, COL_CYAN, 2)
        self._draw_text_shadow(
            surface,
            "Versão Web + Câmera [W]",
            self.font_sm,
            COL_WHITE,
            web_btn.center,
            center=True,
        )

        start_btn = pygame.Rect(380, 622, 520, 64)
        self.hitboxes["start_match"] = start_btn
        pulse = int(16 * math.sin(self._anim_time * 5.0))
        _draw_rounded_rect_alpha(
            surface,
            start_btn,
            (38, min(255, 168 + pulse), 74),
            245,
            16,
            COL_GOLD,
            3,
        )
        self._draw_text_shadow(
            surface,
            "INICIAR PARTIDA  [ENTER]",
            self.font_lg,
            COL_WHITE,
            start_btn.center,
            center=True,
        )

        mute_btn = pygame.Rect(1028, 632, 208, 44)
        self.hitboxes["toggle_mute"] = mute_btn
        _draw_rounded_rect_alpha(surface, mute_btn, COL_PANEL_BG, 225, 12, COL_PANEL_BORDER, 2)
        self._draw_text_shadow(
            surface,
            f"[M] Som: {'MUDO' if muted else 'LIGADO'}",
            self.font_sm,
            COL_GOLD if muted else COL_WHITE,
            mute_btn.center,
            center=True,
        )

    def draw_calibration_modal(
        self,
        surface: pygame.Surface,
        cam_state: CameraState,
    ) -> None:
        self.hitboxes.clear()
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((10, 14, 28, 195))
        surface.blit(overlay, (0, 0))

        modal = pygame.Rect(120, 56, 1040, 608)
        _draw_rounded_rect_alpha(surface, modal, COL_PANEL_BG, 245, 18, COL_CYAN, 3)
        self._draw_text_shadow(
            surface,
            "CALIBRAÇÃO E CONTROLE POR CÂMERA",
            self.font_lg,
            COL_GOLD,
            (modal.centerx, modal.y + 34),
            center=True,
        )

        # Left live webcam feed
        vid_rect = pygame.Rect(160, 124, 448, 336)
        self.calib_video_rect = vid_rect
        pygame.draw.rect(surface, (16, 20, 34), vid_rect, border_radius=12)
        if cam_state.preview_rgb is not None:
            self._blit_preview_rgb(surface, cam_state.preview_rgb, vid_rect)
            pygame.draw.rect(surface, COL_GREEN if cam_state.tracking else COL_GOLD, vid_rect, 3, border_radius=12)
        else:
            pygame.draw.rect(surface, COL_PANEL_BORDER, vid_rect, 2, border_radius=12)
            self._draw_text_shadow(
                surface,
                "Nenhuma webcam ativa no momento",
                self.font_md,
                COL_GOLD,
                (vid_rect.centerx, vid_rect.centery - 18),
                center=True,
            )
            self._draw_text_shadow(
                surface,
                "Conecte uma webcam e aperte [F2] para testar ou jogue no Teclado!",
                self.font_xs,
                COL_TEXT_MUTED,
                (vid_rect.centerx, vid_rect.centery + 18),
                center=True,
            )

        self._draw_text_shadow(
            surface,
            "Dica: Clique direto no objeto na imagem para calibrar a cor!",
            self.font_xs,
            COL_CYAN,
            (vid_rect.centerx, 480),
            center=True,
        )

        # Live paddle bar test
        bar_bg = pygame.Rect(160, 508, 448, 28)
        pygame.draw.rect(surface, (18, 24, 42), bar_bg, border_radius=10)
        pygame.draw.rect(surface, COL_PANEL_BORDER, bar_bg, 2, border_radius=10)
        norm = max(-1.0, min(1.0, cam_state.target_x / 1.25))
        px = int(bar_bg.centerx + norm * (bar_bg.width * 0.42))
        pygame.draw.rect(
            surface,
            COL_GREEN if cam_state.tracking else COL_GOLD,
            pygame.Rect(px - 36, bar_bg.y + 4, 72, 20),
            border_radius=8,
        )
        self._draw_text_shadow(
            surface,
            f"Posição: X={cam_state.target_x:+.2f}  Velocidade={cam_state.swing_speed:.2f}",
            self.font_xs,
            COL_TEXT_MUTED,
            (bar_bg.centerx, 554),
            center=True,
        )

        # Right controls
        rx = 648
        self._draw_text_shadow(surface, "Modo de Rastreamento [M]:", self.font_sm, COL_WHITE, (rx, 124))
        for idx, (mid, mlabel) in enumerate(CAMERA_MODES):
            btn = pygame.Rect(rx, 154 + idx * 48, 470, 40)
            self.hitboxes[f"cal_mode_{mid}"] = btn
            sel = cam_state.mode == mid
            _draw_rounded_rect_alpha(
                surface,
                btn,
                (44, 108, 152) if sel else (24, 34, 58),
                235,
                10,
                COL_GREEN if sel else COL_PANEL_BORDER,
                2,
            )
            self._draw_text_shadow(surface, mlabel, self.font_sm, COL_WHITE, btn.center, center=True)

        # Color preset & camera switcher
        col_btn = pygame.Rect(rx, 310, 228, 44)
        self.hitboxes["cal_color"] = col_btn
        _draw_rounded_rect_alpha(surface, col_btn, (36, 62, 108), 235, 10, COL_GOLD, 2)
        self._draw_text_shadow(
            surface,
            f"Cor [N]: {cam_state.color_preset_name}",
            self.font_xs,
            COL_WHITE,
            col_btn.center,
            center=True,
        )

        cam_btn = pygame.Rect(rx + 242, 310, 228, 44)
        self.hitboxes["cal_cam"] = cam_btn
        _draw_rounded_rect_alpha(surface, cam_btn, (36, 62, 108), 235, 10, COL_CYAN, 2)
        self._draw_text_shadow(
            surface,
            f"Trocar Câmera [F2]: #{cam_state.camera_index}",
            self.font_xs,
            COL_WHITE,
            cam_btn.center,
            center=True,
        )

        # Sensitivity & 2D depth
        sens_minus = pygame.Rect(rx, 370, 110, 42)
        sens_plus = pygame.Rect(rx + 360, 370, 110, 42)
        self.hitboxes["cal_sens_down"] = sens_minus
        self.hitboxes["cal_sens_up"] = sens_plus
        _draw_rounded_rect_alpha(surface, sens_minus, (44, 58, 92), 235, 10, COL_PANEL_BORDER, 2)
        _draw_rounded_rect_alpha(surface, sens_plus, (44, 58, 92), 235, 10, COL_PANEL_BORDER, 2)
        self._draw_text_shadow(surface, "[-] Menor", self.font_xs, COL_WHITE, sens_minus.center, center=True)
        self._draw_text_shadow(surface, "[+] Maior", self.font_xs, COL_WHITE, sens_plus.center, center=True)
        self._draw_text_shadow(
            surface,
            f"Sensibilidade: {cam_state.sensitivity:.2f}x",
            self.font_sm,
            COL_GOLD,
            (rx + 235, 391),
            center=True,
        )

        depth_btn = pygame.Rect(rx, 428, 470, 42)
        self.hitboxes["cal_depth"] = depth_btn
        _draw_rounded_rect_alpha(surface, depth_btn, (36, 62, 108), 235, 10, COL_PANEL_BORDER, 2)
        self._draw_text_shadow(
            surface,
            f"Profundidade 2D [G]: {'LIGADA (Avanço/Recuo)' if cam_state.depth_2d_enabled else 'DESLIGADA (Mais Confortável)'}",
            self.font_xs,
            COL_WHITE,
            depth_btn.center,
            center=True,
        )

        self._draw_text_shadow(
            surface,
            f"Status: {cam_state.status_text}",
            self.font_sm,
            COL_GREEN if cam_state.tracking else COL_TEXT_MUTED,
            (rx, 488),
        )

        back_btn = pygame.Rect(rx, 578, 470, 52)
        self.hitboxes["cal_close"] = back_btn
        _draw_rounded_rect_alpha(surface, back_btn, (46, 164, 78), 245, 12, COL_GOLD, 2)
        self._draw_text_shadow(surface, "CONCLUIR E VOLTAR [ESC / ENTER]", self.font_md, COL_WHITE, back_btn.center, center=True)

    def draw_pause_overlay(self, surface: pygame.Surface) -> None:
        self.hitboxes.clear()
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((12, 16, 30, 175))
        surface.blit(overlay, (0, 0))

        box = pygame.Rect(SCREEN_WIDTH // 2 - 220, 180, 440, 350)
        _draw_rounded_rect_alpha(surface, box, COL_PANEL_BG, 245, 18, COL_GOLD, 3)
        self._draw_text_shadow(surface, "JOGO PAUSADO", self.font_lg, COL_GOLD, (box.centerx, box.y + 48), center=True)

        items = [
            ("pause_resume", "Continuar  [ESC / P]", (46, 164, 78)),
            ("pause_calib", "Calibrar Câmera  [C]", (42, 114, 172)),
            ("pause_restart", "Reiniciar Partida  [R]", (176, 120, 38)),
            ("pause_menu", "Voltar ao Menu  [M]", (168, 56, 56)),
        ]
        for idx, (key, label, col) in enumerate(items):
            btn = pygame.Rect(box.x + 48, box.y + 98 + idx * 58, 344, 46)
            self.hitboxes[key] = btn
            _draw_rounded_rect_alpha(surface, btn, col, 235, 12, COL_WHITE, 2)
            self._draw_text_shadow(surface, label, self.font_sm, COL_WHITE, btn.center, center=True)

    def draw_victory_overlay(
        self,
        surface: pygame.Surface,
        effects: EffectsManager,
        player_won: bool,
        player_name: str,
        ai_name: str,
        score_player: int,
        score_ai: int,
        stats: Dict[str, int],
    ) -> None:
        self.hitboxes.clear()
        overlay = pygame.Surface((SCREEN_WIDTH, SCREEN_HEIGHT), pygame.SRCALPHA)
        overlay.fill((12, 16, 32, 185))
        surface.blit(overlay, (0, 0))
        effects.draw_confetti(surface)

        box = pygame.Rect(SCREEN_WIDTH // 2 - 290, 120, 580, 480)
        _draw_rounded_rect_alpha(
            surface,
            box,
            COL_PANEL_BG,
            245,
            20,
            COL_GOLD if player_won else COL_RED,
            3,
        )

        headline = f"VITÓRIA DE {player_name.upper()}!" if player_won else f"{ai_name.upper()} VENCEU!"
        if player_won:
            _draw_star_poly(surface, box.x + 76, box.y + 52, 16, 8, COL_GOLD, (185, 118, 12))
            _draw_star_poly(surface, box.right - 76, box.y + 52, 16, 8, COL_GOLD, (185, 118, 12))
        self._draw_text_shadow(
            surface,
            headline,
            self.font_lg,
            COL_GOLD if player_won else COL_RED,
            (box.centerx, box.y + 52),
            center=True,
        )
        self._draw_text_shadow(
            surface,
            f"Placar Final:  {score_player}  x  {score_ai}",
            self.font_xl,
            COL_WHITE,
            (box.centerx, box.y + 116),
            center=True,
        )

        # Stats box
        st_box = pygame.Rect(box.x + 56, box.y + 166, 468, 170)
        _draw_rounded_rect_alpha(surface, st_box, (20, 28, 50), 220, 12, COL_PANEL_BORDER, 2)
        stat_lines = [
            ("Maior Rally:", f"{stats.get('max_rally', 0)} rebatidas"),
            ("Aces / Pontos Diretos:", str(stats.get("aces", 0))),
            ("Smashes Estrela:", str(stats.get("star_smashes", 0))),
            ("Super Tacadas Especiais:", str(stats.get("specials", 0))),
        ]
        for i, (k, v) in enumerate(stat_lines):
            self._draw_text_shadow(surface, k, self.font_sm, COL_TEXT_MUTED, (st_box.x + 24, st_box.y + 20 + i * 36))
            self._draw_text_shadow(surface, v, self.font_sm, COL_GOLD, (st_box.right - 24 - self.font_sm.size(v)[0], st_box.y + 20 + i * 36))

        replay_btn = pygame.Rect(box.x + 60, box.y + 372, 220, 56)
        menu_btn = pygame.Rect(box.x + 300, box.y + 372, 220, 56)
        self.hitboxes["win_replay"] = replay_btn
        self.hitboxes["win_menu"] = menu_btn
        _draw_rounded_rect_alpha(surface, replay_btn, (46, 168, 78), 240, 14, COL_GOLD, 2)
        _draw_rounded_rect_alpha(surface, menu_btn, (54, 92, 162), 240, 14, COL_WHITE, 2)
        self._draw_text_shadow(surface, "Jogar de Novo [ENTER]", self.font_sm, COL_WHITE, replay_btn.center, center=True)
        self._draw_text_shadow(surface, "Menu [M]", self.font_sm, COL_WHITE, menu_btn.center, center=True)
