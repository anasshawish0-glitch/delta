"""Tell the two arms apart by the calibration stored in their motors.

Reads every USB serial port, compares what the motors hold with
white_arm.json (follower) and black_arm.json (leader), and writes
~/booth/arms.env with LEADER= and FOLLOWER= when both are found.
Torque is switched off on every arm it reads, so a stiff arm goes limp.
"""

import glob
import json
import os
import sys
from pathlib import Path

from lerobot.motors import Motor, MotorNormMode, SerialMotorsBus

CAL = Path.home() / ".cache/huggingface/lerobot/calibration"
REFS = {
    "WHITE": CAL / "robots/so_follower/white_arm.json",
    "BLACK": CAL / "teleoperators/so_leader/black_arm.json",
}
NAMES = ["shoulder_pan", "shoulder_lift", "elbow_flex", "wrist_flex", "wrist_roll", "gripper"]


def ports():
    seen, out = set(), []
    for p in sorted(glob.glob("/dev/serial/by-path/*")):
        real = os.path.realpath(p)
        if real not in seen:
            seen.add(real)
            out.append(p)
    return out


def score(motors, ref):
    n = 0
    for name, cal in motors.items():
        r = ref.get(name)
        if r and (cal.range_min, cal.range_max, cal.homing_offset) == (
            r["range_min"], r["range_max"], r["homing_offset"]
        ):
            n += 1
    return n


def main():
    refs = {}
    for arm, f in REFS.items():
        if f.exists():
            refs[arm] = json.loads(f.read_text())
        else:
            print(f"Missing calibration file: {f}")
    found = {}
    for p in ports():
        bus = SerialMotorsBus(
            port=p,
            motors={n: Motor(i + 1, "sts3215", MotorNormMode.DEGREES) for i, n in enumerate(NAMES)},
        )
        try:
            bus.connect()
            motors = bus.read_calibration()
        except Exception as e:
            print(f"{p}\n   -> no answer ({type(e).__name__}) - is that arm's power on?")
            continue
        finally:
            try:
                bus.disconnect()  # torque off
            except Exception:
                pass
        scores = {arm: score(motors, ref) for arm, ref in refs.items()}
        best = max(scores, key=scores.get) if scores else None
        txt = ", ".join(f"{a} {s}/6" for a, s in scores.items())
        if best and scores[best] >= 4 and list(scores.values()).count(scores[best]) == 1:
            print(f"{p}\n   -> {best} arm ({txt})")
            found.setdefault(best, []).append(p)
        else:
            print(f"{p}\n   -> unknown arm ({txt})")
    if len(found.get("WHITE", [])) == 1 and len(found.get("BLACK", [])) == 1:
        env = Path.home() / "booth/arms.env"
        env.write_text(f"LEADER={found['BLACK'][0]}\nFOLLOWER={found['WHITE'][0]}\n")
        print("\nOK - saved:")
        print(env.read_text(), end="")
    else:
        print("\nCould not find one WHITE and one BLACK arm - send me a photo")
        sys.exit(1)


if __name__ == "__main__":
    main()
