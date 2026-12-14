"""Kid scores a goal — 100% procedural Blender scene (headless).

Two low-poly characters (kid striker in red, keeper in blue) on a green
pitch with a goal (posts, crossbar, net). Timeline (300f @ 30fps = 10s):
  f1-60    kid dribbles toward goal, ball at his feet
  f60-90   wind-up + kick (right leg swings, ball launches)
  f90-150  ball flies top-left into the net, keeper dives the wrong way
  f150-300 kid celebrates (arms up, little hops), ball rests in net

Run: blender --background --python football.py -- --out out/frame_
CI passes --frames START END for chunked PNG renders.
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector


def parse_args():
    argv = sys.argv
    argv = argv[argv.index("--") + 1:] if "--" in argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--out", default="out/frame_")
    p.add_argument("--res-x", type=int, default=540)
    p.add_argument("--res-y", type=int, default=960)
    p.add_argument("--frames", type=int, nargs=2, default=None)
    p.add_argument("--frame", type=int, default=None)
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


def mat(name, color, metallic=0.0, roughness=0.6, emission=None, strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1.0)
    b.inputs["Metallic"].default_value = metallic
    b.inputs["Roughness"].default_value = roughness
    if emission is not None:
        b.inputs["Emission Color"].default_value = (*emission, 1.0)
        b.inputs["Emission Strength"].default_value = strength
    return m


def box(name, loc, dims, material, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    o = bpy.context.active_object
    o.name = name
    o.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if material:
        o.data.materials.append(material)
    if bevel > 0:
        mod = o.modifiers.new("bev", "BEVEL")
        mod.width = bevel
        mod.segments = 2
    return o


def cyl(name, loc, radius, depth, material, verts=20, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=verts, radius=radius, depth=depth, location=loc, rotation=rot)
    o = bpy.context.active_object
    o.name = name
    bpy.ops.object.shade_smooth()
    if material:
        o.data.materials.append(material)
    return o


def sph(name, loc, radius, material, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=24, ring_count=16, radius=radius, location=loc)
    o = bpy.context.active_object
    o.name = name
    o.scale = scale
    bpy.ops.object.shade_smooth()
    if material:
        o.data.materials.append(material)
    return o


def empty(name, loc):
    o = bpy.data.objects.new(name, None)
    o.location = loc
    bpy.context.collection.objects.link(o)
    return o


def parent(child, par):
    # Preserve world transform without matrix_parent_inverse tricks:
    # world = par.matrix_world @ basis. Snapshot child world, parent it,
    # then set basis (loc/rot/scale) to the relative transform.
    from mathutils import Matrix
    bpy.context.view_layer.update()  # data-API objects have stale identity matrix_world until update
    mw = child.matrix_world.copy()
    child.parent = par
    child.matrix_parent_inverse = Matrix.Identity(4)
    rel = par.matrix_world.inverted() @ mw
    loc, rot, scl = rel.decompose()
    child.location = loc
    child.rotation_euler = rot.to_euler()
    child.scale = scl


def key_loc(o, f, loc):
    o.location = loc
    o.keyframe_insert("location", frame=f)


def key_rot(o, f, rot):
    o.rotation_euler = rot
    o.keyframe_insert("rotation_euler", frame=f)


def key_scale(o, f, s):
    o.scale = s
    o.keyframe_insert("scale", frame=f)


def smooth(obj):
    if obj.animation_data and obj.animation_data.action:
        for fc in obj.animation_data.action.fcurves:
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"


def make_kid(prefix, shirt, shorts, skin, hair, sock):
    """Low-poly kid ~1.2m tall. Root empty at ground; x = facing, swing about Y.

    All parts are created at ABSOLUTE world coords and parented ONLY to root
    (relative TRS preserved). Limbs are single meshes whose origin sits at the
    joint, so rotating the mesh alone animates the limb -- no nested empties.
    """
    mats = {
        "skin": mat(prefix + "Skin", skin, roughness=0.65),
        "shirt": mat(prefix + "Shirt", shirt, roughness=0.7),
        "shorts": mat(prefix + "Shorts", shorts, roughness=0.7),
        "hair": mat(prefix + "Hair", hair, roughness=0.8),
        "sock": mat(prefix + "Sock", sock, roughness=0.7),
        "shoe": mat(prefix + "Shoe", (0.08, 0.08, 0.1), roughness=0.5),
        "dark": mat(prefix + "Dark", (0.05, 0.05, 0.05), roughness=0.6),
    }
    root = empty(prefix + "Root", (0, 0, 0))

    def par(o):
        parent(o, root)
        return o

    # legs: thigh mesh origin at hip (0, +/-0.09, 0.62), hangs down -Z, origin at top.
    # shin mesh origin at knee (0, +/-0.09, 0.32), hangs down.
    def leg(side, yoff):
        thigh = cyl(prefix + "Thigh" + side, (0, yoff, 0.47), 0.075, 0.30, mats["shorts"])
        # shift geometry so origin == hip height (0.62): move mesh verts down 0.15
        thigh.data.transform(__import__("mathutils").Matrix.Translation((0, 0, -0.15)))
        thigh.location = (0, yoff, 0.62)
        par(thigh)
        shin = cyl(prefix + "Shin" + side, (0, yoff, 0.18), 0.055, 0.28, mats["sock"])
        shin.data.transform(__import__("mathutils").Matrix.Translation((0, 0, -0.14)))
        shin.location = (0, yoff, 0.32)
        parent(shin, thigh)
        shoe = box(prefix + "Shoe" + side, (0.05, yoff, 0.05), (0.20, 0.09, 0.07),
                   mats["shoe"], bevel=0.02)
        parent(shoe, shin)
        return thigh, shin

    thighL, shinL = leg("L", 0.09)
    thighR, shinR = leg("R", -0.09)

    torso = box(prefix + "Torso", (0, 0, 0.90), (0.24, 0.34, 0.44), mats["shirt"], bevel=0.04)
    par(torso)
    shorts_blk = box(prefix + "ShortsBlk", (0, 0, 0.64), (0.26, 0.36, 0.14), mats["shorts"], bevel=0.03)
    par(shorts_blk)

    # arms: upper-arm mesh origin at shoulder (0, +/-0.21, 1.08); forearm origin at elbow z=0.82
    def arm(side, yoff):
        up = cyl(prefix + "UpArm" + side, (0, yoff, 0.95), 0.06, 0.28, mats["shirt"])
        up.data.transform(__import__("mathutils").Matrix.Translation((0, 0, -0.13)))
        up.location = (0, yoff, 1.08)
        par(up)
        fo = cyl(prefix + "FoArm" + side, (0, yoff, 0.70), 0.05, 0.26, mats["skin"])
        fo.data.transform(__import__("mathutils").Matrix.Translation((0, 0, -0.12)))
        fo.location = (0, yoff, 0.82)
        parent(fo, up)
        hand = sph(prefix + "Hand" + side, (0, yoff, 0.56), 0.055, mats["skin"])
        parent(hand, fo)
        return up, fo

    upL, foL = arm("L", 0.21)
    upR, foR = arm("R", -0.21)

    head = sph(prefix + "Head", (0, 0, 1.32), 0.16, mats["skin"])
    par(head)
    hairm = sph(prefix + "Hair", (-0.02, 0, 1.40), 0.165, mats["hair"], scale=(1, 1, 0.75))
    par(hairm)
    for si, sgn in enumerate((1, -1)):
        eye = sph(prefix + f"Eye{si}", (0.145, 0.06 * sgn, 1.34), 0.018, mats["dark"])
        par(eye)

    return {
        "root": root,
        "hipL": thighL, "hipR": thighR, "kneeL": shinL, "kneeR": shinR,
        "shL": upL, "shR": upR, "elL": foL, "elR": foR,
    }


def gait(kid, f0, f1, phase=0.0, amp=0.55, knee_amp=0.7):
    """Run-cycle keys on hips/knees/arms between frames f0..f1 (every 6f)."""
    for f in range(f0, f1 + 1, 6):
        ph = phase + (f - f0) / 6.0 * (math.pi / 2.0)
        sL, sR = math.sin(ph), math.sin(ph + math.pi)
        key_rot(kid["hipL"], f, (0, amp * sL, 0))
        key_rot(kid["hipR"], f, (0, amp * sR, 0))
        key_rot(kid["kneeL"], f, (0, -knee_amp * max(0.0, -sL), 0))
        key_rot(kid["kneeR"], f, (0, -knee_amp * max(0.0, -sR), 0))
        key_rot(kid["shL"], f, (0.12, -0.45 * sL, 0))
        key_rot(kid["shR"], f, (-0.12, -0.45 * sR, 0))
        key_rot(kid["elL"], f, (0, -0.5 - 0.2 * sL, 0))
        key_rot(kid["elR"], f, (0, -0.5 - 0.2 * sR, 0))


def idle_pose(kid, f, arm_z=0.15):
    for k in ("hipL", "hipR", "kneeL", "kneeR"):
        key_rot(kid[k], f, (0, 0, 0))
    key_rot(kid["shL"], f, (arm_z, 0, 0))
    key_rot(kid["shR"], f, (-arm_z, 0, 0))
    key_rot(kid["elL"], f, (0, -0.25, 0))
    key_rot(kid["elR"], f, (0, -0.25, 0))


def main():
    args = parse_args()
    clear_scene()
    scene = bpy.context.scene
    scene.render.fps = 30
    scene.frame_start, scene.frame_end = 1, 300

    m_white = mat("White", (0.95, 0.95, 0.95), roughness=0.35)
    m_net = mat("Net", (0.85, 0.88, 0.9), roughness=0.8)

    # ---------- pitch ----------
    grass = mat("Grass", (0.12, 0.45, 0.14), roughness=0.9)
    pitch = box("Pitch", (-1, 0, -0.06), (34, 20, 0.12), grass)
    # mowing stripes (slightly lighter bands along x)
    stripe = mat("GrassStripe", (0.16, 0.52, 0.18), roughness=0.9)
    for i in range(8):
        box(f"Stripe{i}", (-16 + i * 4.4, 0, 0.005), (2.2, 20, 0.01), stripe)
    # white pitch lines
    line = mat("Line", (0.95, 0.95, 0.95), roughness=0.6)
    box("PenaltySpotLine", (3.0, -3.4, 0.012), (0.12, 6.8, 0.012), line)
    box("GoalLine", (8.0, 0, 0.012), (0.12, 7.0, 0.012), line)

    # ---------- goal at x=8, opening faces -x ----------
    goal_z = 1.9
    half = 2.4  # half-width (opening 4.8m wide)
    for s in (1, -1):
        cyl(f"Post{s}", (8.0, s * half, goal_z / 2), 0.06, goal_z, m_white)
    cyl("Crossbar", (8.0, 0, goal_z), 0.06, half * 2 + 0.12, m_white, rot=(math.pi / 2, 0, 0))
    # net: back panel + two side panels + top sloping panel (translucent)
    net_mat = m_net
    net_mat.blend_method = "BLEND" if hasattr(net_mat, "blend_method") else net_mat.blend_method
    try:
        net_mat.surface_render_method = "BLENDED"
    except Exception:
        pass
    bsdf = net_mat.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Alpha"].default_value = 0.35
    back = box("NetBack", (9.1, 0, goal_z / 2), (0.02, half * 2, goal_z), net_mat)
    for s in (1, -1):
        box(f"NetSide{s}", (8.55, s * half, goal_z / 2), (1.1, 0.02, goal_z), net_mat)
    top = box("NetTop", (8.55, 0, goal_z - 0.05), (1.1, half * 2, 0.02), net_mat)
    # stanchions
    for s in (1, -1):
        cyl(f"Stanch{s}", (9.1, s * half, goal_z / 2), 0.03, goal_z, m_white)

    # ---------- ball ----------
    ball_mat = mat("Ball", (0.92, 0.92, 0.92), roughness=0.35)
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=24, radius=0.16, location=(0, 0, 0.16))
    ball = bpy.context.active_object
    ball.name = "Ball"
    bpy.ops.object.shade_smooth()
    ball.data.materials.append(ball_mat)
    patch_mat = mat("Patch", (0.05, 0.05, 0.08), roughness=0.4)
    for i in range(6):
        th = i * math.pi / 3.0
        p = sph(f"Patch{i}", (0.13 * math.cos(th), 0.13 * math.sin(th), 0.07 * ((i % 3) - 1)),
                0.055, patch_mat, scale=(0.6, 0.6, 0.6))
        parent(p, ball)

    # ---------- kid ----------
    kid = make_kid("Kid", (0.85, 0.12, 0.12), (0.95, 0.95, 0.95), (0.98, 0.76, 0.58),
                   (0.35, 0.2, 0.1), (0.85, 0.12, 0.12))
    # kid faces +x (goal). Dribble from x=-4 to x=1.6, slight weave in y.
    dribble_pts = [(-4.0, -0.6), (-2.0, 0.4), (0.2, -0.3), (1.6, 0.15)]
    for f in range(1, 61, 6):
        t = (f - 1) / 59.0
        x = dribble_pts[0][0] + (dribble_pts[-1][0] - dribble_pts[0][0]) * t
        # interpolate y through waypoints roughly
        seg = min(2, int(t * 3))
        lt = t * 3 - seg
        y0, y1 = dribble_pts[seg][1], dribble_pts[seg + 1][1]
        y = y0 + (y1 - y0) * lt
        z = abs(math.sin((f - 1) / 6.0 * math.pi / 2.0)) * 0.05
        key_loc(kid["root"], f, (x, y, z))
    key_loc(kid["root"], 66, (1.75, 0.15, 0.0))   # plant for the shot
    key_loc(kid["root"], 300, (1.75, 0.15, 0.0))
    gait(kid, 1, 60, phase=0.4, amp=0.6)
    # wind-up: right leg back (f66-78), swing through (f84), follow-through (f90)
    key_rot(kid["hipR"], 66, (0, 0.15, 0)); key_rot(kid["kneeR"], 66, (0, -0.3, 0))
    key_rot(kid["hipR"], 78, (0, -0.7, 0)); key_rot(kid["kneeR"], 78, (0, -1.5, 0))
    key_rot(kid["hipR"], 84, (0, 0.9, 0)); key_rot(kid["kneeR"], 84, (0, -0.15, 0))
    key_rot(kid["hipR"], 96, (0, 0.55, 0)); key_rot(kid["kneeR"], 96, (0, -0.5, 0))
    key_rot(kid["hipL"], 84, (0, 0.1, 0)); key_rot(kid["kneeL"], 84, (0, -0.2, 0))
    # celebration: arms up f150+, little hops f150-300
    for f in range(120, 151, 10):
        key_rot(kid["shL"], f, (0.3, 0, 0)); key_rot(kid["shR"], f, (-0.3, 0, 0))
    key_rot(kid["shL"], 150, (2.6, 0, 0)); key_rot(kid["shR"], 150, (-2.6, 0, 0))
    key_rot(kid["shL"], 300, (2.6, 0, 0)); key_rot(kid["shR"], 300, (-2.6, 0, 0))
    key_rot(kid["elL"], 150, (0, -0.15, 0)); key_rot(kid["elR"], 150, (0, -0.15, 0))
    for f in range(150, 301, 15):
        hop = 0.12 if ((f - 150) // 15) % 2 == 0 else 0.0
        key_loc(kid["root"], f, (1.75, 0.15, hop))

    # ---------- ball animation ----------
    # dribble: ball just ahead of kid's right foot, small bounces
    for f in range(1, 61, 6):
        t = (f - 1) / 59.0
        kx = -4.0 + (1.6 + 4.0) * t
        seg = min(2, int(t * 3)); lt = t * 3 - seg
        ky = dribble_pts[seg][1] + (dribble_pts[seg + 1][1] - dribble_pts[seg][1]) * lt
        bounce = 0.16 + abs(math.sin((f - 1) / 6.0 * math.pi / 2.0 + 0.8)) * 0.08
        key_loc(ball, f, (kx + 0.45, ky - 0.15, bounce))
    key_loc(ball, 78, (2.35, 0.0, 0.16))     # set for the strike
    key_loc(ball, 84, (2.45, 0.0, 0.25))     # contact
    # flight: top-left corner of goal (x 8.0+, y -1.6, z ~1.6), ease with gravity sag
    for f, (bx, by, bz) in [(96, (4.2, -0.5, 0.9)), (108, (6.0, -1.1, 1.35)),
                            (120, (7.6, -1.5, 1.6)), (132, (8.35, -1.6, 1.5)),
                            (144, (8.85, -1.62, 1.1))]:
        key_loc(ball, f, (bx, by, bz))
    key_loc(ball, 300, (8.95, -1.62, 0.35))  # settle in net bottom
    # spin while flying
    key_rot(ball, 84, (0, 0, 0))
    key_rot(ball, 144, (math.radians(720), math.radians(180), math.radians(360)))
    key_rot(ball, 300, (math.radians(720), math.radians(180), math.radians(360)))

    # ---------- keeper (blue) ----------
    keeper = make_kid("Keep", (0.12, 0.3, 0.9), (0.1, 0.1, 0.12), (0.72, 0.5, 0.36),
                      (0.08, 0.06, 0.05), (0.12, 0.3, 0.9))
    key_loc(keeper["root"], 1, (7.6, 0.2, 0))
    key_loc(keeper["root"], 84, (7.6, 0.2, 0))
    key_rot(keeper["root"], 1, (0, 0, math.pi))     # face the kid (-x)
    key_rot(keeper["root"], 84, (0, 0, math.pi))
    # ready stance: knees bent, arms out
    for f in (84, 96):
        key_rot(keeper["kneeL"], f, (0, -0.45, 0)); key_rot(keeper["kneeR"], f, (0, -0.45, 0))
        key_rot(keeper["hipL"], f, (0, 0.3, 0)); key_rot(keeper["hipR"], f, (0, 0.3, 0))
        key_rot(keeper["shL"], f, (0.9, 0, 0)); key_rot(keeper["shR"], f, (-0.9, 0, 0))
    # WRONG-WAY dive: launched toward +y (his right), ball goes -y corner
    key_loc(keeper["root"], 108, (7.55, 1.15, 0.55))
    key_rot(keeper["root"], 108, (0, -0.7, math.pi))
    key_loc(keeper["root"], 132, (7.6, 1.7, 0.05))
    key_rot(keeper["root"], 132, (0, -1.35, math.pi))
    # scramble up, dejected
    key_loc(keeper["root"], 180, (7.6, 1.7, 0))
    key_rot(keeper["root"], 180, (0, -0.4, math.pi))
    key_loc(keeper["root"], 300, (7.6, 1.2, 0))
    key_rot(keeper["root"], 300, (0.25, 0, math.pi))  # head-down slump vs kid

    # ---------- lights / world / camera ----------
    world = bpy.data.worlds.new("World") if not bpy.data.worlds else bpy.data.worlds[0]
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.45, 0.65, 0.95, 1.0)
    bg.inputs[1].default_value = 0.7

    def sun(name, loc, rot, energy, color):
        d = bpy.data.lights.new(name, "SUN")
        d.energy, d.color = energy, color
        o = bpy.data.objects.new(name, d)
        o.location, o.rotation_euler = loc, rot
        bpy.context.collection.objects.link(o)
        return o

    sun("Sun", (2, -4, 10), (math.radians(50), 0, math.radians(25)), 4.0, (1.0, 0.95, 0.88))
    fill = bpy.data.lights.new("Fill", "POINT")
    fill.energy, fill.color = 300, (0.7, 0.85, 1.0)
    fo = bpy.data.objects.new("Fill", fill)
    fo.location = (-6, -3, 4)
    bpy.context.collection.objects.link(fo)

    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 42
    cam = bpy.data.objects.new("Camera", cam_data)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    target = empty("CamTarget", (2.0, 0.2, 0.8))
    con = cam.constraints.new("TRACK_TO")
    con.target, con.track_axis, con.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"

    # low sideline broadcast angle, slow pan right following play
    key_loc(cam, 1, (-2.4, -8.4, 1.6))
    key_loc(cam, 90, (0.0, -8.6, 1.5))
    key_loc(cam, 150, (1.6, -8.8, 1.7))
    key_loc(cam, 210, (2.0, -8.4, 1.6))
    key_loc(cam, 300, (2.0, -8.2, 1.6))
    key_loc(target, 1, (-1.2, 0.0, 0.6))
    key_loc(target, 90, (1.9, 0.0, 0.65))
    key_loc(target, 144, (4.0, -0.2, 0.85))
    key_loc(target, 210, (2.8, 0.0, 0.75))
    key_loc(target, 300, (2.4, 0.0, 0.75))

    for o in [kid["root"], keeper["root"], ball, cam, target,
              kid["hipL"], kid["hipR"], kid["kneeL"], kid["kneeR"],
              kid["shL"], kid["shR"], kid["elL"], kid["elR"],
              keeper["hipL"], keeper["hipR"], keeper["kneeL"], keeper["kneeR"],
              keeper["shL"], keeper["shR"]]:
        smooth(o)

    # ---------- render ----------
    scene.render.resolution_x, scene.render.resolution_y = args.res_x, args.res_y
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    if args.engine == "CYCLES":
        scene.render.engine = "CYCLES"
        c = scene.cycles
        c.samples, c.use_denoising, c.device = args.samples, True, "CPU"
        c.use_adaptive_sampling = True
        c.adaptive_threshold = 0.05
    else:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    scene.view_settings.view_transform = "AgX"

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(out)
    if args.frames:
        scene.frame_start, scene.frame_end = args.frames
        bpy.ops.render.render(animation=True)
    elif args.frame is not None:
        scene.frame_set(args.frame)
        bpy.ops.render.render(write_still=True)
    else:
        scene.frame_set(1)
        bpy.ops.render.render(write_still=True)
    print(f"[football] done -> {out} frames={args.frames} single={args.frame}")


if __name__ == "__main__":
    main()
