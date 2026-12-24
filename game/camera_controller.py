"""Threaded, zero-lag webcam motion controller (MediaPipe Hand AI, HSV Color, Motion)."""

from __future__ import annotations

import platform
import threading
import time
import urllib.request
from collections import deque
from dataclasses import dataclass
from typing import Any, Deque, List, Optional, Tuple

try:
    import numpy as np

    HAS_NUMPY = True
except Exception:
    np = None  # type: ignore[assignment]
    HAS_NUMPY = False

try:
    import cv2

    try:
        cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
    except Exception:
        pass
    HAS_CV2 = True
except Exception:
    cv2 = None  # type: ignore[assignment]
    HAS_CV2 = False

from game.config import (
    CAM_MODE_COLOR,
    CAM_MODE_HAND,
    CAM_MODE_MOTION,
    HAND_LANDMARKER_MODEL_PATH,
    HAND_LANDMARKER_URL,
    SHOT_FLAT,
    SHOT_SLICE,
    SHOT_SPECIAL,
    SHOT_TOPSPIN,
)

# MediaPipe is imported lazily inside _init_mediapipe() so startup is instant
mp = None
mp_python = None
mp_vision = None
HAS_MEDIAPIPE = False


@dataclass
class ColorPreset:
    name: str
    # List of (lower_hsv, upper_hsv) tuples to support red wrap-around cleanly
    ranges: List[Tuple[Tuple[int, int, int], Tuple[int, int, int]]]
    bgr_badge: Tuple[int, int, int]


COLOR_PRESETS: List[ColorPreset] = [
    ColorPreset(
        name="Verde",
        ranges=[((36, 70, 55), (88, 255, 255))],
        bgr_badge=(70, 220, 80),
    ),
    ColorPreset(
        name="Azul",
        ranges=[((94, 80, 55), (132, 255, 255))],
        bgr_badge=(240, 140, 50),
    ),
    ColorPreset(
        name="Vermelho/Laranja",
        ranges=[((0, 95, 65), (16, 255, 255)), ((166, 95, 65), (179, 255, 255))],
        bgr_badge=(50, 70, 245),
    ),
    ColorPreset(
        name="Amarelo",
        ranges=[((18, 90, 75), (35, 255, 255))],
        bgr_badge=(45, 220, 245),
    ),
]


@dataclass
class CameraState:
    connected: bool = False
    tracking: bool = False
    mode: str = CAM_MODE_HAND
    mode_label: str = "Mão (IA Leve)"
    raw_x: float = 0.5
    raw_y: float = 0.5
    target_x: float = 0.0
    target_y: float = 1.02
    vx: float = 0.0
    vy: float = 0.0
    swing_speed: float = 0.0
    suggested_shot: str = SHOT_TOPSPIN
    swing_triggered: bool = False
    special_gesture: bool = False
    color_preset_name: str = "Verde"
    camera_index: int = 0
    sensitivity: float = 1.0
    depth_2d_enabled: bool = False
    status_text: str = "Câmera desligada"
    preview_rgb: Optional[Any] = None  # (135, 180, 3) uint8 ndarray


class CameraController:
    """Runs webcam capture & computer vision tracking on a background daemon thread."""

    CAPTURE_W = 320
    CAPTURE_H = 240
    PREVIEW_W = 180
    PREVIEW_H = 135
    SWING_THRESHOLD = 1.45

    def __init__(
        self,
        initial_mode: str = CAM_MODE_HAND,
        camera_index: int = 0,
        start_thread: bool = False,
    ) -> None:
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._running = False

        self.mode: str = initial_mode
        self.camera_index: int = max(0, camera_index)
        self.sensitivity: float = 1.0
        self.depth_2d_enabled: bool = False

        # MediaPipe HandLandmarker state (lazy-initialized)
        self._landmarker = None
        self._mediapipe_ready: bool = False
        self._mediapipe_attempted: bool = False
        self._mediapipe_error: str = ""
        self._last_ts_ms: int = 0

        # Color tracker state
        self._color_idx: int = 0
        self._custom_color: Optional[ColorPreset] = None

        # Motion tracker state
        self._bg_acc: Optional[Any] = None

        # Filtering & velocity history
        self._smooth_x: float = 0.5
        self._smooth_y: float = 0.5
        self._has_fix: bool = False
        self._last_seen_time: float = 0.0
        self._history: Deque[Tuple[float, float, float]] = deque(maxlen=10)
        self._last_swing_time: float = 0.0

        # Latest raw mirrored BGR frame for click-to-calibrate
        self._latest_bgr: Optional[Any] = None
        self._state = CameraState(
            mode=self.mode,
            mode_label=self._mode_label(self.mode),
            camera_index=self.camera_index,
            color_preset_name=self.get_active_color_name(),
            status_text=(
                "OpenCV não instalado (use Teclado ou a versão Web .html)"
                if (not HAS_CV2 or not HAS_NUMPY)
                else "Câmera em espera"
            ),
        )

        if start_thread:
            self.start()

    @staticmethod
    def _mode_label(mode: str) -> str:
        return {
            CAM_MODE_HAND: "Mão (IA Leve)",
            CAM_MODE_COLOR: "Raquete / Cor",
            CAM_MODE_MOTION: "Movimento",
        }.get(mode, mode)

    def _ensure_model_file(self) -> bool:
        if HAND_LANDMARKER_MODEL_PATH.exists() and HAND_LANDMARKER_MODEL_PATH.stat().st_size > 1_000_000:
            return True
        try:
            HAND_LANDMARKER_MODEL_PATH.parent.mkdir(parents=True, exist_ok=True)
            urllib.request.urlretrieve(HAND_LANDMARKER_URL, str(HAND_LANDMARKER_MODEL_PATH))
            return HAND_LANDMARKER_MODEL_PATH.exists() and HAND_LANDMARKER_MODEL_PATH.stat().st_size > 1_000_000
        except Exception as exc:
            self._mediapipe_error = f"Download modelo falhou: {exc}"
            return False

    def _init_mediapipe(self) -> None:
        global mp, mp_python, mp_vision, HAS_MEDIAPIPE
        self._mediapipe_attempted = True
        if not HAS_CV2 or not HAS_NUMPY:
            self._mediapipe_ready = False
            self._mediapipe_error = "OpenCV/NumPy indisponível"
            return
        if not HAS_MEDIAPIPE:
            try:
                import mediapipe as _mp
                from mediapipe.tasks import python as _mp_python
                from mediapipe.tasks.python import vision as _mp_vision

                mp = _mp
                mp_python = _mp_python
                mp_vision = _mp_vision
                HAS_MEDIAPIPE = True
            except Exception as exc:
                self._mediapipe_ready = False
                self._mediapipe_error = f"MediaPipe indisponível: {exc}"
                return
        if not self._ensure_model_file():
            self._mediapipe_ready = False
            return
        try:
            opts = mp_vision.HandLandmarkerOptions(
                base_options=mp_python.BaseOptions(
                    model_asset_path=str(HAND_LANDMARKER_MODEL_PATH)
                ),
                running_mode=mp_vision.RunningMode.VIDEO,
                num_hands=1,
                min_hand_detection_confidence=0.45,
                min_tracking_confidence=0.45,
            )
            self._landmarker = mp_vision.HandLandmarker.create_from_options(opts)
            self._mediapipe_ready = True
            self._mediapipe_error = ""
        except Exception as exc:
            self._mediapipe_ready = False
            self._mediapipe_error = str(exc)

    def _ensure_hand_ready_or_fallback(self) -> None:
        if self.mode != CAM_MODE_HAND:
            return
        if not self._mediapipe_ready and not self._mediapipe_attempted:
            self._init_mediapipe()
        if not self._mediapipe_ready:
            self.mode = CAM_MODE_COLOR
            self._state.mode = self.mode
            self._state.mode_label = self._mode_label(self.mode)

    def start(self) -> None:
        if not HAS_CV2 or not HAS_NUMPY:
            with self._lock:
                self._state.connected = False
                self._state.tracking = False
                self._state.status_text = (
                    "OpenCV não instalado (use Teclado ou a versão Web .html)"
                )
            return
        if self._running:
            return
        with self._lock:
            self._ensure_hand_ready_or_fallback()
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(
            target=self._capture_loop,
            name="CameraControllerThread",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._stop_event.set()
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        if self._landmarker is not None:
            try:
                self._landmarker.close()
            except Exception:
                pass
            self._landmarker = None

    def retry_connect(self) -> None:
        """Restart camera loop or re-probe camera device."""
        was_running = self._running
        if was_running:
            self._stop_event.set()
            if self._thread is not None and self._thread.is_alive():
                self._thread.join(timeout=1.0)
            self._running = False
        self.start()

    def set_mode(self, mode: str) -> str:
        with self._lock:
            if mode == CAM_MODE_HAND and not self._mediapipe_ready:
                self._init_mediapipe()
                if not self._mediapipe_ready:
                    mode = CAM_MODE_COLOR
            self.mode = mode
            self._bg_acc = None
            self._history.clear()
            self._state.mode = mode
            self._state.mode_label = self._mode_label(mode)
        return self.mode

    def cycle_mode(self) -> str:
        order = [CAM_MODE_HAND, CAM_MODE_COLOR, CAM_MODE_MOTION]
        idx = order.index(self.mode) if self.mode in order else 0
        nxt = order[(idx + 1) % len(order)]
        if nxt == CAM_MODE_HAND and not self._mediapipe_ready:
            self._init_mediapipe()
            if not self._mediapipe_ready:
                nxt = CAM_MODE_COLOR
        return self.set_mode(nxt)

    def cycle_camera(self) -> int:
        self.camera_index = (self.camera_index + 1) % 4
        with self._lock:
            self._state.camera_index = self.camera_index
        if self._running:
            self.retry_connect()
        return self.camera_index

    def cycle_color_preset(self) -> str:
        with self._lock:
            self._custom_color = None
            self._color_idx = (self._color_idx + 1) % len(COLOR_PRESETS)
            name = COLOR_PRESETS[self._color_idx].name
            self._state.color_preset_name = name
        return name

    def get_active_color_name(self) -> str:
        if self._custom_color is not None:
            return self._custom_color.name
        return COLOR_PRESETS[self._color_idx].name

    def adjust_sensitivity(self, delta: float) -> float:
        with self._lock:
            self.sensitivity = float(max(0.55, min(1.85, self.sensitivity + delta)))
            self._state.sensitivity = self.sensitivity
        return self.sensitivity

    def toggle_depth_2d(self) -> bool:
        with self._lock:
            self.depth_2d_enabled = not self.depth_2d_enabled
            self._state.depth_2d_enabled = self.depth_2d_enabled
        return self.depth_2d_enabled

    def sample_color_at(self, u: float, v: float, bgr_frame: Optional[Any] = None) -> bool:
        """Calibrate custom HSV tracking range from normalized (u, v) in [0, 1]."""
        if not HAS_CV2 or not HAS_NUMPY:
            return False
        with self._lock:
            frame = bgr_frame if bgr_frame is not None else self._latest_bgr
            if frame is None:
                return False
            h_img, w_img = frame.shape[:2]
            cx = int(np.clip(u, 0.02, 0.98) * w_img)
            cy = int(np.clip(v, 0.02, 0.98) * h_img)
            x0, x1 = max(0, cx - 6), min(w_img, cx + 7)
            y0, y1 = max(0, cy - 6), min(h_img, cy + 7)
            patch = frame[y0:y1, x0:x1]
            if patch.size == 0:
                return False
            hsv_patch = cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)
            med_h = int(np.median(hsv_patch[:, :, 0]))
            med_s = int(np.median(hsv_patch[:, :, 1]))
            med_v = int(np.median(hsv_patch[:, :, 2]))
            med_bgr = tuple(int(c) for c in np.median(patch.reshape(-1, 3), axis=0))

            s_min = max(40, med_s - 65)
            v_min = max(40, med_v - 75)
            h_tol = 16
            ranges = []
            lo_h = med_h - h_tol
            hi_h = med_h + h_tol
            if lo_h < 0:
                ranges.append(((0, s_min, v_min), (hi_h, 255, 255)))
                ranges.append(((180 + lo_h, s_min, v_min), (179, 255, 255)))
            elif hi_h > 179:
                ranges.append(((lo_h, s_min, v_min), (179, 255, 255)))
                ranges.append(((0, s_min, v_min), (hi_h - 180, 255, 255)))
            else:
                ranges.append(((lo_h, s_min, v_min), (hi_h, 255, 255)))

            self._custom_color = ColorPreset(
                name="Cor Personalizada",
                ranges=ranges,
                bgr_badge=med_bgr,
            )
            self.mode = CAM_MODE_COLOR
            self._state.mode = CAM_MODE_COLOR
            self._state.mode_label = self._mode_label(CAM_MODE_COLOR)
            self._state.color_preset_name = "Cor Personalizada"
            return True

    def _open_capture(self) -> Optional[Any]:
        if not HAS_CV2:
            return None
        is_win = platform.system().lower().startswith("win")
        backends = [cv2.CAP_DSHOW, cv2.CAP_ANY] if is_win else [cv2.CAP_ANY]
        for backend in backends:
            try:
                cap = cv2.VideoCapture(self.camera_index, backend)
                if cap is not None and cap.isOpened():
                    cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.CAPTURE_W)
                    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.CAPTURE_H)
                    cap.set(cv2.CAP_PROP_FPS, 30)
                    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                    return cap
                if cap is not None:
                    cap.release()
            except Exception:
                pass
        return None

    def _capture_loop(self) -> None:
        cap = self._open_capture()
        if cap is None:
            with self._lock:
                self._state.connected = False
                self._state.tracking = False
                self._state.status_text = (
                    f"Webcam #{self.camera_index} não encontrada (Use Teclado ou F2)"
                )
            self._running = False
            return

        with self._lock:
            self._state.connected = True
            self._state.status_text = "Webcam conectada"

        try:
            while not self._stop_event.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    with self._lock:
                        self._state.connected = False
                        self._state.tracking = False
                        self._state.status_text = "Sinal da webcam perdido"
                    break
                self.process_frame(frame, already_mirrored=False)
                time.sleep(0.002)
        finally:
            try:
                cap.release()
            except Exception:
                pass
            self._running = False

    def _detect_hand(
        self,
        bgr_frame: Any,
        timestamp_ms: int,
    ) -> Tuple[Optional[Tuple[float, float]], bool, Optional[List[Tuple[int, int]]]]:
        if not self._mediapipe_ready or self._landmarker is None:
            return None, False, None
        rgb = np.ascontiguousarray(cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2RGB))
        mp_img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        res = self._landmarker.detect_for_video(mp_img, timestamp_ms)
        if not res.hand_landmarks:
            return None, False, None

        lm = res.hand_landmarks[0]
        palm_ids = (0, 5, 9, 17)
        px = sum(lm[i].x for i in palm_ids) / 4.0
        py = sum(lm[i].y for i in palm_ids) / 4.0

        # Fist / Pinch gesture detection for Super Special!
        palm_scale = max(
            0.04,
            ((lm[0].x - lm[9].x) ** 2 + (lm[0].y - lm[9].y) ** 2) ** 0.5,
        )
        tip_dists = [
            ((lm[idx].x - px) ** 2 + (lm[idx].y - py) ** 2) ** 0.5 / palm_scale
            for idx in (8, 12, 16)
        ]
        pinch_dist = ((lm[4].x - lm[8].x) ** 2 + (lm[4].y - lm[8].y) ** 2) ** 0.5 / palm_scale
        is_fist = sum(1 for d in tip_dists if d < 0.72) >= 3
        is_pinch = pinch_dist < 0.34
        h, w = bgr_frame.shape[:2]
        pts = [(int(p.x * w), int(p.y * h)) for p in lm]
        return (float(px), float(py)), bool(is_fist or is_pinch), pts

    def _detect_color(
        self, bgr_frame: Any
    ) -> Tuple[Optional[Tuple[float, float]], Optional[Tuple[int, int, int, int]]]:
        preset = self._custom_color if self._custom_color is not None else COLOR_PRESETS[self._color_idx]
        blurred = cv2.GaussianBlur(bgr_frame, (7, 7), 0)
        hsv = cv2.cvtColor(blurred, cv2.COLOR_BGR2HSV)

        mask = None
        for lo, hi in preset.ranges:
            part = cv2.inRange(hsv, np.array(lo, dtype=np.uint8), np.array(hi, dtype=np.uint8))
            mask = part if mask is None else cv2.bitwise_or(mask, part)

        kernel = np.ones((5, 5), np.uint8)
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)

        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None, None
        largest = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(largest)
        h, w = bgr_frame.shape[:2]
        min_area = max(90.0, (w * h) * 0.0022)
        if area < min_area:
            return None, None

        m = cv2.moments(largest)
        if m["m00"] <= 1e-5:
            return None, None
        cx = m["m10"] / m["m00"]
        cy = m["m01"] / m["m00"]
        x, y, bw, bh = cv2.boundingRect(largest)
        return (float(cx / w), float(cy / h)), (x, y, bw, bh)

    def _detect_motion(
        self, bgr_frame: Any
    ) -> Tuple[Optional[Tuple[float, float]], Optional[Tuple[int, int, int, int]]]:
        gray = cv2.cvtColor(bgr_frame, cv2.COLOR_BGR2GRAY)
        gray = cv2.GaussianBlur(gray, (11, 11), 0)
        if self._bg_acc is None or self._bg_acc.shape != gray.shape:
            self._bg_acc = gray.astype(np.float32)
            return None, None

        diff = cv2.absdiff(gray, cv2.convertScaleAbs(self._bg_acc))
        cv2.accumulateWeighted(gray, self._bg_acc, 0.14)

        _, thresh = cv2.threshold(diff, 22, 255, cv2.THRESH_BINARY)
        thresh = cv2.dilate(thresh, None, iterations=2)
        contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return None, None
        largest = max(contours, key=cv2.contourArea)
        h, w = bgr_frame.shape[:2]
        if cv2.contourArea(largest) < max(140.0, (w * h) * 0.004):
            return None, None
        m = cv2.moments(largest)
        if m["m00"] <= 1e-5:
            return None, None
        cx = m["m10"] / m["m00"]
        cy = m["m01"] / m["m00"]
        x, y, bw, bh = cv2.boundingRect(largest)
        return (float(cx / w), float(cy / h)), (x, y, bw, bh)

    def process_frame(
        self,
        bgr_frame: Any,
        already_mirrored: bool = False,
        timestamp_ms: Optional[int] = None,
    ) -> CameraState:
        """Process one BGR frame synchronously (also usable in unit tests)."""
        if not HAS_CV2 or not HAS_NUMPY:
            return self.get_state()
        if bgr_frame is None or bgr_frame.size == 0:
            return self.get_state()

        if bgr_frame.shape[1] != self.CAPTURE_W or bgr_frame.shape[0] != self.CAPTURE_H:
            frame = cv2.resize(bgr_frame, (self.CAPTURE_W, self.CAPTURE_H))
        else:
            frame = bgr_frame.copy()

        if not already_mirrored:
            frame = cv2.flip(frame, 1)

        now = time.monotonic()
        if timestamp_ms is None:
            ts_ms = max(self._last_ts_ms + 1, int(now * 1000))
        else:
            ts_ms = max(self._last_ts_ms + 1, int(timestamp_ms))
        self._last_ts_ms = ts_ms

        with self._lock:
            self._latest_bgr = frame.copy()
            if self.mode == CAM_MODE_HAND:
                self._ensure_hand_ready_or_fallback()
            active_mode = self.mode
            sens = self.sensitivity
            depth_2d = self.depth_2d_enabled

        detected_pos: Optional[Tuple[float, float]] = None
        special_gesture = False
        bbox: Optional[Tuple[int, int, int, int]] = None
        hand_pts: Optional[List[Tuple[int, int]]] = None

        if active_mode == CAM_MODE_HAND:
            detected_pos, special_gesture, hand_pts = self._detect_hand(frame, ts_ms)
        elif active_mode == CAM_MODE_COLOR:
            detected_pos, bbox = self._detect_color(frame)
        else:
            detected_pos, bbox = self._detect_motion(frame)

        tracking = detected_pos is not None
        if detected_pos is not None:
            rx, ry = detected_pos
            if not self._has_fix:
                self._smooth_x, self._smooth_y = rx, ry
                self._has_fix = True
            else:
                delta = ((rx - self._smooth_x) ** 2 + (ry - self._smooth_y) ** 2) ** 0.5
                alpha = min(0.72, 0.24 + delta * 2.4)
                self._smooth_x += alpha * (rx - self._smooth_x)
                self._smooth_y += alpha * (ry - self._smooth_y)
            self._last_seen_time = now
            self._history.append((now, self._smooth_x, self._smooth_y))
        else:
            # Keep last fix briefly before reporting lost tracking
            if now - self._last_seen_time > 0.35:
                self._history.clear()

        # Velocity computation over last ~120 ms
        vx, vy, speed = 0.0, 0.0, 0.0
        if len(self._history) >= 2:
            t0, x0, y0 = self._history[0]
            for item in reversed(self._history):
                if now - item[0] <= 0.14:
                    t0, x0, y0 = item
                else:
                    break
            dt_hist = max(0.016, now - t0)
            vx = (self._smooth_x - x0) / dt_hist
            vy = (self._smooth_y - y0) / dt_hist
            speed = (vx * vx + vy * vy) ** 0.5

        # Comfort-zone remapping to logical table coordinates
        norm_x = (self._smooth_x - 0.5) / 0.34
        target_x = float(np.clip(norm_x * 1.18 * sens, -1.30, 1.30))

        if depth_2d:
            norm_y = (self._smooth_y - 0.18) / 0.64
            target_y = float(np.clip(0.40 + norm_y * 0.76, 0.38, 1.16))
        else:
            target_y = 1.02

        suggested_shot = self._state.suggested_shot
        swing_triggered = False
        if tracking and speed > self.SWING_THRESHOLD:
            if special_gesture:
                suggested_shot = SHOT_SPECIAL
            elif vy < -1.10 and abs(vy) >= abs(vx) * 0.8:
                suggested_shot = SHOT_TOPSPIN
            elif vy > 1.10 and abs(vy) >= abs(vx) * 0.8:
                suggested_shot = SHOT_FLAT
            elif abs(vx) > 1.25:
                suggested_shot = SHOT_SLICE
            if now - self._last_swing_time > 0.18:
                swing_triggered = True
                self._last_swing_time = now
        elif special_gesture:
            suggested_shot = SHOT_SPECIAL

        # Annotate lightweight preview image (180x135 RGB)
        vis = cv2.resize(frame, (self.PREVIEW_W, self.PREVIEW_H))
        sx_scale = self.PREVIEW_W / float(self.CAPTURE_W)
        sy_scale = self.PREVIEW_H / float(self.CAPTURE_H)

        # Comfort zone box guide
        cz_x0 = int(0.16 * self.PREVIEW_W)
        cz_y0 = int(0.18 * self.PREVIEW_H)
        cz_x1 = int(0.84 * self.PREVIEW_W)
        cz_y1 = int(0.82 * self.PREVIEW_H)
        cv2.rectangle(vis, (cz_x0, cz_y0), (cz_x1, cz_y1), (110, 145, 190), 1)

        if bbox is not None:
            bx, by, bw, bh = bbox
            cv2.rectangle(
                vis,
                (int(bx * sx_scale), int(by * sy_scale)),
                (int((bx + bw) * sx_scale), int((by + bh) * sy_scale)),
                (70, 235, 120),
                2,
            )

        if hand_pts is not None:
            for hx, hy in hand_pts:
                cv2.circle(
                    vis,
                    (int(hx * sx_scale), int(hy * sy_scale)),
                    2,
                    (255, 220, 64),
                    -1,
                )

        if tracking:
            px_vis = int(self._smooth_x * self.PREVIEW_W)
            py_vis = int(self._smooth_y * self.PREVIEW_H)
            ring_col = (50, 225, 255) if special_gesture else (60, 240, 110)
            cv2.circle(vis, (px_vis, py_vis), 9, ring_col, 2)
            if speed > 0.35:
                ex = int(np.clip(px_vis + vx * 14, 4, self.PREVIEW_W - 4))
                ey = int(np.clip(py_vis + vy * 14, 4, self.PREVIEW_H - 4))
                cv2.line(vis, (px_vis, py_vis), (ex, ey), (0, 215, 255), 2)

        preview_rgb = cv2.cvtColor(vis, cv2.COLOR_BGR2RGB)

        with self._lock:
            self._state.tracking = tracking
            self._state.mode = active_mode
            self._state.mode_label = self._mode_label(active_mode)
            self._state.raw_x = float(self._smooth_x)
            self._state.raw_y = float(self._smooth_y)
            self._state.target_x = target_x
            self._state.target_y = target_y
            self._state.vx = float(vx)
            self._state.vy = float(vy)
            self._state.swing_speed = float(speed)
            self._state.suggested_shot = suggested_shot
            self._state.swing_triggered = swing_triggered
            self._state.special_gesture = special_gesture
            self._state.color_preset_name = self.get_active_color_name()
            self._state.camera_index = self.camera_index
            self._state.sensitivity = sens
            self._state.depth_2d_enabled = depth_2d
            self._state.preview_rgb = preview_rgb
            if self._state.connected:
                self._state.status_text = (
                    "Rastreando!" if tracking else "Mostre a mão/objeto na área"
                )
            return self._copy_state_locked()

    def _copy_state_locked(self) -> CameraState:
        return CameraState(
            connected=self._state.connected,
            tracking=self._state.tracking,
            mode=self._state.mode,
            mode_label=self._state.mode_label,
            raw_x=self._state.raw_x,
            raw_y=self._state.raw_y,
            target_x=self._state.target_x,
            target_y=self._state.target_y,
            vx=self._state.vx,
            vy=self._state.vy,
            swing_speed=self._state.swing_speed,
            suggested_shot=self._state.suggested_shot,
            swing_triggered=self._state.swing_triggered,
            special_gesture=self._state.special_gesture,
            color_preset_name=self._state.color_preset_name,
            camera_index=self._state.camera_index,
            sensitivity=self._state.sensitivity,
            depth_2d_enabled=self._state.depth_2d_enabled,
            status_text=self._state.status_text,
            preview_rgb=self._state.preview_rgb,
        )

    def get_state(self) -> CameraState:
        with self._lock:
            return self._copy_state_locked()
