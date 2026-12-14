"""Builds the feet that hold an A2 poster board upright (landscape, 594 x 420 mm).

Two identical feet per board. Each foot is a side profile extruded 40 mm:
a 180 mm deep base, a slot tilted 12 deg back, a low front lip (covers only the
bottom ~14 mm of the board) and a tall back buttress the board leans on.

    python3 build_stl.py      -> poster_stand_5mm.stl / _3mm.stl (+ .3mf, preview.png)
                                 poster_stand_low_5mm.stl (+ _x10.3mf: 5 pairs on 2 plates)

Requires: pip install manifold3d numpy matplotlib
"""
import math
import os
import struct
import sys

import numpy as np
from manifold3d import CrossSection, JoinType

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
from make_plate import write_project, orient  # noqa: E402

Q = 64  # segments per 360 deg on rounded corners

TILT    = 12.0   # board leans back this much (deg)
DEPTH   = 180.0  # base, front to back
WIDTH   = 40.0   # foot width, along the board edge
BASE_T  = 6.0    # base plate thickness
SLOT_X  = 58.0   # front edge of the slot, from the front of the base
LIP     = 14.0   # front lip, measured along the board
LIP_T   = 8.0    # front lip thickness at the top
LIP_X   = 32.0   # where the front lip meets the base
BACK    = 70.0   # back buttress, measured along the board
BACK_T  = 9.0    # buttress thickness at the top
BACK_X  = 168.0  # where the buttress meets the base
LEAD    = 2.0    # lead-in chamfer at the slot mouth
ROUND   = 2.0    # outside corners rounded
FRAME   = 11.0   # wall left around the window in the buttress
LOW_BACK   = 32.0   # low foot: buttress along the board (top ~38 mm above the table)
LOW_BACK_X = 125.0  # low foot: where its buttress meets the base

SLOTS = {"5mm": 5.5, "3mm": 3.5}  # board thickness -> slot width (0.5 mm play)

t = math.radians(TILT)
U = np.array([math.sin(t), math.cos(t)])    # up along the board
N = np.array([math.cos(t), -math.sin(t)])   # through the board, front -> back


def profile(slot, back=BACK, back_x=BACK_X, window=True):
    p0 = np.array([SLOT_X, BASE_T + 1.0])   # slot floor, front corner (floor is square to the board)
    q0 = p0 + slot * N                      # slot floor, back corner
    pts = [(0, 0), (DEPTH, 0), (DEPTH, BASE_T), (back_x, BASE_T),
           q0 + back * U + BACK_T * N, q0 + back * U + LEAD * N, q0 + (back - LEAD) * U, q0,
           p0, p0 + (LIP - LEAD) * U, p0 + LIP * U - LEAD * N, p0 + LIP * U - LIP_T * N,
           (LIP_X, BASE_T), (0, BASE_T)]
    shape = CrossSection([[tuple(map(float, p)) for p in pts]])

    if window:  # window through the buttress: saves plastic, keeps an 11 mm frame
        qb = q0 + (BASE_T - q0[1]) / U[1] * U   # slot back face at base height
        tri = CrossSection([[tuple(map(float, p)) for p in
                             (qb, (back_x, BASE_T), q0 + back * U + BACK_T * N, q0 + back * U)]])
        shape = shape - tri.offset(-FRAME - 3, JoinType.Miter, 10).offset(3, JoinType.Round, quality=Q)

    # round the outside corners (the slot floor corners stay sharp for the board edge)
    return shape.offset(-ROUND, JoinType.Round, quality=Q).offset(ROUND, JoinType.Round, quality=Q), p0


def to_arrays(m):
    mesh = m.to_mesh()
    return np.array(mesh.vert_properties)[:, :3].astype(np.float64), np.array(mesh.tri_verts)


def write_stl(path, v, f, title):
    tri = v[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    with open(path, "wb") as fh:
        fh.write(title.encode().ljust(80, b" "))
        fh.write(struct.pack("<I", len(f)))
        for ni, ti in zip(n, tri):
            fh.write(struct.pack("<12fH", *ni, *ti.ravel(), 0))


def standing(v):
    """profile (x = depth, y = height), extruded along z  ->  X = width, Y = depth, Z = height"""
    return np.c_[v[:, 2], v[:, 0], v[:, 1]]


def preview(v, f, slot, p0, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    light = np.array([0.35, -0.55, 0.75]); light /= np.linalg.norm(light)

    def shade(tri, rgb):
        n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
        s = 0.45 + 0.55 * np.clip(n @ light, 0, 1)
        return np.c_[np.outer(s, rgb), np.ones_like(s)]

    fig = plt.figure(figsize=(14, 6.2), dpi=110, facecolor="white")

    # left: the board standing on its two feet
    ax = fig.add_axes([0.0, 0.0, 0.62, 1.0], projection="3d")
    sv = standing(v)
    for x0 in (110 - WIDTH / 2, 594 - 110 - WIDTH / 2):
        tri = (sv + [x0, 0, 0])[f]
        ax.add_collection3d(Poly3DCollection(tri, facecolors=shade(tri, (0.93, 0.87, 0.74)), edgecolor="none"))
    a = np.array([0, *p0]); u = np.array([0, *U]); n = np.array([0, *N]); w = np.array([594, 0, 0])
    b = [a, a + w, a + w + 420 * u, a + 420 * u]
    c = [p + (slot - 0.5) * n for p in b]
    board = [b, c, [b[0], b[1], c[1], c[0]], [b[3], b[2], c[2], c[3]], [b[0], b[3], c[3], c[0]], [b[1], b[2], c[2], c[1]]]
    ax.add_collection3d(Poly3DCollection(board, facecolors=(0.55, 0.62, 0.72, 0.28), edgecolor=(0.3, 0.35, 0.45, 0.6), lw=0.6))
    ax.set_xlim(20, 574); ax.set_ylim(-197, 357); ax.set_zlim(-60, 494)
    ax.set_box_aspect((1, 1, 1)); ax.view_init(16, -38); ax.axis("off")
    ax.set_title("A2 board (594 x 420) on two feet", fontsize=13, pad=-20)

    # right: one foot from the side, with the main sizes
    ax2 = fig.add_axes([0.63, 0.1, 0.35, 0.8])
    shape, _ = profile(slot)
    for poly in shape.to_polygons():
        poly = np.array(poly)
        ax2.fill(*np.r_[poly, poly[:1]].T, color=(0.93, 0.87, 0.74), ec=(0.45, 0.38, 0.25), lw=1.2)
    bb = np.array([p0, p0 + 150 * U, p0 + 150 * U + (slot - 0.5) * N, p0 + (slot - 0.5) * N])
    ax2.fill(*bb.T, color=(0.55, 0.62, 0.72, 0.35), ec=(0.3, 0.35, 0.45), lw=0.8)
    ax2.annotate("", (0, -10), (DEPTH, -10), arrowprops=dict(arrowstyle="<->", lw=0.8))
    ax2.text(DEPTH / 2, -20, f"{DEPTH:.0f} mm", ha="center", fontsize=11)
    ax2.plot(*np.array([p0, p0 + (0, 150)]).T, ls="--", lw=0.8, color="0.5")
    ax2.text(p0[0] + 6, 150, f"{TILT:.0f}\N{DEGREE SIGN}", fontsize=13)
    ax2.text(p0[0] - 52, 40, f"slot {slot} mm", fontsize=11)
    ax2.text(DEPTH - 10, 80, f"width {WIDTH:.0f} mm", ha="right", fontsize=11)
    ax2.set_aspect("equal"); ax2.set_xlim(-15, DEPTH + 15); ax2.set_ylim(-30, 160); ax2.axis("off")
    ax2.set_title("one foot, side view", fontsize=13)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    os.chdir(HERE)
    for name, slot in SLOTS.items():
        shape, p0 = profile(slot)
        part = shape.extrude(WIDTH)
        v, f = to_arrays(part)
        stem = f"poster_stand_{name}"
        write_stl(f"{stem}.stl", standing(v), f, f"A2 poster stand foot, slot {slot} mm")

        # print on its side (profile on the bed): no supports, every layer is the whole profile
        vc, size = orient(v, None)
        parts = [dict(name=f"{stem}_{i + 1}", verts=vc, faces=f, x=128, y=128 + dy, plate=1)
                 for i, dy in enumerate((-(size[1] / 2 + 8), size[1] / 2 + 8))]
        write_project(parts, f"{stem}.3mf", template="../servo_bracket/Servo-U-Bracket.3mf", extruder=2,
                      title=f"A2 poster stand ({name} board)",
                      overrides={"layer_height": "0.2", "wall_loops": "4", "sparse_infill_density": "15%",
                                 "enable_support": "0"})
        # the same two feet, laid out on their side, as one STL for any slicer
        both = np.vstack([p["verts"] + [p["x"], p["y"], size[2] / 2] for p in parts])
        write_stl(f"{stem}_x2.stl", both, np.vstack([f, f + len(vc)]), f"A2 poster stand, 2 feet, slot {slot} mm")

        # 4 feet (two boards) only fit the 256 mm bed standing up, in a row: still no supports
        # (steepest overhang is the window ceiling, 39 deg from the bed)
        vs, ssize = orient(standing(v), None)
        four = [dict(name=f"{stem}_{i + 1}", verts=vs, faces=f, x=128 + (i - 1.5) * (ssize[0] + 12), y=128, plate=1)
                for i in range(4)]
        write_project(four, f"{stem}_x4.3mf", template="../servo_bracket/Servo-U-Bracket.3mf", extruder=2,
                      title=f"A2 poster stand x4 ({name} board)",
                      overrides={"layer_height": "0.2", "wall_loops": "4", "sparse_infill_density": "15%",
                                 "enable_support": "0"})
        write_stl(f"{stem}_x4.stl", np.vstack([p["verts"] + [p["x"], p["y"], ssize[2] / 2] for p in four]),
                  np.vstack([f + i * len(vs) for i in range(4)]), f"A2 poster stand, 4 feet, slot {slot} mm")
        if name == "5mm":
            preview(v, f, slot, p0, "preview.png")
        print(f"{stem}: status {part.status()}, genus {part.genus()}, volume {part.volume() / 1000:.1f} cm3, "
              f"size {np.round(size, 1)} mm")

    # Low foot: the shape a test print stopped at half height turned out to be (and held the board fine),
    # drawn as a finished part with a closed top. 5 per plate standing in a row, 2 plates = 5 pairs.
    slot = SLOTS["5mm"]
    shape, p0 = profile(slot, back=LOW_BACK, back_x=LOW_BACK_X, window=False)
    part = shape.extrude(WIDTH)
    v, f = to_arrays(part)
    stem = "poster_stand_low_5mm"
    write_stl(f"{stem}.stl", standing(v), f, f"A2 poster stand low foot, slot {slot} mm")
    vs, ssize = orient(standing(v), None)
    row = [dict(verts=vs, faces=f, x=128 + (i - 2) * (ssize[0] + 8), y=128) for i in range(5)]
    write_project([dict(r, name=f"{stem}_{k * 5 + i + 1}", plate=k + 1) for k in range(2) for i, r in enumerate(row)],
                  f"{stem}_x10.3mf", template="../servo_bracket/Servo-U-Bracket.3mf", extruder=2,
                  title="A2 poster stand, low, 5 pairs",
                  # quick print: thicker layers, 3 walls, light infill (a foam board weighs a few hundred grams)
                  overrides={"layer_height": "0.24", "wall_loops": "3", "sparse_infill_density": "8%",
                             "enable_support": "0"})
    write_stl(f"{stem}_x5.stl", np.vstack([r["verts"] + [r["x"], r["y"], ssize[2] / 2] for r in row]),
              np.vstack([f + i * len(vs) for i in range(5)]), f"A2 poster stand, 5 low feet, slot {slot} mm")
    print(f"{stem}: status {part.status()}, genus {part.genus()}, volume {part.volume() / 1000:.1f} cm3, "
          f"size {np.round(ssize, 1)} mm (standing)")
