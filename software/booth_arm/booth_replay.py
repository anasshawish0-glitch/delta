# Booth loop for two LeRobot recordings (build, then take apart), with a watchdog.
#
#   python booth_replay.py --build build106 --unbuild build108
#   python booth_replay.py --build build106 --unbuild build108 --pause-before 11   (stops holding block 11)
#   ... --start unbuild --pause-in unbuild --pause-before 11   (house already built: take it apart first,
#       stop holding the 11th block it takes away)
# Run from a terminal, Enter pauses it at any moment (otherwise it just goes on). While paused the arrow keys
# (or a / d / w / s) move the gripper: left / right turn the base, up / down raise or lower it the way you
# lowered that block while recording. Enter goes on. The nudge belongs to the block it is carrying (or about
# to pick up), is saved in booth_fixes.json and is used every time that block is put down from then on.
#
# It plays the recordings itself (like lerobot-replay) and compares the arm with what it did while you
# recorded. If a block is missing from the gripper, the arm gets stuck, or the connection drops, it stops at
# once, lets go, folds the arm, beeps, waits one minute so someone can put ALL the blocks back in storage,
# and starts again from the build. Ctrl+C folds the arm and quits. A log goes to booth_log.txt.
#
# Two keys, also on a USB keyboard plugged into the Raspberry Pi when it runs as a service (no screen):
#   Enter = stop where it is / go on.   End = finish this round (house taken apart, blocks back in storage)
#   and stop; End twice (or End while stopped) = stop now. After that Enter starts again from the build.
import argparse, glob, json, os, struct, sys, time
from pathlib import Path
import numpy as np, pyarrow.parquet as pq

LOCAL = Path.home() / ".cache/huggingface/lerobot/local"
LOG = Path(__file__).with_name("booth_log.txt")
SHOW_PAUSE = 30        # s the finished house stays up
REST_PAUSE = 90        # s rest after taking it apart
PROBLEM_WAIT = 60      # s for a person to put the blocks back after a problem
MAX_FAILS = 5          # problems in a row before it waits for Enter
MISS_TOL = 8.0         # gripper units more closed than in the recording = no block in the gripper
SQUEEZE_MIN = 4.0      # recording: commanded this much past where the gripper stopped = it was holding a block
BLOCK_TOL = 25.0       # degrees away from the recording = the arm is stuck
WINDOW = 0.3           # s of timing slack when comparing with the recording
MISS_TIME, BLOCK_TIME = 0.3, 1.0   # how long a difference must last
HOME_SPEED = 15.0      # deg/s when folding after a problem
HEADLESS_WAIT = 300    # s instead of "press Enter" when nobody can type (Raspberry Pi service)
FIXES = Path(__file__).with_name("booth_fixes.json")
NUDGE = 0.5            # degrees per key press (the biggest joint, for up / down)
FIX_JOINT = "shoulder_pan"
GRIP_NUDGE = 2.0       # gripper units (0-100) per o / c key press
LIFT_JOINTS = ("shoulder_lift", "elbow_flex", "wrist_flex")
RAMP_IN, FADE_OUT = 0.5, 1.0   # s: a nudge comes in before the pause point and goes after it lets go

def load_fixes():
    try: return json.loads(FIXES.read_text())
    except (OSError, ValueError): return {}

def save_fix(rec_name, block, offsets, lead):
    """offsets: {joint name: degrees}"""
    fixes = load_fixes()
    fixes.setdefault(rec_name, {})[str(block)] = {"offsets": {k: round(float(v), 2) for k, v in offsets.items() if abs(v) > 1e-6},
                                                  "lead": round(lead, 2)}
    try: FIXES.write_text(json.dumps(fixes, indent=1))
    except OSError as e: log(f"could not save the fix ({e})")

KEYS = None           # set when it runs in a terminal: Enter pauses, arrows nudge

class Keys:
    """single key presses without Enter (Windows console or a Linux terminal)"""
    def __enter__(self):
        if os.name == "nt":
            import msvcrt; self.m = msvcrt
        else:
            import termios, tty
            self.fd = sys.stdin.fileno(); self.old = termios.tcgetattr(self.fd); tty.setcbreak(self.fd)
        return self
    def get(self):
        """'\r', 'up', 'down', 'left', 'right', a letter, or None"""
        if os.name == "nt":
            if not self.m.kbhit(): return None
            k = self.m.getwch()
            if k in ("\x00", "\xe0"):
                return {"H": "up", "P": "down", "K": "left", "M": "right", "O": "end"}.get(self.m.getwch())
        else:
            import select                         # read the terminal directly: arrows come as ESC [ A/B/C/D
            if not select.select([self.fd], [], [], 0)[0]: return None
            b = os.read(self.fd, 8).decode(errors="ignore")
            if not b: return None
            if b[0] == "\x1b":
                seq = b[1:3]
                if len(seq) < 2 and select.select([self.fd], [], [], 0.05)[0]:
                    seq += os.read(self.fd, 8).decode(errors="ignore")
                return {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "OA": "up", "OB": "down",
                        "OC": "right", "OD": "left", "[F": "end", "OF": "end", "[4": "end"}.get(seq[:2])
            k = b[0]
        return "\r" if k in "\r\n" else k.lower()
    def __exit__(self, *a):
        if os.name != "nt":
            import termios; termios.tcsetattr(self.fd, termios.TCSADRAIN, self.old)

class InputKeys:
    """Enter and End from any USB keyboard (/dev/input), for the service that has no terminal.
    Only those two keys count, so typing elsewhere does nothing else. Keyboards can be plugged in any time."""
    CODES = {28: "\r", 96: "\r", 107: "end"}            # Enter, keypad Enter, End
    FMT = "llHHi"
    def __enter__(self):
        self.fds, self.pending, self.scan_t, self.size, self.told = {}, [], -1e9, struct.calcsize(self.FMT), False
        return self
    def scan(self):
        for p in glob.glob("/dev/input/by-id/*-event-kbd") + glob.glob("/dev/input/by-path/*-event-kbd"):
            real = os.path.realpath(p)
            if real in self.fds: continue
            try: self.fds[real] = os.open(real, os.O_RDONLY | os.O_NONBLOCK); log(f"keyboard found: Enter = stop / go on, End = end")
            except OSError as e:
                if not self.told: log(f"cannot read the keyboard {real} ({e.strerror})"); self.told = True
    def get(self):
        now = time.monotonic()
        if now - self.scan_t > 2: self.scan(); self.scan_t = now
        for real, fd in list(self.fds.items()):
            try: data = os.read(fd, self.size * 64)
            except BlockingIOError: continue
            except OSError: os.close(fd); del self.fds[real]; continue      # unplugged
            for off in range(0, len(data) - self.size + 1, self.size):
                _, _, typ, code, val = struct.unpack_from(self.FMT, data, off)
                if typ == 1 and val == 1 and code in self.CODES: self.pending.append(self.CODES[code])
        return self.pending.pop(0) if self.pending else None
    def __exit__(self, *a):
        for fd in self.fds.values():
            try: os.close(fd)
            except OSError: pass

def find_port(port):
    """auto: COM11 on Windows; on Linux the first USB serial device that is not an Arduino"""
    if port != "auto": return port
    if os.name == "nt": return "COM11"
    ids = [p for p in sorted(glob.glob("/dev/serial/by-id/*")) if "arduino" not in p.lower()]
    devs = ids or sorted(glob.glob("/dev/ttyACM*")) + sorted(glob.glob("/dev/ttyUSB*"))
    return devs[0] if devs else None

def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')}  {msg}"
    print(line, flush=True)
    try:
        with open(LOG, "a", encoding="utf-8") as f: f.write(line + "\n")
    except OSError: pass

def beep(n=2):
    for _ in range(n):
        try:
            import winsound; winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except Exception: print("\a", end="", flush=True)
        time.sleep(0.8)

class Problem(Exception): pass
class EndNow(Exception): pass          # End twice: stop at once
END = False                            # End pressed once: stop after this round

def key():
    return KEYS.get() if KEYS is not None else None

def press_end():
    global END
    if END: log("End again: stopping now"); raise EndNow()
    END = True; log("End: it finishes taking the house apart, then stops (End again = stop now)")

def hold(arm, names, cmd):
    """Enter stop: keep still until Enter again. End = stop now. Returns the time it took."""
    t = time.perf_counter()
    if cmd is not None: arm.send(names, cmd)
    log("STOPPED: Enter = go on, End = end now")
    while True:
        k = key()
        if k in ("\r", " "): break
        if k == "end": log("End: stopping now"); raise EndNow()
        time.sleep(0.02)
    log("going on")
    return time.perf_counter() - t

def idle(secs):
    """rest for secs; Enter stops the clock until Enter again, End works as always"""
    for _ in range(int(secs * 20)):
        k = key()
        if k in ("\r", " "): hold(None, None, None)
        elif k == "end": press_end()
        time.sleep(0.05)

def wait_start(msg):
    global END
    END = False; log(msg)
    if KEYS is None: log("(no keyboard: restart the Raspberry Pi to start again)")
    while key() not in ("\r", " "): time.sleep(0.05)
    log("starting again")

class Recording:
    def __init__(self, name):
        d = LOCAL / name
        if not (d / "meta/info.json").exists(): sys.exit(f"recording {name} not found in {LOCAL}")
        info = json.loads((d / "meta/info.json").read_text())
        self.name, self.fps = name, info.get("fps", 30)
        names = info["features"]["action"]["names"]
        self.names = next(iter(names.values())) if isinstance(names, dict) else list(names)
        t = pq.read_table(sorted((d / "data").glob("*/*.parquet"))[0])
        if "episode_index" in t.column_names:
            keep = np.array(t.column("episode_index").to_pylist()) == 0
            t = t.filter(keep)
        self.act = np.array(t.column("action").to_pylist(), dtype=float)
        self.obs = np.array(t.column("observation.state").to_pylist(), dtype=float) if "observation.state" in t.column_names else self.act.copy()
        # a recording that ran to its time limit ends with the arm folded and still: drop that tail
        moving = np.where(np.abs(np.diff(self.act, axis=0)).max(1) > 0.3)[0]
        keep = min(len(self.act), (moving[-1] + 2 if len(moving) else len(self.act)) + int(1.0 * self.fps))
        self.trimmed = (len(self.act) - keep) / self.fps
        self.act, self.obs = self.act[:keep], self.obs[:keep]
        self.g = next(i for i, n in enumerate(self.names) if "gripper" in n)
        self.arm = [i for i in range(len(self.names)) if i != self.g]
        self.w = max(1, int(WINDOW * self.fps))
        # where it was holding a block: the command went past where the gripper stopped, for 0.5 s or more
        diff = self.obs[:, self.g] - self.act[:, self.g]
        big = np.abs(diff) > SQUEEZE_MIN
        self.sgn = float(np.sign(np.median(diff[big]))) if big.any() else 0.0
        hold = big & (np.sign(diff) == self.sgn) if self.sgn else np.zeros(len(diff), bool)
        self.hold = np.zeros(len(diff), bool)
        self.grasps = []                 # (start, end) frame of every block it carries, in order
        i = 0
        while i < len(hold):
            if hold[i]:
                j = i
                while j < len(hold) and hold[j]: j += 1
                if j - i >= 0.5 * self.fps:
                    self.hold[i + self.w:j - self.w] = True; self.grasps.append((i, j))
                i = j
            else: i += 1
        # the gripper's most open position, to let go after a problem
        self.open_g = float(np.percentile(self.act[:, self.g], 98 if self.sgn > 0 else 2)) if self.sgn else None
        # saved nudges (booth_fixes.json): added on top of the recording around where a block is put down
        self.off = np.zeros_like(self.act); self.fixes = {}
        for b, f in load_fixes().get(name, {}).items():
            offs = f.get("offsets") or {f.get("joint", FIX_JOINT): f.get("offset", 0.0)}    # older files: one joint
            self.set_fix(int(b), self.vec(offs), f.get("lead", 1.5))

    def vec(self, offsets):
        v = np.zeros(len(self.names))
        for jn, o in offsets.items():
            j = next((k for k, nm in enumerate(self.names) if jn in nm), None)
            if j is not None: v[j] += o
        return v

    def as_dict(self, v): return {nm.split(".")[0]: float(x) for nm, x in zip(self.names, v) if abs(x) > 1e-6}

    def down_dir(self, block):
        """one key press of 'down' for this block: the way the arm moved just before letting go of it while you
        recorded (you lowered the block onto its spot), scaled so the biggest joint moves NUDGE degrees"""
        if not 1 <= block <= len(self.grasps): return None
        end = self.grasps[block - 1][1]
        J = [k for k, nm in enumerate(self.names) if any(x in nm for x in LIFT_JOINTS)]
        for secs in (0.5, 1.0, 1.5):
            d = self.act[end, J] - self.act[max(0, end - int(secs * self.fps)), J]
            if np.abs(d).max() >= 2.0:
                v = np.zeros(len(self.names)); v[J] = d / np.abs(d).max() * NUDGE; return v
        return None

    def fix_frame(self, block, lead):
        start, end = self.grasps[block - 1]
        return max(start, end - int(lead * self.fps)), end

    def set_fix(self, block, v, lead):
        """v: offset per joint (degrees) for this block, blended in around where it is put down"""
        if not 1 <= block <= len(self.grasps): return
        self.fixes[block] = (np.asarray(v, dtype=float), lead)
        self.off[:] = 0
        n = len(self.act); idx = np.arange(n)
        for b, (o, ld) in self.fixes.items():
            p, end = self.fix_frame(b, ld)
            r0, r1 = p - RAMP_IN * self.fps, end + FADE_OUT * self.fps
            w = np.clip(np.minimum((idx - r0) / max(1, p - r0), (r1 - idx) / max(1, r1 - end)), 0, 1)
            self.off += np.outer(w * w * (3 - 2 * w), o)

    def pose(self, i): return {n: float(v) for n, v in zip(self.names, self.act[i])}

class Arm:
    def __init__(self, port, robot_id):
        self.port, self.robot_id, self.robot = port, robot_id, None
    def connect(self):
        while True:
            port = find_port(self.port)
            try:
                if port is None: raise ConnectionError("no USB serial device")
                from lerobot.robots.so_follower import SO101Follower, SO101FollowerConfig
                self.robot = SO101Follower(SO101FollowerConfig(port=port, id=self.robot_id, max_relative_target=10.0))
                self.robot.connect(); log(f"arm connected on {port}"); return
            except Exception as e:
                log(f"waiting for the arm on {port or self.port} ({type(e).__name__})"); self.robot = None; time.sleep(5)
    def read(self, names):
        o = self.robot.get_observation(); return np.array([float(o[n]) for n in names])
    def send(self, names, values): self.robot.send_action({n: float(v) for n, v in zip(names, values)})
    def rest(self):
        try: self.robot.bus.disable_torque()
        except Exception: pass
    def wake(self, names):
        now = self.read(names); self.send(names, now); self.robot.bus.enable_torque(); return now
    def glide(self, names, start, goal, speed, fps=30, min_t=0.5):
        d = float(np.max(np.abs(goal - start)))
        n = max(1, int(max(min_t, d / speed) * fps)); t0 = time.perf_counter()
        for k in range(1, n + 1):
            s = k / n; s = s * s * (3 - 2 * s)
            self.send(names, start + (goal - start) * s)
            dt = t0 + k / fps - time.perf_counter()
            if dt > 0: time.sleep(dt)
    def close(self):
        try: self.robot.disconnect()
        except Exception: pass

def pause(arm, rec, i, block, secs, lead, grace=0):
    """hold still with the block before putting it down; arrows nudge it, Enter (or secs) to go on.
    grace > 0: goes on by itself after grace seconds if no key is pressed. Returns the time it took."""
    t = time.perf_counter()
    arm.send(rec.names, rec.act[i] + rec.off[i])
    if secs <= 0 and sys.stdin is not None and sys.stdin.isatty():
        jp = next(k for k, nm in enumerate(rec.names) if FIX_JOINT in nm)
        v = rec.fixes[block][0].copy() if block in rec.fixes else np.zeros(len(rec.names))
        down = rec.down_dir(block)
        pan, steps = v[jp], 0
        gopen = -rec.sgn if rec.sgn else 1.0                     # gripper direction that opens it
        log(f"PAUSED before putting down block {block}: arrows (or a d w s) = move it a little, o / c = open / close the jaw, Enter = go on")
        if down is None: log("   (up / down not available for this block: it did not move just before letting go)")
        if grace > 0: log(f"   goes on by itself in {grace:g}s if you press nothing")
        arm.send(rec.names, rec.act[i] + v)
        keys = KEYS or Keys().__enter__()
        try:
            touched = False
            while True:
                k = keys.get()
                if k is None:
                    if grace > 0 and not touched and time.perf_counter() - t >= grace: break
                    time.sleep(0.02); continue
                touched = True
                if k == "\r": break
                moved = True
                if k in ("left", "a"): v[jp] -= NUDGE
                elif k in ("right", "d"): v[jp] += NUDGE
                elif k in ("up", "w") and down is not None: v -= down; steps -= 1
                elif k in ("down", "s") and down is not None: v += down; steps += 1
                elif k == "o": v[rec.g] += gopen * GRIP_NUDGE
                elif k == "c": v[rec.g] -= gopen * GRIP_NUDGE
                else: moved = False
                if moved:
                    arm.send(rec.names, rec.act[i] + v)
                    print(f"   left/right {v[jp]:+.1f} deg   up/down {-steps:+d} (higher +)   jaw {v[rec.g] * gopen + 0.0:+.0f} (open +)", flush=True)
                time.sleep(0.02)
        finally:
            if keys is not KEYS: keys.__exit__()
        if not touched: log("   nothing pressed")
        elif np.abs(v).max() > 1e-6 or block in rec.fixes:
            rec.set_fix(block, v, lead); save_fix(rec.name, block, rec.as_dict(v), lead)
            shown = {k: round(x, 1) for k, x in rec.as_dict(v).items()}
            log(f"saved: {rec.name} block {block} {shown} (used every time from now on)")
    else:
        secs = secs if secs > 0 else 10
        log(f"PAUSED before putting down block {block} for {secs}s"); time.sleep(secs)
    log("going on")
    return time.perf_counter() - t

def upcoming(rec, i):
    """the block it is carrying at frame i, or the next one it will carry, and the seconds until it lets go"""
    for b, (start, end) in enumerate(rec.grasps, 1):
        if end > i: return b, (end - i) / rec.fps
    return None, 0.0

def play(arm, rec, pause_at=None, pause_block=0, pause_secs=0, pause_lead=0.8, pause_grace=0):
    names = rec.names
    now = arm.wake(names)
    arm.glide(names, now, rec.act[0], 30.0)                    # smoothly to where the recording starts
    miss = block = 0
    t0 = time.perf_counter()
    for i in range(len(rec.act)):
        k = key()
        if i == pause_at: t0 += pause(arm, rec, i, pause_block, pause_secs, pause_lead, pause_grace)
        elif k in ("\r", " "):                                         # Enter: stop right here
            b, lead = upcoming(rec, i)
            if b and isinstance(KEYS, Keys): t0 += pause(arm, rec, i, b, 0, lead)   # terminal: stop and adjust
            else: t0 += hold(arm, names, rec.act[i] + rec.off[i])
        elif k == "end": press_end()
        arm.send(names, rec.act[i] + rec.off[i])
        live = arm.read(names)
        lo, hi = max(0, i - rec.w), min(len(rec.act), i + rec.w + 1)
        win = rec.obs[lo:hi]
        if rec.hold[i]:      # it should be holding a block: is the gripper closed further than with the block?
            more_closed = -rec.sgn * (live[rec.g] - win[:, rec.g])
            miss = miss + 1 if more_closed.min() > MISS_TOL else 0
            if miss >= MISS_TIME * rec.fps: raise Problem(f"no block in the gripper ({rec.name}, {i / rec.fps:.1f}s)")
        else: miss = 0
        away = np.maximum(win[:, rec.arm].min(0) - live[rec.arm], live[rec.arm] - win[:, rec.arm].max(0))
        block = block + 1 if away.max() > BLOCK_TOL else 0
        if block >= BLOCK_TIME * rec.fps: raise Problem(f"the arm is stuck ({rec.name}, {i / rec.fps:.1f}s)")
        dt = t0 + (i + 1) / rec.fps - time.perf_counter()
        if dt > 0: time.sleep(dt)

def fold(arm, rec_home, rec_any):
    """after a problem: hold still, let go, fold slowly to where the build starts, torque off"""
    names = rec_home.names
    try:
        now = arm.read(names); arm.send(names, now); time.sleep(0.5)
        if rec_any.open_g is not None:
            opened = now.copy(); opened[rec_any.g] = rec_any.open_g
            arm.glide(names, now, opened, 200.0, min_t=0.5); now = opened
        arm.glide(names, now, rec_home.act[0], HOME_SPEED)
    except Exception as e: log(f"could not fold the arm ({type(e).__name__})")
    arm.rest()

def wait(sec, msg):
    """count down; Enter = start now. Returns True if End was pressed (then it stays stopped)."""
    log(msg)
    for left in range(sec, 0, -1):
        if left % 10 == 0 or left <= 5: print(f"   restarting in {left} s", flush=True)
        if left == 10: beep(1)
        for _ in range(20):
            k = key()
            if k == "end": return True
            if k in ("\r", " "): log("Enter: starting now"); return False
            time.sleep(0.05)
    return False

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--build", required=True); ap.add_argument("--unbuild", required=True)
    ap.add_argument("--port", default="auto", help="auto, COM11, /dev/ttyACM0, ..."); ap.add_argument("--id", default="white_arm")
    ap.add_argument("--wait", type=int, default=PROBLEM_WAIT, help="seconds to put the blocks back after a problem")
    ap.add_argument("--pause-before", type=int, default=0, help="stop holding this block (in the order it is carried) before putting it down")
    ap.add_argument("--pause-in", choices=["build", "unbuild"], default="build", help="which recording the pause is in")
    ap.add_argument("--start", choices=["build", "unbuild"], default="build", help="unbuild: the house is already built, take it apart first")
    ap.add_argument("--pause-lead", type=float, default=0.8, help="seconds before it lets go of that block")
    ap.add_argument("--pause-secs", type=float, default=0, help="pause length; 0 = until Enter (10 s without a keyboard)")
    ap.add_argument("--pause-grace", type=float, default=3, help="the --pause-before stop goes on by itself after this many seconds if no key is pressed; 0 = wait for Enter")
    a = ap.parse_args()
    build, unbuild = Recording(a.build), Recording(a.unbuild)
    for r in (build, unbuild):
        log(f"{r.name}: {len(r.act) / r.fps:.0f}s, {len(r.grasps)} blocks carried, gripper check on {r.hold.mean() * 100:.0f}% of it"
            + (f" (still end of {r.trimmed:.0f}s skipped)" if r.trimmed >= 2 else ""))
        for b, (o, ld) in sorted(r.fixes.items()): log(f"   fix: block {b} { {k: round(x, 1) for k, x in r.as_dict(o).items()} }")
    pause_at, prec = None, (build if a.pause_in == "build" else unbuild)
    if a.pause_before:
        if not 1 <= a.pause_before <= len(prec.grasps): sys.exit(f"{prec.name} carries only {len(prec.grasps)} blocks")
        start, end = prec.grasps[a.pause_before - 1]
        pause_at = max(start, end - int(a.pause_lead * prec.fps))
        log(f"will pause in {prec.name} holding block {a.pause_before} at {pause_at / prec.fps:.1f}s (it lets go at {end / prec.fps:.1f}s)")
    pb = (pause_at, a.pause_before, a.pause_secs, a.pause_lead, a.pause_grace) if a.pause_in == "build" else (None, 0, 0)
    pu = (pause_at, a.pause_before, a.pause_secs, a.pause_lead, a.pause_grace) if a.pause_in == "unbuild" else (None, 0, 0)
    first = True
    global KEYS
    if sys.stdin is not None and sys.stdin.isatty():
        KEYS = Keys().__enter__(); log("Enter = pause at any moment (arrows + o / c for the jaw while paused), End = end")
    elif os.name != "nt":
        KEYS = InputKeys().__enter__(); KEYS.get()
    arm = Arm(a.port, a.id); arm.connect()
    fails = rounds = 0
    try:
        while True:
            try:
                if not (first and a.start == "unbuild"):
                    log("build"); play(arm, build, *pb); arm.rest(); idle(SHOW_PAUSE)
                first = False
                log("take apart"); play(arm, unbuild, *pu); arm.rest()
                rounds += 1; fails = 0; log(f"round {rounds} done")
                if not END: idle(REST_PAUSE)
                if END: wait_start("ENDED: the blocks are in storage. Enter = start again")
            except EndNow:
                fold(arm, build, unbuild); first = False
                wait_start("ENDED: put ALL blocks back in storage, then Enter = start again")
            except Problem as e:
                fails += 1; log(f"PROBLEM: {e}")
                fold(arm, build, unbuild); beep(2)
                if END: wait_start("ENDED: put ALL blocks back in storage, then Enter = start again")
                elif fails >= MAX_FAILS:
                    if KEYS is not None and isinstance(KEYS, Keys):
                        wait_start(f"{fails} problems in a row: put the blocks back and press Enter to start again")
                    elif wait(HEADLESS_WAIT, f"{fails} problems in a row: waiting {HEADLESS_WAIT // 60} minutes. Put ALL blocks back in storage."):
                        wait_start("ENDED: put ALL blocks back in storage, then Enter = start again")
                    fails = 0
                elif wait(a.wait, "Put ALL blocks back in storage and leave the arm alone."):
                    wait_start("ENDED: put ALL blocks back in storage, then Enter = start again")
            except (ConnectionError, OSError, RuntimeError) as e:
                fails += 1; log(f"PROBLEM: connection lost ({type(e).__name__}: {str(e).splitlines()[0][:80]})")
                arm.close(); beep(2)
                if wait(a.wait, "Put ALL blocks back in storage. Check the arm's USB and power."):
                    wait_start("ENDED: put ALL blocks back in storage, then Enter = start again")
                arm.connect()
    except KeyboardInterrupt:
        log("stopping: folding the arm")
        fold(arm, build, unbuild)
    finally:
        arm.close()
        if KEYS is not None: KEYS.__exit__()

if __name__ == "__main__":
    main()
