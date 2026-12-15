"""Desk stand for a half-A4 sheet (A5, 148 x 210 mm, either way up): the sheet stands in a slot along
the front and leans on a back panel tilted 15 deg. One piece, printed standing, no supports.

    python3 build_stl.py      -> paper_stand.stl (one), paper_stand_x2.3mf (two on one plate), preview.png

Requires: pip install manifold3d numpy matplotlib
"""
import math
import os
import sys

import numpy as np
from manifold3d import CrossSection, JoinType, Manifold

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "poster_stand"))
from make_plate import write_project, orient           # noqa: E402
from build_stl import write_stl, standing, to_arrays   # noqa: E402  (poster_stand helpers)

Q = 48
TILT     = 15.0   # back panel leans back this much (deg)
WIDTH    = 160.0  # along the sheet (A5 upright is 148 wide; A5 sideways, 210, overhangs 25 mm each side)
DEPTH    = 70.0   # base, front to back
BASE_T   = 2.4    # base plate
LIP_U    = 4.0    # front face of the lip, from the front edge
LIP_T    = 2.0    # lip thickness
LIP_H    = 10.0   # lip height above the base
SLOT     = 3.0    # gap between lip and panel (paper, card or a laminated sheet)
PANEL_T  = 1.8    # back panel thickness
PANEL_L  = 120.0  # back panel length (along the panel)
GUSSET_L = 55.0   # gussets behind the panel reach this far up it
GUSSET_T = 3.0
GUSSET_U = DEPTH - 6.0   # where the gussets meet the base
WINDOW   = 10.0   # frame left around the two windows in the base

t = math.radians(TILT)
U = np.array([math.sin(t), math.cos(t)])     # up the panel
N = np.array([math.cos(t), -math.sin(t)])    # through the panel, front -> back


def cs(pts):
    pts = [tuple(map(float, p)) for p in pts]
    area = sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(pts, pts[1:] + pts[:1]))
    return CrossSection([pts if area > 0 else pts[::-1]])   # counter-clockwise, or it reads as a hole


def body():
    f0 = np.array([LIP_U + LIP_T + SLOT, BASE_T])        # panel front face, at the base
    b0 = f0 + PANEL_T * N
    base = cs([(0, 0), (DEPTH, 0), (DEPTH, BASE_T), (0, BASE_T)])
    lip = cs([(LIP_U, 0), (LIP_U + LIP_T, 0), (LIP_U + LIP_T, BASE_T + LIP_H), (LIP_U, BASE_T + LIP_H)])
    panel = cs([f0 - U, b0 - U, b0 + PANEL_L * U, f0 + PANEL_L * U])     # starts a little into the base
    profile = (base + lip + panel).offset(-0.6, JoinType.Round, quality=Q).offset(0.6, JoinType.Round, quality=Q)
    m = profile.extrude(WIDTH)

    gusset = cs([b0 - 0.5 * N - U, b0 - 0.5 * N + GUSSET_L * U, (GUSSET_U, BASE_T - 0.5), (GUSSET_U, 0), b0 - U])
    for z in (0.0, WIDTH / 2 - GUSSET_T / 2, WIDTH - GUSSET_T):
        m += gusset.extrude(GUSSET_T).translate((0, 0, z))

    # two windows in the base behind the panel, between the gussets
    u0, u1 = b0[0] + WINDOW, GUSSET_U - WINDOW
    for z0, z1 in ((GUSSET_T + WINDOW, WIDTH / 2 - GUSSET_T / 2 - WINDOW),
                   (WIDTH / 2 + GUSSET_T / 2 + WINDOW, WIDTH - GUSSET_T - WINDOW)):
        hole = cs([(u0, -1), (u1, -1), (u1, BASE_T + 1), (u0, BASE_T + 1)]).extrude(z1 - z0).translate((0, 0, z0))
        m -= hole
    return m, f0


def preview(v, f, f0, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from mpl_toolkits.mplot3d.art3d import Poly3DCollection

    light = np.array([0.35, -0.55, 0.75]); light /= np.linalg.norm(light)
    tri = standing(v)[f]
    n = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    s = 0.4 + 0.6 * np.clip(np.abs(n @ light), 0, 1)
    fig = plt.figure(figsize=(12, 5.4), dpi=110, facecolor="white")
    for k, (azim, title) in enumerate(((-60, "front"), (125, "back"))):
        ax = fig.add_axes([k * 0.5, 0, 0.5, 0.92], projection="3d")
        ax.add_collection3d(Poly3DCollection(tri, facecolors=np.c_[np.outer(s, (0.94, 0.5, 0.2)), np.ones_like(s)],
                                             edgecolor="none"))
        ax.set_xlim(0, 160); ax.set_ylim(-45, 115); ax.set_zlim(0, 160)
        ax.set_box_aspect((1, 1, 1)); ax.view_init(20, azim); ax.axis("off")
        ax.set_title(title, fontsize=12)
    fig.savefig(path, facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    os.chdir(HERE)
    m, f0 = body()
    v, f = to_arrays(m)
    write_stl("paper_stand.stl", standing(v), f, "Half-A4 paper stand")
    # printed standing (base on the bed); two side by side along the bed's moving axis
    vs, size = orient(standing(v), None)
    two = [dict(name=f"paper_stand_{i + 1}", verts=vs, faces=f, x=128, y=128 + dy, plate=1)
           for i, dy in enumerate((-(size[1] / 2 + 6), size[1] / 2 + 6))]
    write_project(two, "paper_stand_x2.3mf", template="../servo_bracket/Servo-U-Bracket.3mf", extruder=2,
                  title="Half-A4 paper stand x2",
                  overrides={"layer_height": "0.24", "wall_loops": "2", "sparse_infill_density": "15%",
                             "enable_support": "0"})
    preview(v, f, f0, "preview.png")
    print(f"paper_stand: status {m.status()}, genus {m.genus()}, volume {m.volume() / 1000:.1f} cm3, "
          f"size {np.round(size, 1)} mm (standing)")
