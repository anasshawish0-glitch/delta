# Adel in MuJoCo

A first physics model of a wyvern-like Souls beast (inspired by Adel, Baron of Night): about 50 cm
from snout to tail tip and 2.1 kg, standing on **two legs, the chin and the tail tip**. The wings are
for show. 15 servos modelled on the Feetech STS3215 at 12 V (capped at 2.8 N*m).

| Part | Servos |
|------|--------|
| Legs: hip roll, hip pitch, knee, ankle (x2) | 8 |
| Neck pitch (puts the chin on the floor) | 1 |
| Jaw | 1 |
| Tail yaw and pitch at the root; the tail is a 6-vertebra spine with passive spring joints that drags on the floor | 2 |
| Waist yaw (the heavy side-to-side sway) | 1 |
| Wings, open / fold (show only) | 2 |

## Run it (Windows, macOS or Linux)

    pip install mujoco matplotlib
    python adel_sim.py              # walks in the viewer; Ctrl + right-drag pushes it
    python adel_sim.py --stand      # stands still
    python adel_sim.py --random     # a different world each run: weights, floor grip, weaker servos, pushes
    python adel_sim.py --test       # no window: how far it walks in 20 s, load on each contact, servo loads
    python adel_sim.py --search     # no window: tries many gait settings and lists the best
    python adel_sim.py --pretty a.mp4  # no window: a video with its skin, opening its jaw (needs ffmpeg)

The viewer shows the contact points (where it touches the floor), the force on each one, and the
centre of mass.

## What is in it

- `adel.xml`: the robot (MuJoCo model): bodies, masses, joints, the 15 servos.
- The skin (jaws with teeth, red mouth, glowing eyes, back and tail spikes, folded wings, claws) is
  drawn only: no mass and no collisions, so it does not change the physics. In the viewer, press 0
  to hide the physics shapes and see only the skin.
- `make_tail.py`: rebuilds the tail with any number of vertebrae and spring stiffness.
- `adel_sim.py`: a scripted gait (no learning yet): each leg in turn lifts and swings forward while
  the body leans over the other foot, the head lifts a little to unload the chin as the body is
  pushed forward, and the tail and waist sway. `GAIT` at the top of the file holds its settings.

Next step: train the gait with reinforcement learning (on a GPU, e.g. an RTX 5080), and later
imitate an animation of the creature's walk so it moves with its heavy, dragging style.
