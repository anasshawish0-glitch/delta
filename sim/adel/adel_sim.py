"""Adel (wyvern-like Souls beast) in MuJoCo: stands on two legs, the chin and the tail tip, and walks
with a scripted gait. Shows the contacts, the forces on the floor and the centre of mass, and how hard
each of the 15 servos (STS3215, 2.8 N*m max) is working.

    pip install mujoco matplotlib

    python adel_sim.py                 walk, in the MuJoCo viewer (drag with Ctrl + right mouse to push it)
    python adel_sim.py --stand         just stand
    python adel_sim.py --random        new random world every run: weight, floor grip, weaker servos, pushes
    python adel_sim.py --test          no window: walk 20 s and print how far it got and the servo loads
    python adel_sim.py --video a.mp4   no window: render a video of the physics shapes (needs ffmpeg)
    python adel_sim.py --pretty a.mp4  no window: render it with its skin: rears up, roars, walks (needs ffmpeg)
    python adel_sim.py --show          no window: the rear-up show in 10 random worlds
    the hip pitch servos are STS3250 (the rest STS3215); --sts3250 none / hips_knees changes that
    add --turn 0.35 (left) or --turn -0.35 (right) to any of these: it turns while walking (hip yaw servos)
    add --gear 2 to any of these: a 1:2 gear after each hip pitch servo (2x torque, half the speed)
    python adel_sim.py --search        no window: try many gait settings and print the best ones
"""
import argparse
import math
import os
import time

import numpy as np
import mujoco

HERE = os.path.dirname(os.path.abspath(__file__))
XML = os.path.join(HERE, "adel.xml")
MAX_TORQUE = 2.8   # N*m, STS3215 at 12 V (about 2.9 stall), the actuators are capped here
STS3250 = 4.9      # N*m, Feetech STS3250 at 12 V (about 50 kg*cm), same size and bus as the STS3215
STRONG = {"hip_pitch_l": STS3250, "hip_pitch_r": STS3250}   # servos that are STS3250: name -> cap (N*m)
NO_LOAD_SPEED = 6.0  # rad/s, about 0.17 s per 60 deg: a servo has less torque the faster it turns
GEAR = {}          # extra gearing after the servo: name -> ratio (2 = twice the torque, half the speed); --gear
STRONG_SETS = {"none": [], "hips": ["hip_pitch_l", "hip_pitch_r"],
               "hips_knees": ["hip_pitch_l", "hip_pitch_r", "knee_l", "knee_r"]}

# standing pose (rad): legs bent, neck down so the jaw rests on the floor, tail down to the floor
STAND = dict(hip_pitch=-0.7, knee=1.4, neck_pitch=0.5, neck2_pitch=-0.5, tail_pitch=-0.9, jaw=0.0)

# gait settings; --search tunes these
GAIT = dict(
    period=1.8,      # s per full cycle (left step + right step)
    stride=0.45,     # rad hip swing forward/back
    lift=0.3,        # rad extra knee bend while a foot is in the air
    shift=0.3,       # rad hip roll that moves the body over the standing foot
    tail_sway=0.3,   # rad tail yaw that helps move the weight over the standing foot
    waist_sway=0.3,  # rad waist yaw (the heavy side-to-side sway)
    head_lift=0.5,   # rad neck lift while the body is pushed forward (unloads the chin)
    turn=0.0,        # rad hip yaw per step (needs the hip yaw servos): + turns left, - right
)


def stand_targets():
    t = {}
    for s in "lr":
        t[f"hip_pitch_{s}"] = STAND["hip_pitch"]
        t[f"knee_{s}"] = STAND["knee"]
        t[f"ankle_{s}"] = -(STAND["hip_pitch"] + STAND["knee"])
    t["neck_pitch"] = STAND["neck_pitch"]
    t["neck2_pitch"] = STAND["neck2_pitch"]
    t["tail_pitch"] = STAND["tail_pitch"]
    t["jaw"] = STAND["jaw"]
    return t


def gait_targets(t, g, ramp=1.0):
    """Servo targets at time t. ramp 0..1 fades the gait in from the standing pose."""
    phi = 2 * math.pi * t / g["period"]
    s, c = math.sin(phi), math.cos(phi)
    swing = {"l": max(0.0, s), "r": max(0.0, -s)}   # the left foot is up for the first half
    hip = {"l": STAND["hip_pitch"] + ramp * g["stride"] * c,   # forward while swinging, back while pushing
           "r": STAND["hip_pitch"] - ramp * g["stride"] * c}
    out = stand_targets()
    for side in "lr":
        knee = STAND["knee"] + ramp * g["lift"] * swing[side]
        out[f"hip_pitch_{side}"] = hip[side]
        out[f"knee_{side}"] = knee
        out[f"ankle_{side}"] = -(hip[side] + knee)            # keep the sole level with the body
        out[f"hip_roll_{side}"] = ramp * g["shift"] * s        # body over the foot that stays down
    # turning: each foot lands turned and twists back while it pushes, so the body turns
    out["hip_yaw_l"] = -ramp * g.get("turn", 0.0) * c
    out["hip_yaw_r"] = ramp * g.get("turn", 0.0) * c
    out["tail_yaw"] = ramp * g["tail_sway"] * s
    out["waist_yaw"] = -ramp * g["waist_sway"] * s
    out["neck_pitch"] = STAND["neck_pitch"] - ramp * g["head_lift"] * (0.5 - 0.5 * math.cos(2 * phi))
    out["jaw"] = 0.0
    return out


class Sim:
    def __init__(self, randomize=False, seed=None):
        self.m = mujoco.MjModel.from_xml_path(XML)
        for n, cap in STRONG.items():                 # stronger servos: same stiffness, higher cap
            self.m.actuator(n).forcerange[:] = (-cap, cap)
        self.ratio = np.ones(self.m.nu)
        for n, r in GEAR.items():                     # gears: r x the torque at the joint, 1/r the speed
            a = self.m.actuator(n)
            a.forcerange[:] *= r
            a.gainprm[0] *= r
            a.biasprm[1] *= r
            a.biasprm[2] *= r
            self.ratio[a.id] = r
        self.rng = np.random.default_rng(seed)
        self.pushes = []
        if randomize:
            self.randomize()
        self.d = mujoco.MjData(self.m)
        self.names = [self.m.actuator(i).name for i in range(self.m.nu)]
        self.cap = self.m.actuator_forcerange[:, 1].copy()        # full torque, after gears and randomizing
        self.dof = np.array([self.m.jnt_dofadr[self.m.actuator(i).trnid[0]] for i in range(self.m.nu)])
        self.jaw = None
        self.pose = None          # the show sets whole-body targets by itself (rear-up)
        self.walk_start = 1.0     # s, when the gait starts
        self.reset()

    def randomize(self):
        """A different world each run, so a gait that only works by luck shows it."""
        m, r = self.m, self.rng
        m.body_mass[:] *= r.uniform(0.85, 1.2, m.nbody)                      # parts heavier or lighter
        m.geom_friction[:, 0] *= r.uniform(0.6, 1.3)                         # floor grip
        k = r.uniform(0.75, 1.0)                                             # weaker servos (low battery)
        m.actuator_forcerange[:] *= k
        m.actuator_gainprm[:, 0] *= k
        m.actuator_biasprm[:, 1] *= k
        self.pushes = [(t, r.uniform(-8, 8, 2)) for t in sorted(r.uniform(3, 18, 3))]   # N, 0.1 s each
        self.info = f"mass x~{m.body_mass.sum():.2f} kg, grip x{m.geom_friction[0, 0]:.2f}, servos {k * 100:.0f}%"

    def reset(self):
        mujoco.mj_resetData(self.m, self.d)
        for i, n in enumerate(self.names):
            j = self.m.actuator(i).trnid[0]
            v = stand_targets().get(n, 0.0)
            self.d.qpos[self.m.jnt_qposadr[j]] = v
            self.d.ctrl[i] = v
        mujoco.mj_forward(self.m, self.d)
        self.max_load = np.zeros(self.m.nu)

    def set_targets(self, tg):
        for i, n in enumerate(self.names):
            self.d.ctrl[i] = tg.get(n, 0.0)

    def step(self, walk=True, g=GAIT):
        t = self.d.time
        w0 = self.walk_start
        if self.pose is not None:
            self.set_targets(self.pose)
        elif walk and t > w0:
            self.set_targets(gait_targets(t - w0, g, ramp=min(1.0, (t - w0) / 2.0)))
        else:
            self.set_targets(stand_targets())
        if self.jaw is not None:                      # the show sets the jaw by itself
            self.d.ctrl[self.names.index("jaw")] = self.jaw
        hips = self.m.body("hips").id
        self.d.xfrc_applied[hips, :] = 0
        for (tp, f) in self.pushes:
            if tp <= t < tp + 0.1:
                self.d.xfrc_applied[hips, 0:2] = f
        # torque-speed curve: turning at the no-load speed leaves no torque in that direction
        v = self.d.qvel[self.dof] * self.ratio / NO_LOAD_SPEED
        self.m.actuator_forcerange[:, 1] = self.cap * np.clip(1 - v, 0.0, 1.0)
        self.m.actuator_forcerange[:, 0] = -self.cap * np.clip(1 + v, 0.0, 1.0)
        mujoco.mj_step(self.m, self.d)
        self.max_load = np.maximum(self.max_load, np.abs(self.d.actuator_force))

    def fallen(self):
        hips = self.m.body("hips").id
        return self.d.xmat[hips][8] < 0.6 or self.d.xpos[hips][2] < 0.06

    def contacts(self):
        """vertical load on each ground contact (N)"""
        f = np.zeros(6)
        loads = {}
        for k in range(self.d.ncon):
            c = self.d.contact[k]
            mujoco.mj_contactForce(self.m, self.d, k, f)
            names = [self.m.geom(c.geom1).name, self.m.geom(c.geom2).name]
            if "floor" not in names:
                continue
            nm = names[1] if names[0] == "floor" else names[0]
            loads[nm or "leg"] = loads.get(nm or "leg", 0.0) + abs(f[0])
        return loads


def run_test(seconds=20.0, g=GAIT, randomize=False, seed=None, quiet=False):
    sim = Sim(randomize, seed)
    x0 = sim.d.xpos[sim.m.body("hips").id].copy()
    load_sum, n = {}, 0
    fell_at = None
    while sim.d.time < seconds:
        sim.step(True, g)
        if sim.d.time > 3 and int(sim.d.time / sim.m.opt.timestep) % 50 == 0:
            for k, v in sim.contacts().items():
                load_sum[k] = load_sum.get(k, 0.0) + v
            n += 1
        if fell_at is None and sim.fallen():
            fell_at = sim.d.time
            break
    p = sim.d.xpos[sim.m.body("hips").id]
    res = dict(forward=float(p[0] - x0[0]), sideways=float(p[1] - x0[1]), fell_at=fell_at,
               load=dict(zip(sim.names, sim.max_load)), contacts={k: v / max(n, 1) for k, v in load_sum.items()})
    if not quiet:
        if randomize:
            print("random world:", sim.info)
        print(f"walked {res['forward'] * 100:.1f} cm forward, {res['sideways'] * 100:+.1f} cm sideways in {sim.d.time:.1f} s"
              + (f"  -- FELL at {fell_at:.1f} s" if fell_at else "  -- stayed up"))
        print("average load on the floor (N):", {k: round(v, 1) for k, v in sorted(res["contacts"].items())},
              f" weight {sim.m.body_mass.sum() * 9.81:.1f} N")
        print("servo peak torque (N*m) and % of 2.8:")
        for k, v in res["load"].items():
            cap = STRONG.get(k, MAX_TORQUE) * GEAR.get(k, 1.0)
            bar = "#" * int(20 * min(1, v / cap))
            print(f"  {k:12s} {v:4.2f}  {100 * v / cap:5.1f}% of {cap}  {bar}")
    return res


def search():
    best = []
    keys = ("period", "stride", "lift", "shift", "tail_sway", "head_lift")
    grid = dict(period=[1.6, 2.4, 3.2], stride=[0.2, 0.35, 0.5], lift=[0.4, 0.7], shift=[0.0, 0.12, 0.25],
                tail_sway=[0.0, 0.3], head_lift=[0.0, 0.15, 0.3])
    import itertools
    combos = list(itertools.product(*[grid[k] for k in keys]))
    print(f"trying {len(combos)} gaits ...")
    for vals in combos:
        g = dict(GAIT, **dict(zip(keys, vals)))
        r = run_test(15.0, g, quiet=True)
        if r["fell_at"] is None:
            best.append((r["forward"] - 0.5 * abs(r["sideways"]), r, g))
    best.sort(key=lambda x: -x[0])
    for sc, r, g in best[:8]:
        print(f"{r['forward'] * 100:6.1f} cm fwd {r['sideways'] * 100:+6.1f} cm side | "
              + " ".join(f"{k}={g[k]}" for k in keys))
    return best


def video(path, seconds=16.0, randomize=False, seed=None, w=960, h=540, fps=30):
    import subprocess
    sim = Sim(randomize, seed)
    m, d = sim.m, sim.d
    r = mujoco.Renderer(m, h, w)
    opt = mujoco.MjvOption()
    opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTPOINT] = True
    opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTFORCE] = True
    opt.flags[mujoco.mjtVisFlag.mjVIS_COM] = True
    m.vis.scale.contactwidth, m.vis.scale.contactheight, m.vis.scale.forcewidth = 0.05, 0.01, 0.02
    m.vis.map.force = 0.004
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
    cam.trackbodyid = m.body("hips").id
    cam.distance, cam.elevation, cam.azimuth = 0.85, -12, 90
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(fps), "-i", "-", "-pix_fmt", "yuv420p", "-vcodec", "libx264", path],
                            stdin=subprocess.PIPE)
    every = int(round(1.0 / (fps * m.opt.timestep)))
    k = 0
    while d.time < seconds:
        sim.step(True)
        if k % every == 0:
            r.update_scene(d, cam, opt)
            proc.stdin.write(r.render().tobytes())
        k += 1
    proc.stdin.close()
    proc.wait()


# rear-up: feet forward under the body, tail pressed down, then the neck lifts the head off the floor.
# It then stands on 3 points (2 feet + tail), like the Gaping Jaw before it roars.
REAR_LEGS = dict(hip_pitch=-1.6, knee=1.0, tail_pitch=-1.4)
REAR_HEAD = dict(neck_pitch=-0.9, neck2_pitch=-1.1)


def rear_targets(legs, head):
    """legs, head: 0..1 how far into the rear-up"""
    t = stand_targets()
    for s in "lr":
        hp = STAND["hip_pitch"] + legs * (REAR_LEGS["hip_pitch"] - STAND["hip_pitch"])
        kn = STAND["knee"] + legs * (REAR_LEGS["knee"] - STAND["knee"])
        t[f"hip_pitch_{s}"], t[f"knee_{s}"], t[f"ankle_{s}"] = hp, kn, -(hp + kn)
    t["tail_pitch"] = STAND["tail_pitch"] + legs * (REAR_LEGS["tail_pitch"] - STAND["tail_pitch"])
    for k, v in REAR_HEAD.items():
        t[k] = STAND[k] + head * (v - STAND[k])
    return t


def ease(t, a, b):
    """0 before a, 1 after b, smooth in between"""
    x = min(1.0, max(0.0, (t - a) / (b - a)))
    return 0.5 - 0.5 * math.cos(math.pi * x)


# the show: (start, end) of each part, seconds
SHOW = dict(legs_in=(1.0, 2.5), head_up=(2.5, 4.0), roar=(4.2, 6.6), head_down=(6.8, 8.3), legs_out=(8.3, 9.8),
            walk=10.0, gape2=(15.0, 16.8), end=20.0)


def show(t):
    """(whole-body targets or None to walk, jaw target)"""
    S = SHOW
    jaw = 0.0
    for (a, b), top in ((S["roar"], 1.15), (S["gape2"], 0.85)):
        if a <= t <= b:
            x = (t - a) / (b - a)
            jaw = top * math.sin(math.pi * min(1.0, x * 1.4)) if x < 0.72 else top * (1 - (x - 0.72) / 0.28)
    if t >= S["walk"]:
        return None, jaw
    legs = ease(t, *S["legs_in"]) * (1 - ease(t, *S["legs_out"]))
    head = ease(t, *S["head_up"]) * (1 - ease(t, *S["head_down"]))
    return rear_targets(legs, head), jaw


def run_show(randomize=False, seed=None):
    """the whole show without a camera: does it stay up?"""
    sim = Sim(randomize, seed)
    sim.walk_start = SHOW["walk"]
    start = None
    while sim.d.time < SHOW["end"]:
        sim.pose, sim.jaw = show(sim.d.time)
        if start is None and sim.d.time >= SHOW["walk"]:
            start = sim.d.xpos[sim.m.body("hips").id].copy()
        sim.step(True)
        if sim.fallen():
            return sim, sim.d.time, 0.0
    end = sim.d.xpos[sim.m.body("hips").id]
    return sim, None, float(np.hypot(*(end - start)[:2]))


def pretty_video(path, w=1280, h=720, fps=30):
    """the skin only (physics shapes hidden): rears up on legs + tail, roars, comes down, walks, gapes again"""
    import subprocess
    sim = Sim()
    sim.walk_start = SHOW["walk"]
    m, d = sim.m, sim.d
    r = mujoco.Renderer(m, h, w)
    opt = mujoco.MjvOption()
    opt.geomgroup[0] = 0          # hide the physics shapes, keep the skin (1) and the floor (2)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(fps), "-i", "-", "-pix_fmt", "yuv420p", "-vcodec", "libx264", path],
                            stdin=subprocess.PIPE)
    every = int(round(1.0 / (fps * m.opt.timestep)))
    k = 0
    while d.time < SHOW["end"]:
        sim.pose, sim.jaw = show(d.time)
        sim.step(True)
        if k % every == 0:
            t = d.time
            if SHOW["roar"][0] - 0.3 <= t <= SHOW["roar"][1] + 0.2:        # face close-up while it roars
                cam.trackbodyid, cam.distance, cam.elevation, cam.azimuth = m.body("head").id, 0.6, -10, 145
            elif t < SHOW["walk"]:                                          # side view: the 3-point stand
                cam.trackbodyid, cam.distance, cam.elevation, cam.azimuth = m.body("chest").id, 0.85, -6, 80 - 3 * t
            elif SHOW["gape2"][0] <= t <= SHOW["gape2"][1]:
                cam.trackbodyid, cam.distance, cam.elevation, cam.azimuth = m.body("head").id, 0.45, -6, 75
            else:
                cam.trackbodyid = m.body("chest").id
                cam.distance, cam.elevation, cam.azimuth = 0.8, -12, 20 + 8 * (t - SHOW["walk"])
            r.update_scene(d, cam, opt)
            proc.stdin.write(r.render().tobytes())
        k += 1
    proc.stdin.close()
    proc.wait()
    if sim.fallen():
        print("fell during the show")


def viewer(walk=True, randomize=False):
    import mujoco.viewer
    sim = Sim(randomize)
    if randomize:
        print("random world:", sim.info)
    with mujoco.viewer.launch_passive(sim.m, sim.d) as v:
        v.opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTPOINT] = True
        v.opt.flags[mujoco.mjtVisFlag.mjVIS_CONTACTFORCE] = True
        v.opt.flags[mujoco.mjtVisFlag.mjVIS_COM] = True
        v.cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
        v.cam.trackbodyid = sim.m.body("hips").id
        v.cam.distance = 0.9
        last = time.time()
        while v.is_running():
            now = time.time()
            for _ in range(int(min(0.05, now - last) / sim.m.opt.timestep)):
                sim.step(walk)
            last = now
            v.sync()
            if sim.fallen():
                print(f"fell at {sim.d.time:.1f} s")
                time.sleep(1.0)
                sim.reset()
            time.sleep(0.005)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--stand", action="store_true")
    ap.add_argument("--random", action="store_true")
    ap.add_argument("--test", action="store_true")
    ap.add_argument("--search", action="store_true")
    ap.add_argument("--video")
    ap.add_argument("--pretty")
    ap.add_argument("--show", action="store_true")
    ap.add_argument("--sts3250", choices=list(STRONG_SETS), help="which servos are the stronger STS3250 (default: hips)")
    ap.add_argument("--gear", type=float, help="gear ratio after the hip pitch servos, e.g. 1.5 or 2")
    ap.add_argument("--turn", type=float, help="turn while walking, rad of hip yaw per step (e.g. 0.35 left, -0.35 right)")
    ap.add_argument("--seed", type=int)
    a = ap.parse_args()
    if a.sts3250:
        STRONG.clear()
        STRONG.update({n: STS3250 for n in STRONG_SETS[a.sts3250]})
    if a.turn:
        GAIT["turn"] = a.turn
    if a.gear:
        GEAR.update({n: a.gear for n in STRONG_SETS["hips"]})
    if a.search:
        search()
    elif a.test:
        run_test(randomize=a.random, seed=a.seed)
    elif a.show:
        ok = 0
        for seed in range(1, 11):
            _, fell, dist = run_show(True, seed)
            ok += fell is None
            print(f"world {seed}: " + (f"fell at {fell:.1f} s" if fell else f"stayed up, walked {dist * 100:.0f} cm"))
        print(f"stayed up in {ok} of 10")
    elif a.pretty:
        pretty_video(a.pretty)
    elif a.video:
        video(a.video, randomize=a.random, seed=a.seed)
    else:
        viewer(walk=not a.stand, randomize=a.random)
