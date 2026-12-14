# A2 poster stand

Two identical feet that hold an A2 board (landscape, 594 x 420 mm) upright,
leaning 12 deg back. The board sits in a slot; a low front lip (covers only the
bottom ~14 mm) stops it sliding forward and a 70 mm buttress holds the angle.
Each foot: 180 mm deep, 40 mm wide, 74 mm tall.

![preview](preview.png)

| File | Purpose |
|------|---------|
| `poster_stand_5mm.3mf` | Bambu Studio project (Bambu Lab A1), 2 feet on one plate, for a 5 mm foam board (slot 5.5 mm) |
| `poster_stand_3mm.3mf` | Same, for a 3 mm board (slot 3.5 mm) |
| `poster_stand_5mm_x4.3mf` / `_3mm_x4.3mf` | 4 feet (two boards) on one plate, standing in a row (lying down they don't fit the A1 bed) |
| `poster_stand_5mm_x4.stl` / `_3mm_x4.stl` | The same 4 feet as one STL |
| `poster_stand_5mm_x2.stl` / `_3mm_x2.stl` | Both feet in one STL, on their side, ready to print together |
| `poster_stand_5mm.stl` / `_3mm.stl` | One foot, standing (units: mm) — print it twice |
| `poster_stand_low_5mm_x10.3mf` | **Low foot**, 5 pairs: 5 feet standing in a row on each of 2 plates. 37 mm tall (the shape a test print stopped at half height came out as, and it held the board fine), closed top. Quick settings: 0.24 mm layers, 3 walls, 8 % infill |
| `poster_stand_low_5mm.stl` / `_x5.stl` | One low foot / one plate of 5 |
| `build_stl.py` | Generates all of the above (`pip install manifold3d numpy matplotlib`) |

Print on its side (as laid out in the 3MF): no supports, PLA, 0.2 mm layers,
4 walls, 15 % infill. Place the feet ~110 mm in from each end of the board.
