"""Rick3D-style scene, built 100% in Blender Python (headless).

A torus knot hero on a starfield, orbited by three emissive spheres, with a
slow camera dolly/tilt. Everything is procedural — no external assets.

Run locally:  blender --background --python scene.py -- --out out/test-frame
In CI the workflow passes --frames START END and renders PNG frames into
out/chunk-<i>/ which are later stitched with ffmpeg.
"""
import argparse
import math
import random
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = []
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="out/test-frame")
    p.add_argument("--res-x", type=int, default=540)
    p.add_argument("--res-y", type=int, default=960)
    p.add_argument("--frames", type=int, nargs=2, default=None,
                   help="START END frame range to render (inclusive)")
    p.add_argument("--frame", type=int, default=None, help="single frame")
    p.add_argument("--samples", type=int, default=32)
    p.add_argument("--engine", default="CYCLES", choices=["CYCLES", "BLENDER_EEVEE_NEXT"])
    return p.parse_args(argv)


def clear_scene():
    bpy.ops.object.select_all(action="SELECT")
    bpy.ops.object.delete()
    for block in (bpy.data.meshes, bpy.data.curves, bpy.data.materials,
                  bpy.data.cameras, bpy.data.lights):
        for item in list(block):
            block.remove(item)


def make_material(name, base_color, metallic=0.0, roughness=0.4,
                  emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Roughness"].default_value = roughness
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return mat


def torus_knot_points(p=2, q=3, radius=1.0, tube=0.12, segments=420):
    pts = []
    for i in range(segments + 1):
        t = (i / segments) * 2 * math.pi
        r = radius * (0.65 + 0.35 * math.cos(q * t))
        x = r * math.cos(p * t)
        y = r * math.sin(p * t)
        z = radius * 0.35 * math.sin(q * t)
        pts.append(Vector((x, y, z)))
    return pts


def build_curve(name, points, radius, material, bevel_resolution=3):
    curve = bpy.data.curves.new(name, "CURVE")
    curve.dimensions = "3D"
    curve.resolution_u = 2
    curve.bevel_depth = radius
    curve.bevel_resolution = bevel_resolution
    curve.twist_mode = "Z_UP"
    spline = curve.splines.new("POLY")
    spline.points.add(len(points) - 1)
    for pt, co in zip(spline.points, points):
        pt.co = (*co, 1.0)
    spline.use_cyclic_u = True
    obj = bpy.data.objects.new(name, curve)
    bpy.context.collection.objects.link(obj)
    if material:
        curve.materials.append(material)
    return obj


def add_sphere(name, location, radius, material):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=32, ring_count=16, radius=radius, location=location)
    obj = bpy.context.active_object
    obj.name = name
    bpy.ops.object.shade_smooth()
    if material:
        obj.data.materials.append(material)
    return obj


def add_point_light(name, location, color, energy):
    data = bpy.data.lights.new(name, "POINT")
    data.color = color
    data.energy = energy
    obj = bpy.data.objects.new(name, data)
    obj.location = location
    bpy.context.collection.objects.link(obj)
    return obj


def key(obj, frame, location=None, rotation=None, scale=None):
    if location is not None:
        obj.location = location
        obj.keyframe_insert("location", frame=frame)
    if rotation is not None:
        obj.rotation_euler = rotation
        obj.keyframe_insert("rotation_euler", frame=frame)
    if scale is not None:
        obj.scale = scale
        obj.keyframe_insert("scale", frame=frame)


def main():
    args = parse_args()
    clear_scene()

    scene = bpy.context.scene
    scene.render.fps = 30
    scene.frame_start = 1
    scene.frame_end = 300

    # --- materials -------------------------------------------------------
    hero_mat = make_material("HeroGold", (1.0, 0.62, 0.18), metallic=0.65, roughness=0.28,
                             emission=(0.45, 0.22, 0.03), emission_strength=0.35)
    orb_mats = [
        make_material("OrbCyan", (0.05, 0.15, 0.2), roughness=0.3,
                      emission=(0.1, 0.8, 1.0), emission_strength=3.0),
        make_material("OrbMagenta", (0.2, 0.05, 0.15), roughness=0.3,
                      emission=(1.0, 0.2, 0.7), emission_strength=3.0),
        make_material("OrbAmber", (0.2, 0.1, 0.02), roughness=0.3,
                      emission=(1.0, 0.65, 0.1), emission_strength=3.0),
    ]
    star_mat = make_material("Star", (1.0, 1.0, 1.0), emission=(1.0, 1.0, 1.0),
                             emission_strength=2.0)

    # --- world -----------------------------------------------------------
    world = bpy.data.worlds.new("World") if not bpy.data.worlds else bpy.data.worlds[0]
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.008, 0.012, 0.03, 1.0)
    bg.inputs[1].default_value = 0.9

    # --- hero torus knot -------------------------------------------------
    hero = build_curve("HeroKnot", torus_knot_points(), 0.15, hero_mat)
    hero.rotation_euler = (math.radians(65), 0, 0)
    hero.scale = (1.35, 1.35, 1.35)
    # spin + gentle bob
    key(hero, 1, rotation=(math.radians(65), 0, 0), location=(0, 0, 0), scale=(1.35, 1.35, 1.35))
    key(hero, 300, rotation=(math.radians(65), 0, math.radians(360)),
        location=(0, 0, 0.25), scale=(1.35, 1.35, 1.35))
    key(hero, 150, location=(0, 0, -0.15), scale=(1.45, 1.45, 1.45))

    # --- orbiting spheres ------------------------------------------------
    orbiters = []
    for i, (radius, speed, phase) in enumerate(
            [(1.85, 1.0, 0.0), (2.25, -0.7, 2.1), (2.65, 0.5, 4.2)]):
        orb = add_sphere(f"Orb{i}", (0, 0, 0), 0.18, orb_mats[i])
        orbiters.append((orb, radius, speed, phase))

    for frame in range(1, 301, 30):
        t = (frame - 1) / 299.0
        for orb, radius, speed, phase in orbiters:
            ang = phase + speed * t * 2 * math.pi
            z = 0.45 * math.sin(ang * 1.3 + phase)
            orb.location = (radius * math.cos(ang), radius * math.sin(ang), z)
            orb.keyframe_insert("location", frame=frame)

    # --- starfield -------------------------------------------------------
    rng = random.Random(42)
    for i in range(120):
        theta = rng.uniform(0, 2 * math.pi)
        phi = math.acos(rng.uniform(-1, 1))
        r = rng.uniform(9, 16)
        loc = (r * math.sin(phi) * math.cos(theta),
               r * math.sin(phi) * math.sin(theta),
               r * math.cos(phi))
        add_sphere(f"Star{i:03d}", loc, rng.uniform(0.03, 0.09), star_mat)

    # --- lights ----------------------------------------------------------
    add_point_light("KeyLight", (4, -3, 5), (1.0, 0.85, 0.7), 1800)
    add_point_light("FillLight", (-5, 2, 2), (0.4, 0.6, 1.0), 700)
    add_point_light("RimLight", (0, 5, -3), (1.0, 0.5, 0.9), 900)

    # --- camera ----------------------------------------------------------
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 50
    cam = bpy.data.objects.new("Camera", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    # simple look-at via track-to constraint aimed at hero holder (origin)
    target = bpy.data.objects.new("CamTarget", None)
    bpy.context.collection.objects.link(target)
    con = cam.constraints.new("TRACK_TO")
    con.target = target
    con.track_axis = "TRACK_NEGATIVE_Z"
    con.up_axis = "UP_Y"

    end_pos = Vector((1.1, -6.4, 1.8))
    start_pos = Vector((0.0, -7.6, 1.0))
    key(cam, 1, location=start_pos, rotation=(math.radians(90), 0, 0))
    key(cam, 300, location=end_pos, rotation=(math.radians(90), 0, 0))

    # smooth interpolation everywhere
    for obj in [hero, cam] + [o for o, *_ in orbiters]:
        if obj.animation_data and obj.animation_data.action:
            for fc in obj.animation_data.action.fcurves:
                for kp in fc.keyframe_points:
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = "AUTO_CLAMPED"
                    kp.handle_right_type = "AUTO_CLAMPED"

    # --- render settings -------------------------------------------------
    scene.render.resolution_x = args.res_x
    scene.render.resolution_y = args.res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.film_transparent = False

    if args.engine == "CYCLES":
        scene.render.engine = "CYCLES"
        cycles = scene.cycles
        cycles.samples = args.samples
        cycles.use_denoising = True
        cycles.device = "CPU"
        cycles.use_adaptive_sampling = True
        cycles.adaptive_threshold = 0.05
    else:
        scene.render.engine = "BLENDER_EEVEE_NEXT"

    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "None"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out)

    if args.frames:
        start, end = args.frames
        scene.frame_start = start
        scene.frame_end = end
        # Blender appends the frame number to filepath; keep the stem so
        # frames land at out/chunk-N/frame_0001.png etc.
        scene.render.filepath = str(out)
        bpy.ops.render.render(animation=True)
    elif args.frame is not None:
        scene.frame_set(args.frame)
        bpy.ops.render.render(write_still=True)
    else:
        scene.frame_set(1)
        bpy.ops.render.render(write_still=True)

    print(f"[scene] done -> {out} frames={args.frames} single={args.frame}")


if __name__ == "__main__":
    main()
