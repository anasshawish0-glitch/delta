"""Writes adel.xml: the Adel-like wyvern (Gaping Jaw) for MuJoCo.

    python build_adel.py

Physics: hips + chest on a waist joint, two legs (hip roll, hip pitch, knee, ankle), a two-joint neck,
a head that is one big mouth split down the middle (left and right halves that open sideways), a tail of
6 vertebrae (2 servos at the root, passive springs after), folded bat wings driven together by one servo.
15 servos, STS3215 at 12 V (capped at 2.8 N*m), 55 g each, counted in the body they sit in.

Skin: drawn only (no mass, no collisions, group 1): lumpy bone-coloured jaws with irregular teeth,
glowing eyes, purple crystals and cracks, folded bat wings with a hooked claw, thick legs and claws.
"""
import math
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
rnd = random.Random(7)   # the lumps and teeth are random but the same every build

DARK = "0.13 0.12 0.14 1"
HIDE = "0.18 0.15 0.19 0.97"
JAWC = "0.6 0.5 0.47 1"
LUMP = "0.74 0.63 0.57 1"
BONE = "0.86 0.8 0.7 1"
FLESH = "0.5 0.12 0.13 1"

out = []


def w(line, ind):
    out.append(" " * ind + line)


def f(*v):
    return " ".join(f"{x:.4f}".rstrip("0").rstrip(".") if isinstance(x, float) else str(x) for x in v)


def skin(ind, typ, pos=None, size=None, fromto=None, cls="skin", euler=None, rgba=None):
    a = [f'class="{cls}"', f'type="{typ}"']
    if fromto:
        a.append(f'fromto="{f(*fromto)}"')
    if pos:
        a.append(f'pos="{f(*pos)}"')
    if size:
        a.append(f'size="{f(*size)}"')
    if euler:
        a.append(f'euler="{f(*euler)}"')
    if rgba:
        a.append(f'rgba="{rgba}"')
    w(f"<geom {' '.join(a)}/>", ind)


def crystals(ind, x, y, z, n=3, size=0.024, lean=-0.5):
    for i in range(n):
        a = rnd.uniform(-0.5, 0.5)
        skin(ind, "box", pos=(x + rnd.uniform(-0.01, 0.01), y + rnd.uniform(-0.01, 0.01), z + size * 0.7),
             size=(0.0035, 0.0035, size * rnd.uniform(0.7, 1.2)), euler=(a, lean + rnd.uniform(-0.3, 0.3), 0), cls="crystal")


def crack(ind, p0, p1):
    skin(ind, "capsule", fromto=(*p0, *p1), size=(0.0018,), cls="crack")


def lumps(ind, c, r, upper, n, lo=0.006, hi=0.013):
    """bony lumps on the outer half of an ellipsoid (centre c, radii r)"""
    for _ in range(n):
        th = rnd.uniform(-1.3, 1.3)
        ph = rnd.uniform(0.15, 1.35) * (1 if upper else -1)
        x = c[0] + r[0] * math.cos(ph) * math.cos(th)
        y = c[1] + r[1] * math.cos(ph) * math.sin(th)
        z = c[2] + r[2] * math.sin(ph)
        skin(ind, "sphere", pos=(x, y, z), size=(rnd.uniform(lo, hi),), cls="lump")


def teeth(ind, c, ax, by, z0, down, n, inner=False):
    """irregular teeth along the rim of the mouth (an ellipse round c), pointing down or up"""
    for i in range(n):
        t = -1.35 + 2.7 * i / (n - 1) + rnd.uniform(-0.05, 0.05)
        k = 0.8 if inner else 0.95
        x, y = c + ax * k * math.cos(t), by * k * math.sin(t)
        L = rnd.uniform(0.016, 0.03) * (0.7 if inner else 1)
        tilt_x, tilt_y = rnd.uniform(-0.006, 0.006), rnd.uniform(-0.005, 0.005) - 0.004 * math.copysign(1, y)
        z1 = z0 - L if down else z0 + L
        skin(ind, "capsule", fromto=(x, y, z0, x + tilt_x, y + tilt_y, z1), size=(rnd.uniform(0.0028, 0.0045),), cls="bone")


def tail(ind, n=6, length=0.33, stiff=1.5, mass=0.2):
    seg = length / n
    radii = [0.018 - 0.01 * i / (n - 1) for i in range(n)]
    masses = [mass * r / sum(radii) for r in radii]
    w("<!-- tail: 6 vertebrae; two servos at the root aim it, the other joints are passive springs", ind)
    w("     (printed TPU spine or vertebrae on an elastic cord), so it bends and drags like a real tail -->", ind)
    w('<body name="tail" pos="-0.045 0 0">', ind)
    w('  <joint name="tail_yaw" axis="0 0 1" range="-0.7 0.7"/>', ind)
    w('  <joint name="tail_pitch" axis="0 1 0" range="-1.4 0.5"/>', ind)
    for i in range(n):
        p = ind + 2 + 2 * i
        if i:
            w(f'<body name="tail{i + 1}" pos="{-seg:.4f} 0 0">', p - 2)
            w(f'<joint name="vert_pitch{i + 1}" axis="0 1 0" range="-0.6 0.6" stiffness="{stiff}" damping="0.05"/>', p)
            w(f'<joint name="vert_yaw{i + 1}" axis="0 0 1" range="-0.6 0.6" stiffness="{stiff}" damping="0.05"/>', p)
        name = "tail" if i == 0 else ("tail_tip" if i == n - 1 else f"tail{i + 1}")
        r = radii[i]
        w(f'<geom name="{name}" class="skid" type="capsule" fromto="0 0 0 {-seg:.4f} 0 0" size="{r:.4f}" mass="{masses[i]:.4f}"/>', p)
        skin(p, "capsule", fromto=(0, 0, 0, -seg, 0, 0), size=(r * 1.25,))
        skin(p, "capsule", fromto=(-seg / 2, 0, r, -seg / 2 - 0.012, 0, r + 0.02), size=(max(0.003, r * 0.3),), cls="bone")
        if i < 3:
            crystals(p, -seg / 2, 0, r, n=2, size=0.014)
    for i in reversed(range(n)):
        w("</body>", ind + 2 * i)


def wing(ind, side):
    s = 1 if side == "l" else -1
    w(f'<body name="wing_{side}" pos="0.04 {0.03 * s} 0.04">', ind)
    w(f'  <joint name="wing_{side}" axis="1 0 0" range="{-1.0 if s > 0 else -0.2} {0.2 if s > 0 else 1.0}"/>', ind)
    w(f'  <geom class="show" type="box" pos="-0.04 {0.012 * s} 0.03" size="0.07 0.004 0.04" euler="{0.4 * s} 0 0" mass="0.085"/>', ind)
    p = ind + 2
    wrist = (-0.03, 0.035 * s, 0.09)
    skin(p, "capsule", fromto=(0, 0, 0, *wrist), size=(0.009,))                                  # arm
    tips = [(-0.21, 0.05 * s, 0.13), (-0.24, 0.055 * s, 0.06), (-0.18, 0.05 * s, 0.0)]
    for t in tips:                                                                               # finger bones
        skin(p, "capsule", fromto=(*wrist, *t), size=(0.0045,), rgba="0.3 0.27 0.3 1")
    for a, b in ((wrist, tips[0]), (tips[0], tips[1]), (tips[1], tips[2])):                    # membrane
        mx, my, mz = [(a[i] + b[i]) / 2 * 0.6 + wrist[i] * 0.4 for i in range(3)]
        skin(p, "ellipsoid", pos=(mx - 0.01, my, mz), size=(0.085, 0.004, 0.045), euler=(0.5 * s, 0, math.atan2(b[2] - a[2], -(b[0] - a[0])) * 0.3), rgba=HIDE)
    hook = (wrist[0] + 0.035, wrist[1], wrist[2] + 0.03)                                         # hooked wing claw
    skin(p, "capsule", fromto=(*wrist, *hook), size=(0.006,), cls="bone")
    skin(p, "capsule", fromto=(*hook, hook[0] + 0.018, hook[1], hook[2] - 0.022), size=(0.0045,), cls="bone")
    w("</body>", ind)


HIP_YAW = True   # a 5th servo per leg (like Open Duck Mini) that turns the leg about the vertical axis
YAW_DROP = 0.015 # m the yaw servo lowers the leg (it sits partly inside the hips)
THIGH = 0.055    # m thigh length (shorter, so the whole leg stays as long as with 4 servos)


def leg(ind, side):
    s = 1 if side == "l" else -1
    if HIP_YAW:   # the yaw servo hangs under the hips and carries the rest of the leg
        w(f'<body name="hipyaw_{side}" pos="0.01 {0.055 * s} -0.02">', ind)
        w(f'  <joint name="hip_yaw_{side}" axis="0 0 1" range="-0.6 0.6"/>', ind)
        w('  <geom type="box" pos="0 0 -0.012" size="0.02 0.018 0.013" mass="0.055"/>', ind)
        skin(ind + 2, "ellipsoid", pos=(0, 0, -0.012), size=(0.032, 0.03, 0.022))
        ind += 2
        w(f'<body name="thigh_{side}" pos="0 0 {-YAW_DROP:g}">', ind)
    else:
        w(f'<body name="thigh_{side}" pos="0.01 {0.055 * s} -0.02">', ind)
    w(f'  <joint name="hip_roll_{side}" axis="1 0 0" range="-0.5 0.5"/>', ind)
    w(f'  <joint name="hip_pitch_{side}" axis="0 1 0" range="-1.6 0.8"/>', ind)
    w(f'  <geom type="capsule" fromto="0 0 0 0 0 {-THIGH:g}" size="0.018" mass="0.13"/>', ind)
    skin(ind + 2, "ellipsoid", pos=(0.004, 0.004 * s, -0.03), size=(0.04, 0.036, 0.052))
    crack(ind + 2, (0.03, 0.03 * s, -0.01), (0.02, 0.035 * s, -0.045))
    w(f'  <body name="shin_{side}" pos="0 0 {-THIGH:g}">', ind)
    w(f'    <joint name="knee_{side}" axis="0 1 0" range="-0.1 2.2"/>', ind)
    w('    <geom type="capsule" fromto="0 0 0 0 0 -0.07" size="0.015" mass="0.075"/>', ind)
    skin(ind + 4, "ellipsoid", pos=(0, 0, -0.035), size=(0.03, 0.028, 0.046))
    w(f'    <body name="foot_{side}" pos="0 0 -0.07">', ind)
    w(f'      <joint name="ankle_{side}" axis="0 1 0" range="-1.4 1.0"/>', ind)
    w(f'      <geom name="foot_{side}" type="box" pos="0.012 0 -0.008" size="0.038 0.026 0.007" mass="0.07"/>', ind)
    skin(ind + 6, "ellipsoid", pos=(0.01, 0, -0.005), size=(0.045, 0.034, 0.013))
    for y in (0.02, 0, -0.02):
        skin(ind + 6, "capsule", fromto=(0.04, y, -0.006, 0.075, y * 1.2, -0.015), size=(0.006,), cls="bone")
    skin(ind + 6, "capsule", fromto=(-0.03, 0, -0.006, -0.05, 0, -0.014), size=(0.005,), cls="bone")
    w("    </body>", ind)
    w("  </body>", ind)
    w("</body>", ind)
    if HIP_YAW:
        w("</body>", ind - 2)


def half(ind, side):
    """one half of the mouth (side 1 = left, -1 = right). It is drawn like an upper jaw and turned 90 deg
    about the snout, so the mouth splits down the middle and the two halves open sideways"""
    name, rng = ("jaw", "-0.05 1.2") if side > 0 else ("jaw_r", "-1.2 0.05")
    w(f'<body name="{name}" pos="0 {0.002 * side:g} 0">', ind)
    q = ind + 2
    w(f'<joint name="{name}" axis="0 0 1" range="{rng}"/>', q)
    w(f'<frame euler="{-90 * side} 0 0">', q)
    r = q + 2
    w(f'<geom name="{name}" class="skid" type="box" pos="0.1 0 0.025" size="0.1 0.05 0.025" mass="0.115"/>', r)
    c, rad = (0.1, 0, 0.012), (0.112, 0.052, 0.045)
    skin(r, "ellipsoid", pos=c, size=rad, rgba=JAWC)
    skin(r, "ellipsoid", pos=(0.1, 0, -0.02), size=(0.098, 0.045, 0.012), cls="flesh")          # inside of the mouth
    lumps(r, c, rad, True, 42)
    teeth(r, 0.1, 0.11, 0.05, -0.008, True, 14)
    teeth(r, 0.1, 0.11, 0.05, -0.014, True, 8, inner=True)
    w("</frame>", q)
    w("</body>", ind)


def head(ind):
    w("<!-- head: the Gaping Jaw. The whole head is a mouth split down the middle into a left and a right", ind)
    w("     half, hinged at the back, that open sideways; the head is tilted up a little and rests on both halves -->", ind)
    w('<body name="head" pos="0.06 0 0" euler="0 -0.2 0">', ind)
    p = ind + 2
    skin(p, "ellipsoid", pos=(0.02, 0, 0.02), size=(0.05, 0.05, 0.045))                        # back of the head
    for s in (1, -1):
        skin(p, "sphere", pos=(0.035, 0.045 * s, 0.05), size=(0.007,), cls="eye")
        skin(p, "capsule", fromto=(0.02, 0.035 * s, 0.055, -0.05, 0.055 * s, 0.09), size=(0.007,), cls="bone")   # horns
    crystals(p, 0.0, 0, 0.06, n=4, size=0.03)
    half(p, 1)
    half(p, -1)
    w("</body>", ind)


def build(path=None):
    out.clear()
    out.append('''<!-- Generated by build_adel.py: edit that, not this file.
  Adel-like wyvern (Gaping Jaw), about 72 cm from snout to tail tip and 2.3 kg. It stands on two legs,
  the two halves of the mouth and the tail tip. 15 servos (STS3215, 12 V, capped at 2.8 N*m).
  Frame: x forward, y left, z up. Positive pitch about y turns a link that points down toward the back,
  and a link that points forward toward the ground. -->
<mujoco model="adel">
  <compiler angle="radian" autolimits="true"/>
  <option timestep="0.002" integrator="implicitfast"/>

  <default>
    <joint damping="0.6" armature="0.005" frictionloss="0.03"/>
    <geom contype="2" conaffinity="1" friction="1.0 0.02 0.002" rgba="0.45 0.4 0.48 1"/>   <!-- robot parts touch the floor, not each other -->
    <position kp="18" kv="0.4" forcerange="-2.8 2.8" ctrlrange="-3 3"/>
    <default class="skid">   <!-- mouth halves and tail: smooth printed skids that slide on the floor -->
      <geom friction="0.35 0.02 0.002" rgba="0.75 0.35 0.2 1"/>
    </default>
    <default class="show">   <!-- the wings' physics shape: mass only, no collisions -->
      <geom contype="0" conaffinity="0" rgba="0.33 0.30 0.36 0.85"/>
    </default>
    <default class="skin">   <!-- the look only: no mass, no collisions, drawn in group 1 -->
      <geom contype="0" conaffinity="0" density="0" group="1" rgba="''' + DARK + '''"/>
      <default class="bone"><geom rgba="''' + BONE + '''"/></default>
      <default class="lump"><geom rgba="''' + LUMP + '''"/></default>
      <default class="flesh"><geom rgba="''' + FLESH + '''"/></default>
      <default class="eye"><geom material="glow_red"/></default>
      <default class="crystal"><geom material="glow_purple"/></default>
      <default class="crack"><geom material="glow_purple"/></default>
    </default>
  </default>

  <visual>
    <global offwidth="1280" offheight="720"/>
    <headlight ambient="0.5 0.5 0.5" diffuse="0.7 0.7 0.7"/>
  </visual>

  <asset>
    <texture name="grid" type="2d" builtin="checker" rgb1="0.82 0.84 0.88" rgb2="0.74 0.76 0.8" width="512" height="512"/>
    <material name="floor" texture="grid" texrepeat="12 12"/>
    <material name="glow_red" emission="1" rgba="1 0.2 0.25 1"/>
    <material name="glow_purple" emission="0.9" rgba="0.62 0.25 1 1"/>
  </asset>

  <worldbody>
    <light pos="0 0 2" dir="0 0 -1" diffuse="0.6 0.6 0.6"/>
    <geom name="floor" type="plane" size="6 6 0.1" material="floor" contype="1" conaffinity="2" group="2"/>

    <body name="hips" pos="0 0 0.15">
      <freejoint name="root"/>
      <geom name="hips" type="box" size="0.045 0.045 0.03" mass="0.45"/>''')
    skin(6, "ellipsoid", pos=(0, 0, 0.012), size=(0.066, 0.06, 0.05))
    crystals(6, -0.02, 0, 0.05, n=3)
    crack(6, (0.03, 0.05, 0.02), (-0.03, 0.055, 0.0))
    crack(6, (0.03, -0.05, 0.02), (-0.03, -0.055, 0.0))
    w('<body name="chest" pos="0.045 0 0.005">', 6)
    w('  <joint name="waist_yaw" axis="0 0 1" range="-0.5 0.5"/>', 6)
    w('  <geom name="chest" type="box" pos="0.05 0 0" size="0.05 0.048 0.034" mass="0.55"/>', 6)
    skin(8, "ellipsoid", pos=(0.05, 0, 0.014), size=(0.078, 0.066, 0.056))
    crystals(8, 0.03, 0.02, 0.06, n=4, size=0.03)
    crystals(8, 0.07, -0.02, 0.06, n=4, size=0.03)
    crack(8, (0.09, 0.06, 0.0), (0.04, 0.065, 0.03))
    crack(8, (0.09, -0.06, 0.0), (0.04, -0.065, 0.03))
    wing(8, "l")
    wing(8, "r")
    w("<!-- neck: two pitch joints, so it can reach forward to the floor or rear up -->", 8)
    w('<body name="neck" pos="0.1 0 0.012">', 8)
    w('  <joint name="neck_pitch" axis="0 1 0" range="-1.2 1.4"/>', 8)
    w('  <geom name="neck" type="capsule" fromto="0 0 0 0.06 0 0" size="0.022" mass="0.06"/>', 8)
    skin(10, "ellipsoid", pos=(0.03, 0, 0.004), size=(0.045, 0.036, 0.034))
    crystals(10, 0.03, 0, 0.03, n=3, size=0.022)
    w('  <body name="neck2" pos="0.06 0 0">', 8)
    w('    <joint name="neck2_pitch" axis="0 1 0" range="-1.2 1.2"/>', 8)
    w('    <geom name="neck2" type="capsule" fromto="0 0 0 0.06 0 0" size="0.02" mass="0.06"/>', 8)
    skin(12, "ellipsoid", pos=(0.03, 0, 0.003), size=(0.042, 0.033, 0.031))
    crystals(12, 0.03, 0, 0.026, n=3, size=0.02)
    head(12)
    w("  </body>", 8)
    w("</body>", 8)
    w("</body>", 6)
    out.append("")
    tail(6)
    out.append("")
    w("<!-- legs: hip roll, hip pitch, knee, ankle -->", 6)
    leg(6, "l")
    leg(6, "r")
    out.append('''    </body>
  </worldbody>

  <!-- the two wings fold together, on one servo; so do the two halves of the mouth -->
  <equality>
    <joint joint1="wing_r" joint2="wing_l" polycoef="0 -1 0 0 0"/>
    <joint joint1="jaw_r" joint2="jaw" polycoef="0 -1 0 0 0"/>
  </equality>

  <!-- the 15 servos -->
  <actuator>
HIPYAW_l
    <position name="hip_roll_l"  joint="hip_roll_l"/>
    <position name="hip_pitch_l" joint="hip_pitch_l"/>
    <position name="knee_l"      joint="knee_l"/>
    <position name="ankle_l"     joint="ankle_l"/>
HIPYAW_r
    <position name="hip_roll_r"  joint="hip_roll_r"/>
    <position name="hip_pitch_r" joint="hip_pitch_r"/>
    <position name="knee_r"      joint="knee_r"/>
    <position name="ankle_r"     joint="ankle_r"/>
    <position name="neck_pitch"  joint="neck_pitch"/>
    <position name="neck2_pitch" joint="neck2_pitch"/>
    <position name="jaw"         joint="jaw"/>
    <position name="tail_yaw"    joint="tail_yaw"/>
    <position name="tail_pitch"  joint="tail_pitch"/>
    <position name="waist_yaw"   joint="waist_yaw"/>
    <position name="wings"       joint="wing_l"/>
  </actuator>
</mujoco>
''')
    text = "\n".join(out)
    for sd in "lr":
        text = text.replace(f"HIPYAW_{sd}\n", f'    <position name="hip_yaw_{sd}"   joint="hip_yaw_{sd}"/>\n' if HIP_YAW else "")
    n = 17 if HIP_YAW else 15
    text = text.replace("15 servos (STS3215", f"{n} servos (STS3215").replace("<!-- the 15 servos -->", f"<!-- the {n} servos -->")
    with open(path or os.path.join(HERE, "adel.xml"), "w") as fh:
        fh.write(text)


if __name__ == "__main__":
    import sys
    if "--no-hip-yaw" in sys.argv:
        HIP_YAW = False
    build()
    print("wrote adel.xml", "(17 servos, 5 per leg)" if HIP_YAW else "(15 servos, 4 per leg)")
