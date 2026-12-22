"""Rewrites the tail in adel.xml as a spine: python make_tail.py adel.xml <vertebrae> <spring stiffness N*m/rad>
The two root servos stay; the other joints are passive springs."""
import sys
def tail_xml(n=6, length=0.33, stiff=2.0, mass=0.2):
    seg = length / n
    radii = [0.018 - (0.018 - 0.008) * i / (n - 1) for i in range(n)]
    masses = [mass * r / sum(radii) for r in radii]
    ind = "      "
    out = [f"{ind}<!-- tail: a spine of {n} vertebrae. Two servos at the root (yaw, pitch) aim it; the other joints",
           f"{ind}     are passive springs (printed TPU spine or vertebrae on an elastic cord), so it bends and drags",
           f"{ind}     like a real tail. Every vertebra slides on the floor. -->",
           f'{ind}<body name="tail" pos="-0.045 0 0">',
           f'{ind}  <joint name="tail_yaw" axis="0 0 1" range="-0.7 0.7"/>',
           f'{ind}  <joint name="tail_pitch" axis="0 1 0" range="-1.4 0.5"/>',
           f'{ind}  <geom name="tail" class="skid" type="capsule" fromto="0 0 0 {-seg:.4f} 0 0" size="{radii[0]:.4f}" mass="{masses[0]:.4f}"/>']
    close = ['{ind}</body>'.format(ind=ind)]
    for i in range(1, n):
        pad = ind + "  " * i
        out.append(f'{pad}<body name="tail{i + 1}" pos="{-seg:.4f} 0 0">')
        out.append(f'{pad}  <joint name="vert_pitch{i + 1}" axis="0 1 0" range="-0.6 0.6" stiffness="{stiff}" damping="0.05"/>')
        out.append(f'{pad}  <joint name="vert_yaw{i + 1}" axis="0 0 1" range="-0.6 0.6" stiffness="{stiff}" damping="0.05"/>')
        geom_name = "tail_tip" if i == n - 1 else f"tail{i + 1}"
        out.append(f'{pad}  <geom name="{geom_name}" class="skid" type="capsule" fromto="0 0 0 {-seg:.4f} 0 0" size="{radii[i]:.4f}" mass="{masses[i]:.4f}"/>')
        close.insert(0, f"{pad}</body>")
    return "\n".join(out + close)
if __name__ == "__main__":
    n, stiff = int(sys.argv[2]), float(sys.argv[3])
    p = sys.argv[1]; s = open(p).read()
    a = s.index("      <!-- tail:"); b = s.index("      <!-- legs:")
    s = s[:a] + tail_xml(n=n, stiff=stiff) + "\n\n" + s[b:]
    open(p, "w").write(s)
