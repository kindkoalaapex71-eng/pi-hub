"""Load every STL in out/ and print its bounding box in mm (sanity check the scale)."""
from pathlib import Path
from stl import mesh

for f in sorted((Path(__file__).parent / "out").glob("*.stl")):
    m = mesh.Mesh.from_file(str(f))
    lo, hi = m.points.reshape(-1, 3).min(0), m.points.reshape(-1, 3).max(0)
    size = hi - lo
    print(f"{f.name}: {size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} mm  "
          f"(min z {lo[2]:.2f}, {len(m.vectors)} triangles)")
