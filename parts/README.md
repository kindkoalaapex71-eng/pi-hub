# Pi Hub printed parts

Two 3D-printable parts, written as short Python programs with
[sand3d](https://github.com/Sandflow-ai/sand3d) (Blender's `bpy` underneath).
Change a number, re-run, get a new STL.

## The parts

**Talk button** (`talk_button.py`): a small box for a 12 mm push button wired to
a Pi GPIO pin. Two prints: a hollow body with a wide foot (so it doesn't slide
when you press) and a lid with the button hole. The lid plugs into the body, no
screws. There's a wire hole in the back wall.

**Screen stand** (`screen_stand.py`): a block with a slot that holds the bottom
edge of the touchscreen, leaning back 18 degrees. There's a gap in the slot
floor and a tunnel out the back for the cables. It's a plain block, not a
shaped wedge. The tilt comes from the slot.

## What you need to measure

Every size is a named constant at the top of each file. The ones marked
`MEASURE` are guesses until you check them with calipers.

- Talk button: `BUTTON_HOLE_D` (thread diameter + about 0.4 mm), `LID_T` (must
  be thinner than the threaded part of the button), `WIRE_HOLE_D`,
  `BUTTON_DEPTH_BELOW_LID` (how far the button sticks down inside; sets the box height).
- Screen stand: `SCREEN_THICKNESS`, `SCREEN_WIDTH`, `CABLE_WIDTH`. These are
  **placeholders**, not your screen's real numbers. Measure the bottom edge
  with any case on.

Print a quick test first (the lid alone takes minutes) before the big stand.

## Make changes and re-run

Needs the Python tool `uv`, and a Windows, Mac (Apple Silicon) or Linux x86_64 PC. `bpy` has no Raspberry Pi
build, so don't run this on the Pi. First run downloads Blender's module (a few hundred MB).

```
cd C:\Users\sokku\KindKoalas\pi-hub\parts
uv sync
uv run python talk_button.py
uv run python screen_stand.py
uv run python check_stl.py     # prints each STL's size in mm
```

Output goes in `out/`:

- `talk_button_body.stl`, `talk_button_lid.stl`, `screen_stand.stl` for the slicer
- `*.glb` for previewing (drag into any glTF viewer, e.g. gltf-viewer.donmccurdy.com)
- `*.png` quick renders

sand3d works in metres on export, so the scripts scale STLs by 1000 and the
sizes come out in mm. `check_stl.py` is how you confirm that.

## Print settings

- PLA, 0.2 mm layers, 20% infill
- Print the lid flat, with the plate on the bed and the lip pointing up (that's how it's exported, no supports)
- Body: foot on the bed. No supports needed. The wire hole is small enough to bridge
- Screen stand: flat on its bottom. The tunnel is a bridge, so it should be fine at 10 mm tall.
  If it sags, drop `CABLE_TUNNEL_H`
- Stand length is the screen width minus 20 mm. If that's over your bed size, shorten `STAND_LENGTH`
- Want the button box heavier? Tape a coin or a few washers inside on the floor

## Licence

sand3d is Apache-2.0 (https://github.com/Sandflow-ai/sand3d). The scripts here
use it as a library and don't copy its code. Keep that licence notice if you
redistribute sand3d itself.
