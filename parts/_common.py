"""Shared export + preview helpers for the Pi Hub parts."""
import math
from pathlib import Path

import sand3d as s3d

OUT = Path(__file__).parent / "out"


def export_all(name, printable_parts, preview_root):
    """GLB of the preview scene, then one STL per printable part, in mm.

    sand3d exports in metres, so the model is scaled x1000 before the STL
    export to make 1 STL unit = 1 mm (what slicers assume).
    The GLB is written first, at the real (metre) scale.
    """
    OUT.mkdir(exist_ok=True)
    s3d.export(preview_root, str(OUT / f"{name}.glb"))
    for fname, part in printable_parts.items():
        s3d.scale(part, 1000)
        s3d.export(part, str(OUT / f"{fname}.stl"))
        s3d.scale(part, 0.001)


def render_png(path, size=(1000, 800), azimuth=35, elevation=28):
    """Headless Blender render (Workbench engine) of whatever is in the scene."""
    import bpy
    from mathutils import Vector

    objs = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    pts = [o.matrix_world @ Vector(c) for o in objs for c in o.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    centre, diag = (lo + hi) / 2, (hi - lo).length

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_WORKBENCH"
    scene.render.resolution_x, scene.render.resolution_y = size
    scene.render.filepath = str(path)
    scene.render.image_settings.file_format = "PNG"
    scene.display.shading.light = "STUDIO"
    scene.display.shading.color_type = "OBJECT"
    scene.display.shading.show_cavity = True
    scene.world = scene.world or bpy.data.worlds.new("w")
    scene.world.color = (0.92, 0.92, 0.94)

    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    az, el, dist = math.radians(azimuth), math.radians(elevation), diag * 1.6
    cam.location = centre + Vector((
        dist * math.cos(el) * math.sin(az),
        -dist * math.cos(el) * math.cos(az),
        dist * math.sin(el)))
    cam.rotation_euler = (centre - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.ops.render.render(write_still=True)
