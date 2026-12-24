"""Central configuration, palette, character archetypes, and 2.5D projection."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple


def get_base_dir() -> Path:
    """Resolve base project directory in source mode or PyInstaller frozen bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


# Paths
BASE_DIR = get_base_dir()
ASSETS_DIR = BASE_DIR / "assets"
HAND_LANDMARKER_MODEL_PATH = ASSETS_DIR / "hand_landmarker.task"
ICON_ICO_PATH = ASSETS_DIR / "icon.ico"
ICON_PNG_PATH = ASSETS_DIR / "icon.png"
HAND_LANDMARKER_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"
)

# Display
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 720
FPS = 60
TITLE = "Super Ping-Pong Tennis - Edição Reino Cogumelo"

# Court & Table logical dimensions
# x in [-1.0, +1.0] is the table width; playable floor extends to [-1.40, +1.40]
# y in [-1.0, +1.0] is table length: -1.0 AI baseline, 0.0 net, +1.0 Player baseline
TABLE_HALF_WIDTH = 1.0
TABLE_HALF_LENGTH = 1.0
COURT_MAX_X = 1.36
PLAYER_MIN_Y = 0.34
PLAYER_MAX_Y = 1.18
AI_MIN_Y = -1.18
AI_MAX_Y = -0.34
NET_HEIGHT = 0.155
FLOOR_Z = -0.18

# Shot Types
SHOT_TOPSPIN = "topspin"
SHOT_SLICE = "slice"
SHOT_FLAT = "flat"
SHOT_LOB = "lob"
SHOT_SPECIAL = "special"

SHOT_COLORS: Dict[str, Tuple[int, int, int]] = {
    SHOT_TOPSPIN: (255, 84, 54),     # Red-Orange
    SHOT_SLICE: (56, 174, 255),      # Electric Blue
    SHOT_FLAT: (192, 82, 255),       # Royal Purple
    SHOT_LOB: (68, 224, 114),        # Emerald Green
    SHOT_SPECIAL: (255, 220, 48),    # Star Gold
}

SHOT_LABELS_PT: Dict[str, str] = {
    SHOT_TOPSPIN: "TOPSPIN!",
    SHOT_SLICE: "CURVA!",
    SHOT_FLAT: "SMASH!",
    SHOT_LOB: "LOB!",
    SHOT_SPECIAL: "SUPER TACADA!",
}

# Control Modes
CONTROL_KEYBOARD = "keyboard"
CONTROL_CAMERA = "camera"
CONTROL_HYBRID = "hybrid"

CONTROL_MODES = [
    (CONTROL_KEYBOARD, "Teclado"),
    (CONTROL_CAMERA, "Câmera + Assistência"),
    (CONTROL_HYBRID, "Híbrido (Câmera + Teclado)"),
]

# Camera Tracking Modes
CAM_MODE_HAND = "hand"
CAM_MODE_COLOR = "color"
CAM_MODE_MOTION = "motion"

CAMERA_MODES = [
    (CAM_MODE_HAND, "Mão (IA Leve)"),
    (CAM_MODE_COLOR, "Raquete / Cor"),
    (CAM_MODE_MOTION, "Movimento"),
]

# Match point options
POINT_OPTIONS = [7, 11, 15]
DEFAULT_POINTS_TO_WIN = 11

# Colors (Mario-inspired cheerful palette)
COL_SKY_TOP = (58, 152, 245)
COL_SKY_BOT = (158, 218, 255)
COL_HILL_FAR = (74, 184, 96)
COL_HILL_NEAR = (52, 156, 72)
COL_STADIUM_WALL = (212, 84, 62)
COL_STADIUM_TRIM = (248, 212, 74)
COL_FLOOR_OUTER = (52, 134, 82)
COL_FLOOR_INNER = (204, 108, 72)
COL_TABLE_TOP = (30, 106, 208)
COL_TABLE_TOP_LIGHT = (46, 128, 232)
COL_TABLE_SIDE = (18, 64, 138)
COL_TABLE_EDGE = (248, 252, 255)
COL_TABLE_LEG = (38, 46, 62)
COL_NET_MESH = (232, 240, 252)
COL_NET_TOP = (255, 255, 255)
COL_WHITE = (255, 255, 255)
COL_BLACK = (20, 24, 34)
COL_DARK_UI = (22, 30, 52)
COL_PANEL_BG = (28, 38, 68)
COL_PANEL_BORDER = (86, 124, 198)
COL_GOLD = (255, 214, 52)
COL_RED = (238, 66, 56)
COL_GREEN = (58, 210, 104)
COL_CYAN = (64, 214, 248)
COL_TEXT_MUTED = (188, 202, 228)

# Energy / Special settings
MAX_ENERGY = 100.0
ENERGY_PER_HIT = 14.0
ENERGY_CHARGED_BONUS = 10.0
ENERGY_STAR_BONUS = 10.0

# Power-up item types
ITEM_MUSHROOM = "mushroom"
ITEM_LIGHTNING = "lightning"
ITEM_FIRE = "fire"
ITEM_STAR = "star"

ITEM_INFO: Dict[str, Tuple[str, Tuple[int, int, int]]] = {
    ITEM_MUSHROOM: ("COGUMELO GIGANTE!", (242, 68, 68)),
    ITEM_LIGHTNING: ("RAIO NO RIVAL!", (255, 224, 48)),
    ITEM_FIRE: ("FLOR DE FOGO!", (255, 118, 36)),
    ITEM_STAR: ("SUPER ESTRELA!", (255, 236, 94)),
}


@dataclass(frozen=True)
class CharacterSpec:
    id: str
    name: str
    archetype: str
    primary_color: Tuple[int, int, int]
    secondary_color: Tuple[int, int, int]
    accent_color: Tuple[int, int, int]
    skin_color: Tuple[int, int, int]
    hat_style: str  # "cap", "crown", "horns", "crest"
    speed: float
    power: float
    spin: float
    reach: float
    special_name: str


CHARACTERS: List[CharacterSpec] = [
    CharacterSpec(
        id="marco",
        name="Marco",
        archetype="Equilibrado",
        primary_color=(232, 48, 48),
        secondary_color=(42, 92, 206),
        accent_color=(255, 214, 48),
        skin_color=(255, 214, 178),
        hat_style="cap",
        speed=1.00,
        power=1.00,
        spin=1.00,
        reach=1.00,
        special_name="Bola de Fogo",
    ),
    CharacterSpec(
        id="leo",
        name="Léo",
        archetype="Alcance & Controle",
        primary_color=(42, 184, 72),
        secondary_color=(36, 78, 172),
        accent_color=(255, 255, 255),
        skin_color=(255, 218, 184),
        hat_style="cap",
        speed=1.02,
        power=0.96,
        spin=1.06,
        reach=1.16,
        special_name="Tornado Esmeralda",
    ),
    CharacterSpec(
        id="princesa",
        name="Princesa",
        archetype="Curva & Técnica",
        primary_color=(244, 116, 184),
        secondary_color=(255, 198, 226),
        accent_color=(255, 216, 62),
        skin_color=(255, 222, 196),
        hat_style="crown",
        speed=0.99,
        power=0.93,
        spin=1.34,
        reach=1.04,
        special_name="Estrela Real",
    ),
    CharacterSpec(
        id="koopa",
        name="Rei Koopa",
        archetype="Potência Máxima",
        primary_color=(236, 116, 32),
        secondary_color=(44, 146, 64),
        accent_color=(255, 212, 62),
        skin_color=(246, 198, 92),
        hat_style="horns",
        speed=0.87,
        power=1.25,
        spin=0.96,
        reach=1.08,
        special_name="Meteoro Vulcânico",
    ),
    CharacterSpec(
        id="dino",
        name="Dino",
        archetype="Super Velocidade",
        primary_color=(64, 214, 88),
        secondary_color=(245, 248, 252),
        accent_color=(56, 192, 255),
        skin_color=(104, 232, 122),
        hat_style="crest",
        speed=1.24,
        power=0.94,
        spin=1.05,
        reach=1.02,
        special_name="Cometa Turbo",
    ),
]


@dataclass(frozen=True)
class DifficultySpec:
    id: str
    name: str
    short_name: str
    ai_speed: float
    reaction_delay: float
    charge_chance: float
    aim_spread: float
    special_use: bool
    badge_color: Tuple[int, int, int]


DIFFICULTIES: List[DifficultySpec] = [
    DifficultySpec(
        id="easy",
        name="Copa Cogumelo (Fácil)",
        short_name="Fácil",
        ai_speed=0.72,
        reaction_delay=0.20,
        charge_chance=0.20,
        aim_spread=0.45,
        special_use=False,
        badge_color=(72, 204, 96),
    ),
    DifficultySpec(
        id="normal",
        name="Copa Flor (Normal)",
        short_name="Normal",
        ai_speed=0.95,
        reaction_delay=0.10,
        charge_chance=0.55,
        aim_spread=0.72,
        special_use=True,
        badge_color=(255, 148, 48),
    ),
    DifficultySpec(
        id="hard",
        name="Copa Estrela (Difícil)",
        short_name="Difícil",
        ai_speed=1.16,
        reaction_delay=0.04,
        charge_chance=0.82,
        aim_spread=0.86,
        special_use=True,
        badge_color=(255, 206, 42),
    ),
]


def project_3d(x: float, y: float, z: float = 0.0) -> Tuple[int, int, float]:
    """Project logical 2.5D coordinates (x, y, z) to (screen_x, screen_y, scale).

    Logical table spans x in [-1, 1], y in [-1 (AI), +1 (Player)], z >= 0.
    Smooth C1-continuous foreshortening handles positions behind baselines too.
    """
    t = (y + 1.0) * 0.5
    t_curve = 0.90 * t + 0.10 * t * abs(t)
    table_y = 195.0 + 365.0 * t_curve
    half_w = max(80.0, 225.0 + 150.0 * t)
    perspective = max(0.35, 0.62 + 0.38 * t)
    screen_x = int(round(SCREEN_WIDTH * 0.5 + x * half_w))
    z_px = z * max(110.0, 260.0 + 130.0 * t)
    screen_y = int(round(table_y - z_px))
    return screen_x, screen_y, perspective


def unproject_table_x(screen_x: int, y: float) -> float:
    """Convert screen X at a given table depth y back to logical X."""
    t = (y + 1.0) * 0.5
    half_w = max(80.0, 225.0 + 150.0 * t)
    return (screen_x - SCREEN_WIDTH * 0.5) / half_w
