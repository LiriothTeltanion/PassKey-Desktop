"""Pure-Python antialiased vector glyphs rendered as RGBA Tk PhotoImages.

No external icon files or third-party imaging packages are used. Every action
glyph and service badge is synthesized from signed distance fields into an
8-bit RGBA PNG byte stream so icons composite cleanly over any button hover,
focus, alternating table row or selection background.
"""

from __future__ import annotations

import base64
import math
import re
import struct
import tkinter as tk
import zlib
from typing import TYPE_CHECKING, Callable

if TYPE_CHECKING:
    from .styles import StyleManager


# ============================================================================
# RGBA PNG ENCODING AND COLOR UTILS
# ============================================================================

def _hex_rgb(color: str) -> tuple[int, int, int]:
    return int(color[1:3], 16), int(color[3:5], 16), int(color[5:7], 16)


def _blend_rgb(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = min(1.0, max(0.0, t))
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def _encode_rgba_png(width: int, height: int, rows: list[bytes]) -> bytes:
    """Encode raw RGBA scanlines as a minimal valid PNG."""
    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    raw = b"".join(b"\x00" + row for row in rows)
    idat = zlib.compress(raw, level=6)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")


def _render_sdf(
    master: tk.Misc,
    size: int,
    layers: list[tuple[Callable[[float, float], float], tuple[int, int, int], float]],
) -> tk.PhotoImage:
    """Rasterize normalized [0, 1] SDF layers into an antialiased RGBA PhotoImage."""
    rows: list[bytes] = []
    inv = 1.0 / size
    for py in range(size):
        y = (py + 0.5) * inv
        row = bytearray(size * 4)
        offset = 0
        for px in range(size):
            x = (px + 0.5) * inv
            r = g = b = 0.0
            a = 0.0
            for sdf, (lr, lg, lb), opacity in layers:
                cov = min(1.0, max(0.0, 0.5 - sdf(x, y) * size)) * opacity
                if cov <= 0.0:
                    continue
                # Porter-Duff source-over in straight alpha
                out_a = cov + a * (1.0 - cov)
                if out_a > 1e-6:
                    r = (lr * cov + r * a * (1.0 - cov)) / out_a
                    g = (lg * cov + g * a * (1.0 - cov)) / out_a
                    b = (lb * cov + b * a * (1.0 - cov)) / out_a
                    a = out_a
            row[offset] = min(255, max(0, round(r)))
            row[offset + 1] = min(255, max(0, round(g)))
            row[offset + 2] = min(255, max(0, round(b)))
            row[offset + 3] = min(255, max(0, round(a * 255)))
            offset += 4
        rows.append(bytes(row))
    encoded = base64.b64encode(_encode_rgba_png(size, size, rows))
    return tk.PhotoImage(master=master, data=encoded)


# ============================================================================
# SIGNED DISTANCE FIELD PRIMITIVES (NORMALIZED 0..1 SPACE)
# ============================================================================

def _circle(cx: float, cy: float, radius: float) -> Callable[[float, float], float]:
    def fn(x: float, y: float) -> float:
        return math.hypot(x - cx, y - cy) - radius
    return fn


def _ring(cx: float, cy: float, radius: float, width: float) -> Callable[[float, float], float]:
    half = width * 0.5
    def fn(x: float, y: float) -> float:
        return abs(math.hypot(x - cx, y - cy) - radius) - half
    return fn


def _round_rect(cx: float, cy: float, hx: float, hy: float, r: float) -> Callable[[float, float], float]:
    ix, iy = max(0.0, hx - r), max(0.0, hy - r)
    def fn(x: float, y: float) -> float:
        dx = abs(x - cx) - ix
        dy = abs(y - cy) - iy
        return math.hypot(max(dx, 0.0), max(dy, 0.0)) + min(max(dx, dy), 0.0) - r
    return fn


def _round_rect_outline(
    cx: float, cy: float, hx: float, hy: float, r: float, width: float
) -> Callable[[float, float], float]:
    base = _round_rect(cx, cy, hx, hy, r)
    half = width * 0.5
    return lambda x, y: abs(base(x, y)) - half


def _segment(
    ax: float, ay: float, bx: float, by: float, width: float
) -> Callable[[float, float], float]:
    vx, vy = bx - ax, by - ay
    denom = vx * vx + vy * vy or 1e-9
    half = width * 0.5
    def fn(x: float, y: float) -> float:
        t = min(1.0, max(0.0, ((x - ax) * vx + (y - ay) * vy) / denom))
        return math.hypot(x - ax - t * vx, y - ay - t * vy) - half
    return fn


def _polyline(points: tuple[tuple[float, float], ...], width: float) -> Callable[[float, float], float]:
    segs = [_segment(ax, ay, bx, by, width) for (ax, ay), (bx, by) in zip(points, points[1:])]
    def fn(x: float, y: float) -> float:
        return min(seg(x, y) for seg in segs)
    return fn


def _arc(
    cx: float, cy: float, radius: float, start_deg: float, end_deg: float, width: float
) -> Callable[[float, float], float]:
    """Circular arc stroked with rounded end caps. Angles in standard math degrees (CCW from +X)."""
    a0 = math.radians(start_deg)
    a1 = math.radians(end_deg)
    span = (a1 - a0) % (2 * math.pi)
    if span <= 1e-6:
        span = 2 * math.pi
    p0x, p0y = cx + radius * math.cos(a0), cy - radius * math.sin(a0)
    p1x, p1y = cx + radius * math.cos(a1), cy - radius * math.sin(a1)
    half = width * 0.5

    def fn(x: float, y: float) -> float:
        dx, dy = x - cx, cy - y
        ang = (math.atan2(dy, dx) - a0) % (2 * math.pi)
        if ang <= span:
            return abs(math.hypot(dx, dy) - radius) - half
        return min(math.hypot(x - p0x, y - p0y), math.hypot(x - p1x, y - p1y)) - half
    return fn


def _union(*fns: Callable[[float, float], float]) -> Callable[[float, float], float]:
    return lambda x, y: min(fn(x, y) for fn in fns)


def _subtract(
    base: Callable[[float, float], float], cut: Callable[[float, float], float]
) -> Callable[[float, float], float]:
    return lambda x, y: max(base(x, y), -cut(x, y))


def _polygon(points: tuple[tuple[float, float], ...]) -> Callable[[float, float], float]:
    """Signed distance to a simple closed polygon (negative inside)."""
    n = len(points)
    edges = [
        (points[i][0], points[i][1], points[(i + 1) % n][0], points[(i + 1) % n][1])
        for i in range(n)
    ]

    def fn(x: float, y: float) -> float:
        d2 = 9.0
        inside = False
        for ax, ay, bx, by in edges:
            vx, vy = bx - ax, by - ay
            denom = vx * vx + vy * vy or 1e-9
            t = min(1.0, max(0.0, ((x - ax) * vx + (y - ay) * vy) / denom))
            px, py = ax + t * vx, ay + t * vy
            d2 = min(d2, (x - px) ** 2 + (y - py) ** 2)
            if ((ay > y) != (by > y)) and (x < (bx - ax) * (y - ay) / ((by - ay) or 1e-9) + ax):
                inside = not inside
        dist = math.sqrt(d2)
        return -dist if inside else dist
    return fn


def _star_points(cx: float, cy: float, outer_r: float, inner_r: float) -> tuple[tuple[float, float], ...]:
    pts: list[tuple[float, float]] = []
    for i in range(10):
        ang = math.radians(90 + i * 36)
        r = outer_r if i % 2 == 0 else inner_r
        pts.append((cx + r * math.cos(ang), cy - r * math.sin(ang)))
    return tuple(pts)


def _scale_sdf(
    fn: Callable[[float, float], float], scale: float, ox: float = 0.0, oy: float = 0.0
) -> Callable[[float, float], float]:
    """Scale a centered [0, 1] glyph SDF into a sub-region of a badge."""
    inv = 1.0 / scale
    return lambda x, y: fn((x - 0.5 - ox) * inv + 0.5, (y - 0.5 - oy) * inv + 0.5) * scale


# ============================================================================
# ACTION GLYPH DEFINITIONS
# ============================================================================

def _action_sdf(name: str, stroke: float = 0.095) -> Callable[[float, float], float]:
    """Return a single combined SDF for a named UI action glyph."""
    if name == "add":
        return _union(_segment(0.50, 0.20, 0.50, 0.80, stroke),
                      _segment(0.20, 0.50, 0.80, 0.50, stroke))

    if name == "lock":
        body = _round_rect_outline(0.50, 0.64, 0.27, 0.21, 0.07, stroke)
        shackle = _arc(0.50, 0.43, 0.16, 0, 180, stroke)
        keyhole = _circle(0.50, 0.64, stroke * 0.55)
        return _union(body, shackle, keyhole)

    if name == "unlock":
        body = _round_rect_outline(0.50, 0.65, 0.27, 0.21, 0.07, stroke)
        shackle = _arc(0.50, 0.40, 0.16, 28, 180, stroke)
        post = _segment(0.34, 0.40, 0.34, 0.45, stroke)
        dot = _circle(0.50, 0.65, stroke * 0.55)
        return _union(body, shackle, post, dot)

    if name == "generator" or name == "key":
        bow = _ring(0.31, 0.50, 0.16, stroke)
        shaft = _segment(0.47, 0.50, 0.84, 0.50, stroke)
        tooth1 = _segment(0.67, 0.50, 0.67, 0.66, stroke)
        tooth2 = _segment(0.81, 0.50, 0.81, 0.63, stroke)
        return _union(bow, shaft, tooth1, tooth2)

    if name == "health" or name == "shield":
        shield_pts = ((0.50, 0.15), (0.81, 0.27), (0.78, 0.57), (0.50, 0.85), (0.22, 0.57), (0.19, 0.27))
        outline = lambda x, y, p=_polygon(shield_pts): abs(p(x, y)) - stroke * 0.48
        tick = _polyline(((0.36, 0.51), (0.46, 0.61), (0.65, 0.41)), stroke * 0.92)
        return _union(outline, tick)

    if name == "menu":
        return _union(
            _segment(0.20, 0.29, 0.80, 0.29, stroke),
            _segment(0.20, 0.50, 0.72, 0.50, stroke),
            _segment(0.20, 0.71, 0.80, 0.71, stroke),
        )

    if name == "search":
        lens = _ring(0.44, 0.44, 0.23, stroke)
        handle = _segment(0.61, 0.61, 0.81, 0.81, stroke * 1.1)
        return _union(lens, handle)

    if name == "star_empty":
        star = _polygon(_star_points(0.50, 0.52, 0.36, 0.16))
        return lambda x, y: abs(star(x, y)) - stroke * 0.45

    if name == "star_filled":
        return _polygon(_star_points(0.50, 0.52, 0.37, 0.17))

    if name == "reset":
        arc = _arc(0.50, 0.50, 0.27, -20, 265, stroke)
        head = _polyline(((0.36, 0.23), (0.51, 0.23), (0.47, 0.37)), stroke * 0.95)
        return _union(arc, head)

    if name == "details":
        frame = _round_rect_outline(0.50, 0.50, 0.28, 0.32, 0.07, stroke)
        line1 = _segment(0.35, 0.39, 0.65, 0.39, stroke * 0.85)
        line2 = _segment(0.35, 0.53, 0.65, 0.53, stroke * 0.85)
        line3 = _segment(0.35, 0.67, 0.54, 0.67, stroke * 0.85)
        return _union(frame, line1, line2, line3)

    if name == "edit":
        shaft = _segment(0.28, 0.72, 0.69, 0.31, stroke * 1.05)
        tip = _polyline(((0.22, 0.78), (0.28, 0.72)), stroke * 0.85)
        cap = _segment(0.60, 0.24, 0.76, 0.40, stroke * 0.95)
        base = _segment(0.21, 0.82, 0.79, 0.82, stroke * 0.85)
        return _union(shaft, tip, cap, base)

    if name == "delete":
        lid = _segment(0.22, 0.28, 0.78, 0.28, stroke)
        handle = _segment(0.40, 0.20, 0.60, 0.20, stroke)
        bin_box = _round_rect_outline(0.50, 0.57, 0.21, 0.24, 0.05, stroke)
        rib1 = _segment(0.43, 0.44, 0.43, 0.69, stroke * 0.8)
        rib2 = _segment(0.57, 0.44, 0.57, 0.69, stroke * 0.8)
        return _union(lid, handle, bin_box, rib1, rib2)

    if name == "diagnostics":
        frame = _round_rect_outline(0.50, 0.50, 0.33, 0.27, 0.07, stroke * 0.92)
        pulse = _polyline(((0.24, 0.52), (0.37, 0.52), (0.45, 0.36), (0.55, 0.65),
                           (0.63, 0.52), (0.76, 0.52)), stroke * 0.88)
        return _union(frame, pulse)

    if name == "copy":
        front = _round_rect_outline(0.57, 0.57, 0.21, 0.24, 0.06, stroke)
        back = _polyline(((0.36, 0.66), (0.24, 0.66), (0.24, 0.24), (0.61, 0.24), (0.61, 0.33)), stroke)
        return _union(front, back)

    if name == "eye":
        top = _arc(0.50, 0.74, 0.42, 46, 134, stroke)
        bot = _arc(0.50, 0.26, 0.42, 226, 314, stroke)
        pupil = _circle(0.50, 0.50, 0.11)
        return _union(top, bot, pupil)

    if name == "eye_off":
        top = _arc(0.50, 0.74, 0.42, 46, 134, stroke)
        bot = _arc(0.50, 0.26, 0.42, 226, 314, stroke)
        slash = _segment(0.22, 0.78, 0.78, 0.22, stroke * 1.05)
        return _union(top, bot, slash)

    if name == "backup":
        base = _round_rect_outline(0.50, 0.68, 0.31, 0.14, 0.05, stroke)
        stem = _segment(0.50, 0.52, 0.50, 0.22, stroke)
        head = _polyline(((0.35, 0.36), (0.50, 0.21), (0.65, 0.36)), stroke)
        return _union(base, stem, head)

    if name == "check":
        return _polyline(((0.24, 0.53), (0.43, 0.72), (0.77, 0.31)), stroke * 1.15)

    # Fallback: clean geometric diamond
    return _polygon(((0.50, 0.20), (0.80, 0.50), (0.50, 0.80), (0.20, 0.50)))


# ============================================================================
# AUTHENTIC DRAWN VECTOR SERVICE / CATEGORY GLYPHS
# ============================================================================

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("music", ("music", "spotify", "bandcamp", "soundcloud", "tidal", "música", "מוזיקה")),
    ("repository", ("github", "gitlab", "bitbucket", "repository", "repositorio", "מאגר")),
    ("calendar", ("calendar", "agenda", "calendario", "יומן")),
    ("creative", ("design", "figma", "canva", "adobe", "diseño", "עיצוב")),
    ("photos", ("photos", "camera", "flickr", "instagram", "fotos", "תמונות")),
    ("messages", ("whatsapp", "telegram", "messenger", "signal", "discord", "mensajes", "הודעות")),
    ("email", ("correo", "דואר")),
    ("banking", ("banco", "בנק")),
    ("cloud", ("nube", "ענן")),
    ("education", ("estudios", "לימודים")),
    ("gaming", ("juegos", "משחקים")),
    ("healthcare", ("salud", "בריאות")),
    ("work", ("trabajo", "עבודה")),
    ("travel", ("viaje", "נסיעות")),
    ("email", ("email", "mail", "inbox", "post", "smtp", "imap", "proton", "outlook", "gmail", "hotmail", "webmail", "protonmail")),
    ("banking", ("bank", "banking", "finance", "pay", "wallet", "card", "credit", "broker", "tax", "taxes", "invest", "investment", "paypal", "payments")),
    ("cloud", ("cloud", "storage", "drive", "backup", "sync", "bucket", "s3", "nas", "dropbox", "icloud", "onedrive")),
    ("streaming", ("stream", "streaming", "media", "video", "music", "audio", "podcast", "cinema", "tv", "lumen", "youtube")),
    ("shopping", ("shop", "shopping", "store", "market", "retail", "order", "outdoor", "trailhead")),
    ("education", ("education", "learn", "learning", "course", "school", "university", "academy", "study", "quill")),
    ("gaming", ("game", "gaming", "arcade", "steam", "console", "play", "guild")),
    ("healthcare", ("health", "healthcare", "medical", "clinic", "doctor", "pharmacy", "dental", "willow")),
    ("social", ("social", "chat", "forum", "community", "message", "network")),
    ("travel", ("travel", "flight", "hotel", "airline", "transit", "rail", "map", "taxi")),
    ("security", ("security", "vpn", "auth", "vault", "passkey", "2fa", "ssh", "cert")),
    ("work", ("work", "dev", "code", "git", "studio", "forge", "office", "admin", "server", "api", "pixel", "github", "gitlab", "postgres", "postgresql", "development", "devops")),
)

# Maps each service archetype to a semantic theme color token for subtle distinction.
_ARCHETYPE_TONES: dict[str, str] = {
    "music": "brass",
    "repository": "success",
    "calendar": "warning",
    "creative": "brass",
    "photos": "accent",
    "messages": "success",
    "email": "accent",
    "banking": "brass",
    "cloud": "accent",
    "work": "success",
    "streaming": "warning",
    "shopping": "brass",
    "education": "success",
    "gaming": "accent",
    "healthcare": "error",
    "social": "accent",
    "travel": "success",
    "security": "brass",
    "vault": "accent",
}


def classify_service(service_name: str, category: str = "") -> str:
    """Choose a vector service glyph archetype from category and service name."""
    # Prefer the explicit category. Match complete words, including compound
    # labels such as TeamMail, without reading "post" in PostgreSQL or "tax"
    # in Taxi. An underscore is a separator, just like a space or a hyphen.
    for label in (category, service_name):
        if not label:
            continue
        words = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", label)
        tokens = set(re.findall(r"[^\W_]+", f"{label} {words}".casefold()))
        for archetype, keywords in _CATEGORY_KEYWORDS:
            if any(word in tokens or word + "s" in tokens for word in keywords):
                return archetype
    return "vault"


def _service_sdf(archetype: str, stroke: float = 0.088) -> Callable[[float, float], float]:
    """Return a clean geometric vector SDF for one service archetype."""
    if archetype == "music":
        return _union(
            _polyline(((0.40, 0.69), (0.40, 0.30), (0.77, 0.20), (0.77, 0.61)), stroke),
            _circle(0.31, 0.69, 0.13), _circle(0.68, 0.61, 0.13),
        )
    if archetype == "repository":
        return _union(
            _segment(0.31, 0.32, 0.31, 0.66, stroke),
            _polyline(((0.31, 0.60), (0.70, 0.45), (0.70, 0.34)), stroke),
            _circle(0.31, 0.25, 0.12), _circle(0.31, 0.73, 0.12), _circle(0.70, 0.26, 0.12),
        )
    if archetype == "calendar":
        return _union(
            _round_rect_outline(0.5, 0.54, 0.32, 0.28, 0.06, stroke),
            _segment(0.20, 0.44, 0.80, 0.44, stroke),
            _segment(0.34, 0.16, 0.34, 0.30, stroke),
            _segment(0.66, 0.16, 0.66, 0.30, stroke),
            _circle(0.50, 0.63, 0.08),
        )
    if archetype == "creative":
        return _union(
            _polyline(((0.50, 0.16), (0.81, 0.55), (0.66, 0.80), (0.34, 0.80), (0.19, 0.55), (0.50, 0.16)), stroke),
            _segment(0.5, 0.2, 0.5, 0.50, stroke), _circle(0.5, 0.55, 0.09),
        )
    if archetype == "photos":
        return _union(
            _round_rect_outline(0.50, 0.54, 0.35, 0.25, 0.07, stroke),
            _segment(0.41, 0.20, 0.59, 0.20, stroke),
            _ring(0.5, 0.54, 0.12, stroke * 0.85),
        )
    if archetype == "messages":
        return _union(
            _polyline(((0.16, 0.44), (0.83, 0.18), (0.60, 0.83), (0.45, 0.55), (0.16, 0.44)), stroke),
            _segment(0.45, 0.55, 0.81, 0.20, stroke),
        )
    if archetype == "email":
        box = _round_rect_outline(0.50, 0.51, 0.34, 0.24, 0.06, stroke)
        flap = _polyline(((0.20, 0.32), (0.50, 0.55), (0.80, 0.32)), stroke * 0.92)
        return _union(box, flap)

    if archetype == "banking":
        roof = _polyline(((0.18, 0.36), (0.50, 0.19), (0.82, 0.36)), stroke)
        beam = _segment(0.20, 0.39, 0.80, 0.39, stroke * 0.9)
        base = _segment(0.18, 0.77, 0.82, 0.77, stroke)
        p1 = _segment(0.30, 0.44, 0.30, 0.72, stroke * 0.92)
        p2 = _segment(0.50, 0.44, 0.50, 0.72, stroke * 0.92)
        p3 = _segment(0.70, 0.44, 0.70, 0.72, stroke * 0.92)
        return _union(roof, beam, base, p1, p2, p3)

    if archetype == "cloud":
        left = _arc(0.33, 0.56, 0.15, 90, 270, stroke)
        top = _arc(0.51, 0.45, 0.18, 5, 175, stroke)
        right = _arc(0.69, 0.58, 0.13, -90, 85, stroke)
        floor = _segment(0.33, 0.71, 0.69, 0.71, stroke)
        return _union(left, top, right, floor)

    if archetype == "work":
        left = _polyline(((0.38, 0.30), (0.19, 0.50), (0.38, 0.70)), stroke)
        right = _polyline(((0.62, 0.30), (0.81, 0.50), (0.62, 0.70)), stroke)
        slash = _segment(0.55, 0.25, 0.45, 0.75, stroke * 0.9)
        return _union(left, right, slash)

    if archetype == "streaming":
        ring = _ring(0.50, 0.50, 0.34, stroke * 0.92)
        play = _polygon(((0.42, 0.35), (0.67, 0.50), (0.42, 0.65)))
        return _union(ring, play)

    if archetype == "shopping":
        bag = _round_rect_outline(0.50, 0.58, 0.28, 0.24, 0.06, stroke)
        handle = _arc(0.50, 0.36, 0.14, 0, 180, stroke)
        return _union(bag, handle)

    if archetype == "education":
        left_page = _polyline(((0.50, 0.34), (0.20, 0.28), (0.20, 0.70), (0.50, 0.76)), stroke)
        right_page = _polyline(((0.50, 0.34), (0.80, 0.28), (0.80, 0.70), (0.50, 0.76)), stroke)
        spine = _segment(0.50, 0.34, 0.50, 0.76, stroke * 0.85)
        return _union(left_page, right_page, spine)

    if archetype == "gaming":
        shell = _round_rect_outline(0.50, 0.52, 0.34, 0.22, 0.14, stroke)
        d_h = _segment(0.28, 0.52, 0.44, 0.52, stroke * 0.88)
        d_v = _segment(0.36, 0.44, 0.36, 0.60, stroke * 0.88)
        b1 = _circle(0.65, 0.47, stroke * 0.58)
        b2 = _circle(0.73, 0.56, stroke * 0.58)
        return _union(shell, d_h, d_v, b1, b2)

    if archetype == "healthcare":
        h_bar = _round_rect(0.50, 0.50, 0.29, 0.10, 0.03)
        v_bar = _round_rect(0.50, 0.50, 0.10, 0.29, 0.03)
        return _union(h_bar, v_bar)

    if archetype == "social":
        bubble = _round_rect_outline(0.50, 0.45, 0.32, 0.23, 0.11, stroke)
        tail = _polyline(((0.34, 0.68), (0.26, 0.80), (0.46, 0.68)), stroke * 0.92)
        dot1 = _circle(0.38, 0.45, stroke * 0.48)
        dot2 = _circle(0.50, 0.45, stroke * 0.48)
        dot3 = _circle(0.62, 0.45, stroke * 0.48)
        return _union(bubble, tail, dot1, dot2, dot3)

    if archetype == "travel":
        ring = _ring(0.50, 0.50, 0.34, stroke * 0.92)
        needle = _polygon(((0.63, 0.37), (0.54, 0.54), (0.37, 0.63), (0.46, 0.46)))
        return _union(ring, needle)

    if archetype == "security":
        return _action_sdf("health", stroke)

    # Default vault archetype: crafted key
    return _action_sdf("key", stroke)


# ============================================================================
# CACHED PUBLIC API
# ============================================================================

def _cache(styles: "StyleManager") -> dict[tuple, tk.PhotoImage]:
    return styles.root.__dict__.setdefault("_passkey_icons", {})


def action_icon(
    styles: "StyleManager",
    name: str,
    color_key: str = "fg",
    size: int = 15,
) -> tk.PhotoImage:
    """Return a cached antialiased RGBA action glyph scaled for the display."""
    px_size = max(12, styles.px(size))
    key = ("action", styles.current_theme, name, color_key, px_size)
    store = _cache(styles)
    if key in store:
        return store[key]
    colors = styles.get_colors()
    ink = _hex_rgb(colors.get(color_key, colors["fg"]))
    stroke = 0.105 if styles.flat else 0.092
    image = _render_sdf(styles.root, px_size, [(_action_sdf(name, stroke), ink, 1.0)])
    store[key] = image
    return image


def service_icon(
    styles: "StyleManager",
    service_name: str,
    category: str = "",
    size: int = 20,
) -> tk.PhotoImage:
    """Return a cached 20px-class glass squircle service glyph for vault rows."""
    archetype = classify_service(service_name, category)
    px_size = max(16, styles.px(size))
    key = ("service_row", styles.current_theme, archetype, px_size)
    store = _cache(styles)
    if key in store:
        return store[key]

    colors = styles.get_colors()
    tone_hex = colors.get(_ARCHETYPE_TONES.get(archetype, "accent"), colors["accent"])
    tone_rgb = _hex_rgb(tone_hex)
    surface_rgb = _hex_rgb(colors["bg_input"])
    fg_rgb = _hex_rgb(colors["fg"])

    frame = _round_rect(0.50, 0.50, 0.45, 0.45, 0.18)
    rim = _round_rect_outline(0.50, 0.50, 0.44, 0.44, 0.17, 0.075 if styles.flat else 0.055)
    glyph = _scale_sdf(_service_sdf(archetype, 0.105 if styles.flat else 0.095), 0.72)

    if styles.flat:
        layers = [
            (frame, surface_rgb, 1.0),
            (rim, tone_rgb, 1.0),
            (glyph, fg_rgb, 1.0),
        ]
    else:
        tint = _blend_rgb(surface_rgb, tone_rgb, 0.22 if styles.current_theme == "dark" else 0.16)
        border = _blend_rgb(_hex_rgb(colors["edge"]), tone_rgb, 0.52)
        ink = _blend_rgb(tone_rgb, fg_rgb, 0.25) if styles.current_theme == "dark" else tone_rgb
        layers = [
            (frame, tint, 0.96),
            (rim, border, 0.85),
            (glyph, ink, 1.0),
        ]

    image = _render_sdf(styles.root, px_size, layers)
    store[key] = image
    return image


def service_badge(
    styles: "StyleManager",
    service_name: str,
    category: str = "",
    size: int = 46,
    neutral: bool = False,
) -> tk.PhotoImage:
    """Return a cached 46px-class beveled glass service badge for the detail panel."""
    archetype = "vault" if neutral else classify_service(service_name, category)
    px_size = max(32, styles.px(size))
    key = ("service_badge", styles.current_theme, archetype, neutral, px_size)
    store = _cache(styles)
    if key in store:
        return store[key]

    colors = styles.get_colors()
    tone_key = "edge" if neutral else _ARCHETYPE_TONES.get(archetype, "accent")
    tone_rgb = _hex_rgb(colors.get(tone_key, colors["accent"]))
    base_rgb = _hex_rgb(colors["bg_input"])
    sheen_rgb = _hex_rgb(colors["edge_hi"])
    fg_rgb = _hex_rgb(colors["fg"])

    outer = _round_rect(0.50, 0.50, 0.46, 0.46, 0.20)
    rim = _round_rect_outline(0.50, 0.50, 0.45, 0.45, 0.19, 0.05 if styles.flat else 0.032)
    top_glint = _segment(0.24, 0.10, 0.76, 0.10, 0.025)
    glyph = _scale_sdf(_service_sdf(archetype, 0.088), 0.64)

    if styles.flat:
        layers = [
            (outer, base_rgb, 1.0),
            (rim, fg_rgb if neutral else tone_rgb, 1.0),
            (glyph, fg_rgb, 1.0),
        ]
    else:
        fill = _blend_rgb(base_rgb, tone_rgb, 0.10 if neutral else (0.24 if styles.current_theme == "dark" else 0.15))
        border = _blend_rgb(_hex_rgb(colors["edge"]), tone_rgb, 0.60 if not neutral else 0.15)
        ink = _hex_rgb(colors["muted"]) if neutral else (
            _blend_rgb(tone_rgb, fg_rgb, 0.28) if styles.current_theme == "dark" else tone_rgb
        )
        layers = [
            (outer, fill, 0.98),
            (top_glint, sheen_rgb, 0.42),
            (rim, border, 0.92),
            (glyph, ink, 1.0),
        ]

    image = _render_sdf(styles.root, px_size, layers)
    store[key] = image
    return image
