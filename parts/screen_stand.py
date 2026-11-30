"""Screen stand: a block with a slanted slot that holds the bottom edge of the
touchscreen, leaning back about 18 degrees. A tunnel underneath lets the
ribbon / power cables out the back.

Run:  uv run python screen_stand.py
Units: mm. Edit the constants below, re-run, re-slice.
Front of the stand is -Y (you look at the screen from -Y); the screen leans toward +Y.
"""
import math

import sand3d as s3d
from _common import OUT, export_all, render_png

# ---- PLACEHOLDERS: measure your screen (calipers, with the case/bezel on) ----
SCREEN_THICKNESS = 12.0   # MEASURE YOUR SCREEN: thickness of the bottom edge that sits in the slot, incl. any case. PLACEHOLDER.
SCREEN_WIDTH = 194.0      # MEASURE YOUR SCREEN: left-to-right width. PLACEHOLDER (this is a typical 7" panel size, not yours).
CABLE_WIDTH = 30.0        # MEASURE: width of your ribbon/power cable bundle, plus a few mm. PLACEHOLDER.

# ---- Choices ---------------------------------------------------------------
TILT_DEG = 18.0           # Back tilt from vertical. 15-20 is comfortable.
FIT_CLEARANCE = 0.5       # Extra slot width so the screen slides in (total, not per side).
STAND_LENGTH = SCREEN_WIDTH - 20.0   # Along X. A bit shorter than the screen so the stand hides behind it.
STAND_DEPTH = 55.0        # Front-to-back (Y). Deeper = harder to tip backwards.
STAND_HEIGHT = 32.0       # Overall height
SLOT_DEPTH = 15.0         # How far the screen edge goes down into the slot
END_WALL = 8.0            # Solid material left at each end of the slot
FRONT_LIP = 7.0           # Thickness of the front lip (at the slot floor, front)
CABLE_TUNNEL_H = 10.0     # Height of the cable tunnel under the slot


def build():
    slot_w = SCREEN_THICKNESS + FIT_CLEARANCE
    stand = s3d.box("stand", STAND_LENGTH, STAND_DEPTH, STAND_HEIGHT)

    # Slot: a long thin box tipped back by TILT_DEG about X (rx negative leans the top toward +Y).
    slot_y = -STAND_DEPTH / 2 + FRONT_LIP + slot_w / 2
    slot = s3d.box("slot", STAND_LENGTH - 2 * END_WALL, slot_w, SLOT_DEPTH * 3)
    s3d.at(slot, y=slot_y, z=STAND_HEIGHT - SLOT_DEPTH, rx=-TILT_DEG)

    # Cable window in the slot floor, down to the tunnel.
    window = s3d.box("window", CABLE_WIDTH, slot_w, SLOT_DEPTH * 3 + 8)
    s3d.at(window, y=slot_y, z=STAND_HEIGHT - SLOT_DEPTH - 8, rx=-TILT_DEG)

    # Tunnel from the window out the back, for the cables.
    tunnel = s3d.box("tunnel", CABLE_WIDTH, STAND_DEPTH + 2, CABLE_TUNNEL_H)
    s3d.at(tunnel, y=slot_y + STAND_DEPTH / 2 - 0, z=0)

    s3d.cut(stand, slot, window, tunnel)
    s3d.chamfer(stand, 1.0, edges="top")
    return stand


if __name__ == "__main__":
    stand = build()
    export_all("screen_stand", {"screen_stand": stand}, s3d.group("screen_stand", stand))
    render_png(OUT / "screen_stand.png", azimuth=-25, elevation=50)
    render_png(OUT / "screen_stand_back.png", azimuth=155, elevation=30)
    print("done")
