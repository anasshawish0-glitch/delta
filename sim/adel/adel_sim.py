"""Adel (wyvern-like Souls beast) in MuJoCo: stands on two legs, the chin and the tail tip, and walks
with a scripted gait. Shows the contacts, the forces on the floor and the centre of mass, and how hard
each of the 15 servos (STS3215, 2.8 N*m max) is working.

    pip install mujoco matplotlib

    python adel_sim.py                 walk, in the MuJoCo viewer (drag with Ctrl + right mouse to push it)
    python adel_sim.py --stand         just stand
    python adel_sim.py --random        new random world every run: weight, floor grip, weaker servos, pushes
    python adel_sim.py --test          no window: walk 20 s and print how far it got and the servo loads
    python adel_sim.py --video a.mp4   no window: render a video of the physics shapes (needs ffmpeg)
    python adel_sim.py --pretty a.mp4  no window: render it with its skin, opening its jaw (needs ffmpeg)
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

# standing pose (rad): legs bent, neck down so the jaw rests on the floor, tail down to the floor
STAND = dict(hip_pitch=-0.7, knee=1.4, neck_pitch=0.25, tail_pitch=-0.9, jaw=0.0)

# gait settings; --search tunes these
GAIT = dict(
    period=2.2,      # s per full cycle (left step + right step)
    stride=0.5,      # rad hip swing forward/back
    lift=0.3,        # rad extra knee bend while a foot is in the air
    shift=0.45,      # rad hip roll that moves the body over the standing foot
    tail_sway=0.3,   # rad tail yaw that helps move the weight over the standing foot
    waist_sway=0.3,  # rad waist yaw (the heavy side-to-side sway)
    head_lift=0.5,   # rad neck lift while the body is pushed forward (unloads the chin)
)


def stand_targets():
    t = {}
    for s in "lr":
        t[f"hip_pitch_{s}"] = STAND["hip_pitch"]
        t[f"knee_{s}"] = STAND["knee"]
        t[f"ankle_{s}"] = -(STAND["hip_pitch"] + STAND["knee"])
    t["neck_pitch"] = STAND["neck_pitch"]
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
    out["tail_yaw"] = ramp * g["tail_sway"] * s
    out["waist_yaw"] = -ramp * g["waist_sway"] * s
    out["neck_pitch"] = STAND["neck_pitch"] - ramp * g["head_lift"] * (0.5 - 0.5 * math.cos(2 * phi))
    out["jaw"] = 0.0
    return out


class Sim:
    def __init__(self, randomize=False, seed=None):
        self.m = mujoco.MjModel.from_xml_path(XML)
        self.rng = np.random.default_rng(seed)
        self.pushes = []
        if randomize:
            self.randomize()
        self.d = mujoco.MjData(self.m)
        self.names = [self.m.actuator(i).name for i in range(self.m.nu)]
        self.jaw = None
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
        if walk and t > 1.0:
            self.set_targets(gait_targets(t - 1.0, g, ramp=min(1.0, (t - 1.0) / 2.0)))
        else:
            self.set_targets(stand_targets())
        if self.jaw is not None:                      # the show sets the jaw by itself
            self.d.ctrl[self.names.index("jaw")] = self.jaw
        hips = self.m.body("hips").id
        self.d.xfrc_applied[hips, :] = 0
        for (tp, f) in self.pushes:
            if tp <= t < tp + 0.1:
                self.d.xfrc_applied[hips, 0:2] = f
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
            bar = "#" * int(20 * min(1, v / MAX_TORQUE))
            print(f"  {k:12s} {v:4.2f}  {100 * v / MAX_TORQUE:5.1f}%  {bar}")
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


def gape(t):
    """jaw target for the show: opens wide twice"""
    for a, b in ((1.5, 3.5), (10.0, 11.8)):
        if a <= t <= b:
            x = (t - a) / (b - a)
            return 0.85 * math.sin(math.pi * min(1.0, x * 1.4)) if x < 0.72 else 0.85 * (1 - (x - 0.72) / 0.28)
    return 0.0


def pretty_video(path, seconds=16.0, w=1280, h=720, fps=30):
    """the skin only (physics shapes hidden), slow orbiting camera, jaw opening"""
    import subprocess
    sim = Sim()
    m, d = sim.m, sim.d
    r = mujoco.Renderer(m, h, w)
    opt = mujoco.MjvOption()
    opt.geomgroup[0] = 0          # hide the physics shapes, keep the skin (1) and the floor (2)
    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
    cam.trackbodyid = m.body("chest").id
    proc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}",
                             "-r", str(fps), "-i", "-", "-pix_fmt", "yuv420p", "-vcodec", "libx264", path],
                            stdin=subprocess.PIPE)
    every = int(round(1.0 / (fps * m.opt.timestep)))
    k = 0
    while d.time < seconds:
        sim.jaw = gape(d.time)
        sim.step(d.time > 3.5)
        if k % every == 0:
            if gape(d.time) > 0.05:      # close-up on the face while the jaw is open
                cam.trackbodyid, cam.distance, cam.elevation, cam.azimuth = m.body("head").id, 0.45, -6, 75
            else:
                cam.trackbodyid = m.body("chest").id
                cam.distance, cam.elevation, cam.azimuth = 0.75, -10, 40 + 8 * d.time
            r.update_scene(d, cam, opt)
            proc.stdin.write(r.render().tobytes())
        k += 1
    proc.stdin.close()
    proc.wait()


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
    ap.add_argument("--seed", type=int)
    a = ap.parse_args()
    if a.search:
        search()
    elif a.test:
        run_test(randomize=a.random, seed=a.seed)
    elif a.pretty:
        pretty_video(a.pretty)
    elif a.video:
        video(a.video, randomize=a.random, seed=a.seed)
    else:
        viewer(walk=not a.stand, randomize=a.random)
