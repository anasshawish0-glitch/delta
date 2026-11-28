"""Tell the two arms apart by the calibration stored in their motors.

Reads every USB serial port, compares what the motors hold with
white_arm.json (follower) and black_arm.json (leader), and writes
~/booth/arms.env with LEADER= and FOLLOWER= when both are found.
Torque is switched off on every arm it reads, so a stiff arm goes limp.

--restore: an arm whose motors no longer match its file (a calibration
was started and stopped) gets the file written back into its motors.
"""

import datetime
import glob
import json
import os
import sys
from pathlib import Path

from lerobot.motors import Motor, MotorCalibration, MotorNormMode, SerialMotorsBus

CAL = Path.home() / ".cache/huggingface/lerobot/calibration"
REFS = {
    "WHITE": CAL / "robots/so_follower/white_arm.json",
    "BLACK": CAL / "teleoperators/so_leader/black_arm.json",
}
ENV = Path.home() / "booth/arms.env"
NAMES = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]


def ports():
    seen, out = set(), []
    for p in sorted(glob.glob("/dev/serial/by-path/*")):
        real = os.path.realpath(p)
        if real not in seen:
            seen.add(real)
            out.append(p)
    return out


def make_bus(p):
    return SerialMotorsBus(
        port=p,
        motors={n: Motor(i + 1, "sts3215", MotorNormMode.DEGREES) for i, n in enumerate(NAMES)},
    )


def read(p):
    bus = make_bus(p)
    try:
        bus.connect()
        return bus.read_calibration()
    finally:
        try:
            bus.disconnect()  # torque off
        except Exception:
            pass


def score(motors, ref):
    n = 0
    for name, cal in motors.items():
        r = ref.get(name)
        if r and (cal.range_min, cal.range_max, cal.homing_offset) == (
            r["range_min"], r["range_max"], r["homing_offset"]
        ):
            n += 1
    return n


def write_back(p, ref):
    bus = make_bus(p)
    try:
        bus.connect()
        bus.disable_torque()
        bus.write_calibration({n: MotorCalibration(**ref[n]) for n in NAMES})
    finally:
        try:
            bus.disconnect()
        except Exception:
            pass
    return score(read(p), ref)


def env_ports():
    out = {}
    if ENV.exists():
        for line in ENV.read_text().splitlines():
            k, _, v = line.partition("=")
            out[{"LEADER": "BLACK", "FOLLOWER": "WHITE"}.get(k.strip(), "")] = v.strip()
    return out


def main():
    restore = "--restore" in sys.argv
    refs = {}
    for arm, f in REFS.items():
        if f.exists():
            refs[arm] = json.loads(f.read_text())
            when = datetime.datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            print(f"{arm} file saved {when}")
        else:
            print(f"Missing calibration file: {f}")
    print()

    readings, arm_of, scores_of = {}, {}, {}
    for p in ports():
        try:
            readings[p] = read(p)
        except Exception as e:
            print(f"{p}\n   -> no answer ({type(e).__name__}) - is that arm's power on?")
            continue
        scores = {arm: score(readings[p], ref) for arm, ref in refs.items()}
        scores_of[p] = scores
        best = max(scores, key=scores.get) if scores else None
        txt = ", ".join(f"{a} {s}/6" for a, s in scores.items())
        if best and scores[best] >= 4 and list(scores.values()).count(scores[best]) == 1:
            print(f"{p}\n   -> {best} arm ({txt})")
            arm_of[p] = best
        else:
            print(f"{p}\n   -> unknown arm ({txt})")

    if restore and len(refs) == 2:
        free_ports = [p for p in readings if p not in arm_of]
        free_arms = [a for a in refs if a not in arm_of.values()]
        if len(free_ports) == 1 and len(free_arms) == 1:
            arm_of[free_ports[0]] = free_arms[0]
        elif free_ports and len(free_ports) == len(free_arms):
            env = env_ports()
            for a in free_arms:
                if env.get(a) in free_ports:
                    arm_of[env[a]] = a
        for p, arm in arm_of.items():
            if scores_of[p][arm] < 6:
                print(f"\nWriting {arm} file back into {p} ...")
                try:
                    s = write_back(p, refs[arm])
                    print(f"   -> now {s}/6" + ("  RESTORED" if s == 6 else "  NOT FIXED"))
                    scores_of[p][arm] = s
                except Exception as e:
                    print(f"   -> failed: {e}")

    whites = [p for p, a in arm_of.items() if a == "WHITE"]
    blacks = [p for p, a in arm_of.items() if a == "BLACK"]
    if len(whites) == 1 and len(blacks) == 1:
        ENV.write_text(f"LEADER={blacks[0]}\nFOLLOWER={whites[0]}\n")
        print("\nOK - saved:")
        print(ENV.read_text(), end="")
    else:
        print("\nCould not find one WHITE and one BLACK arm - send me a photo")
        sys.exit(1)


if __name__ == "__main__":
    main()
