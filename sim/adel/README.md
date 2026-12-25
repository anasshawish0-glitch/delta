# Adel in MuJoCo

A first physics model of a wyvern-like Souls beast (inspired by Adel, Baron of Night): about 72 cm
from snout to tail tip and 2.4 kg, standing on **two legs, the mouth and the tail tip**. It can also rear up
on the two legs and the tail (3 points) with the head in the air, and roar. The wings are
for show. 17 servos modelled on the Feetech STS3215 at 12 V (capped at 2.8 N*m), except the two hip pitch
servos, which are the stronger STS3250 (about 4.9 N*m).

| Part | Servos |
|------|--------|
| Legs: hip yaw (turns the leg, like Open Duck Mini), hip roll, hip pitch, knee, ankle (x2) | 10 |
| Neck pitch, two joints (chin on the floor, or head raised when it rears up) | 2 |
| Mouth: split down the middle, the left and right halves open sideways together | 1 |
| Tail yaw and pitch at the root; the tail is a 6-vertebra spine with passive spring joints that drags on the floor | 2 |
| Waist yaw (the heavy side-to-side sway) | 1 |
| Wings, open / fold, both on one servo (show only) | 1 |

## Run it (Windows, macOS or Linux)

    pip install mujoco matplotlib
    python adel_sim.py              # walks in the viewer; Ctrl + right-drag pushes it
    python adel_sim.py --stand      # stands still
    python adel_sim.py --random     # a different world each run: weights, floor grip, weaker servos, pushes
    python adel_sim.py --test       # no window: how far it walks in 20 s, load on each contact, servo loads
    python adel_sim.py --search     # no window: tries many gait settings and lists the best
    python adel_sim.py --pretty a.mp4  # no window: video with its skin: rears up, roars, comes down, walks (needs ffmpeg)
    python adel_sim.py --turn 0.35  # walks and turns left (-0.35: right), with the hip yaw servos
    python adel_sim.py --show       # no window: the rear-up show in 10 random worlds (with pushes), does it stay up?

The viewer shows the contact points (where it touches the floor), the force on each one, and the
centre of mass.

## What is in it

- `adel.xml`: the robot (MuJoCo model): bodies, masses, joints, the 17 servos.
- The skin (jaws with teeth, red mouth, glowing eyes, back and tail spikes, folded wings, claws) is
  drawn only: no mass and no collisions, so it does not change the physics. In the viewer, press 0
  to hide the physics shapes and see only the skin.
- `build_adel.py`: writes `adel.xml` (body, joints, servos and the skin: a big lumpy mouth split into
  left and right halves with uneven teeth, bat wings with a hooked claw, glowing purple cracks). Edit it, not `adel.xml`.
- `make_tail.py`: older tool that only rebuilds the tail (`build_adel.py` now does this too).
- `adel_sim.py`: a scripted gait (no learning yet): each leg in turn lifts and swings forward while
  the body leans over the other foot, the head lifts a little to unload the chin as the body is
  pushed forward, and the tail and waist sway. `GAIT` at the top of the file holds its settings.
  `SHOW` holds the timing of the rear-up: feet forward under the body, tail pressed down, then the
  neck lifts the head about 20 cm off the floor.

Hip yaw: `python build_adel.py --no-hip-yaw` builds the older 15-servo legs (4 per leg). With hip yaw the
whole leg keeps the same length (the yaw servo sits partly inside the hips, the thigh is shorter). It walks
55 cm in 20 s (52 with 4 per leg) and turns about 105 degrees in 17 s while walking (`--turn 0.35`),
staying up in 5 of 5 random worlds; the yaw servos peak at about 51%.

Results with 4 servos per leg: walks about 52 cm in 20 s; stays up in 8 of 8 random worlds while walking and in 10 of
10 for the whole rear-up show (both with pushes). Walking needs at most about 74% of a servo's
strength; opening the mouth while it rests on the floor pushes the mouth servo to its cap.

Stronger hips (the default now): the two hip pitch servos are the Feetech STS3250 (about 4.9 N*m,
same size and bus); `--sts3250 none` makes them STS3215 again. The hips then peak at 42% while walking (73% before) and 56% in the rear-up
(98% before). `--sts3250 hips_knees` also swaps the knees (42% -> 24%); nothing else changes.

Gears (not used; STS3250 was chosen instead): `--gear 2` puts a 1:2 gear after each hip pitch servo (twice the torque, half the speed). The
sim includes the servo's torque-speed curve (less torque the faster it turns), so gearing also costs
speed: hips peak at 39% while walking and 50% in the rear-up, but it walks 40 cm in 20 s instead of 52.
With 1:1.5: 51% and 67%, 44 cm. Printed gears also add backlash (play), which the sim leaves out.

Next step: train the gait with reinforcement learning (on a GPU, e.g. an RTX 5080), and later
imitate an animation of the creature's walk so it moves with its heavy, dragging style.
