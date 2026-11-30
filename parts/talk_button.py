"""Talk button: a small box for a 12 mm momentary push button on a Pi GPIO.

Two printed parts: a hollow body (with a wide foot and a wire hole in the back
wall) and a lid with the button hole. The lid has a lip that plugs into the body.

Run:  uv run python talk_button.py
Units: mm. Edit the constants below, re-run, re-slice.
"""
import sand3d as s3d
from _common import OUT, export_all, render_png

# ---- Sizes you MUST measure / check against your actual button -------------
BUTTON_HOLE_D = 12.4      # MEASURE: button thread diameter + ~0.4 mm. Nominal 12 mm buttons vary.
LID_T = 3.0               # MEASURE: must be thinner than the button's threaded length, or the nut won't catch.
                          #          (Lid is thicker than a wall so the nut has something to bite.)
WIRE_HOLE_D = 6.0         # MEASURE: your wire/jumper plug size. Dupont connector heads are ~3 x 8 mm; 6 fits 2 wires.
WIRE_HOLE_HEIGHT = 12.0   # Height of the wire hole centre above the inside floor. Keep below BODY_H - lid lip.
BUTTON_DEPTH_BELOW_LID = 20.0  # MEASURE: how far the button's body + solder lugs stick below the panel.
                               # BODY_H is derived from this, so this is the one that sets the box height.

# ---- Choices (change if you like) ------------------------------------------
WALL = 2.0                # Wall thickness
BODY_W = 36.0             # Outside width  (X)
BODY_D = 36.0             # Outside depth  (Y)
FOOT_W = 56.0             # Wide base so it doesn't slide / tip when you press
FOOT_D = 52.0
FOOT_T = 3.0              # Foot thickness. Tip: stick rubber feet or a coin/washer inside for weight.
LIP_CLEARANCE = 0.25      # Gap between lid lip and body. Raise to 0.35 if the lid is too tight.
LIP_H = 3.0               # How far the lid lip goes into the body

BODY_H = WALL + BUTTON_DEPTH_BELOW_LID + 4.0   # outside height of the body above the foot


def build():
    # Body: hollow box, open at the top, standing on a wide foot.
    body = s3d.box("body", BODY_W, BODY_D, BODY_H)
    s3d.shell(body, WALL, open="top")
    # Wire hole through the back (+Y) wall.
    back = body.face("+Y")
    s3d.hole(body, WIRE_HOLE_D, on=back.move(y=WIRE_HOLE_HEIGHT + WALL), depth=WALL + 1)
    # Foot, then lift the body onto it and fuse.
    foot = s3d.extrude("foot", s3d.rect(FOOT_W, FOOT_D, r=5), FOOT_T)
    s3d.at(body, z=FOOT_T)
    s3d.join(foot, body)
    body = foot
    s3d.fillet(body, 1.0, edges="bottom")

    # Lid: flat plate with a hole, plus a ring-shaped lip underneath so it plugs in.
    # Built plate-down for printing: lip points UP, so no supports needed.
    lid = s3d.extrude("lid", s3d.rect(BODY_W, BODY_D, r=1), LID_T)
    inner_w = BODY_W - 2 * WALL - 2 * LIP_CLEARANCE
    inner_d = BODY_D - 2 * WALL - 2 * LIP_CLEARANCE
    lip = s3d.at(s3d.extrude("lip", s3d.rect(inner_w, inner_d), LIP_H), z=LID_T)
    s3d.join(lid, lip)
    lid_final = lid
    # Button hole through plate and lip, then hollow the lip out so the button body has room.
    s3d.hole(lid_final, BUTTON_HOLE_D)
    s3d.pocket(lid_final, s3d.rect(inner_w - 2 * WALL, inner_d - 2 * WALL), depth=LIP_H, on=lid_final.face("top"))
    return body, lid_final


if __name__ == "__main__":
    body, lid = build()
    # Preview scene: lid sits next to the body (the lid is flipped over for real fit, see README).
    s3d.at(lid, x=FOOT_W / 2 + BODY_W / 2 + 8)
    export_all("talk_button", {"talk_button_body": body, "talk_button_lid": lid},
               s3d.group("talk_button", body, lid))
    render_png(OUT / "talk_button.png")
    print("done")
