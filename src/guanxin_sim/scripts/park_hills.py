#!/usr/bin/env python3
"""Single source of truth for Guanxin Park hill geometry.

Matches scripts/build_stage46_blender.py lines 351-376 exactly so Gazebo
collisions and quad-sdk's GridMap terrain_map align to the millimeter.
"""

import math

PARK_YAW = math.radians(-19.0)
_PC = math.cos(PARK_YAW)
_PS = math.sin(PARK_YAW)


def _pp(dx: float, dy: float):
    dx, dy = dx * 0.78, dy * 0.82
    return (172.0 + dx * _PC - dy * _PS, 293.0 + dx * _PS + dy * _PC)


def _make_hill(name: str, dx: float, dy: float, radius: float, height: float, sides: int):
    cx, cy = _pp(dx, dy)
    verts = [
        (
            cx + radius * math.cos(2.0 * math.pi * i / sides),
            cy + radius * math.sin(2.0 * math.pi * i / sides),
            0.0,
        )
        for i in range(sides)
    ]
    apex = (cx, cy, height)
    faces = []
    for i in range(sides):
        v0 = verts[i]
        v1 = verts[(i + 1) % sides]
        e0 = (v0[0] - cx, v0[1] - cy)
        e1 = (v1[0] - cx, v1[1] - cy)
        det = e0[0] * e1[1] - e0[1] * e1[0]
        # Outward normal = (v1 - v0) x (apex - v0)
        ax, ay, az = v1[0] - v0[0], v1[1] - v0[1], v1[2] - v0[2]
        bx, by, bz = apex[0] - v0[0], apex[1] - v0[1], apex[2] - v0[2]
        nx = ay * bz - az * by
        ny = az * bx - ax * bz
        nz = ax * by - ay * bx
        nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
        normal = (nx / nlen, ny / nlen, nz / nlen)
        faces.append((v0, v1, apex, e0, e1, det, normal))
    return {
        'name': name,
        'cx': cx,
        'cy': cy,
        'radius': radius,
        'height': height,
        'sides': sides,
        'verts': verts,
        'apex': apex,
        'faces': faces,
    }


PARK_HILLS = [
    _make_hill('park_hill', 18.0, 26.0, 17.0, 5.2, 10),
    _make_hill('park_toddler_hill_0', -22.0, -24.0, 8.0, 2.6, 9),
    _make_hill('park_toddler_hill_1', -6.0, -28.0, 7.0, 2.3, 9),
]


def sample_terrain(x: float, y: float, base_elevation: float = 0.0):
    """Return (z, nx, ny, nz) at world (x, y) over the Guanxin Park hills."""
    best_z = base_elevation
    best_n = (0.0, 0.0, 1.0)
    for hill in PARK_HILLS:
        px = x - hill['cx']
        py = y - hill['cy']
        if px * px + py * py > hill['radius'] * hill['radius'] + 1e-6:
            continue
        ang = math.atan2(py, px)
        if ang < 0.0:
            ang += 2.0 * math.pi
        idx = int(ang * hill['sides'] / (2.0 * math.pi)) % hill['sides']
        # Check exact sector (plus neighbor for floating-point edge safety)
        for off in (0, -1, 1):
            _, _, _, e0, e1, det, normal = hill['faces'][(idx + off) % hill['sides']]
            if abs(det) < 1e-12:
                continue
            u = (px * e1[1] - py * e1[0]) / det
            v = (e0[0] * py - e0[1] * px) / det
            if u >= -1e-6 and v >= -1e-6 and (u + v) <= 1.0 + 1e-6:
                z = hill['height'] * max(0.0, 1.0 - u - v)
                if z > best_z:
                    best_z = z
                    best_n = normal
                break
    return best_z, best_n[0], best_n[1], best_n[2]
