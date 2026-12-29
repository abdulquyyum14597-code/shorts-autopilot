"""Draws the frames of one skit in Blender. Started by make.py: blender -b -P scene3d.py -- FOLDER

FOLDER/plan.json holds the scene name and, for every frame, what make.py's state() returned.
Pictures already in FOLDER are kept, so an interrupted render carries on where it stopped.
"""
import json
import math
import sys
from pathlib import Path

import bpy

U, GROUND = 1 / 300, 1400  # script pixels to Blender units
folder = Path(sys.argv[sys.argv.index("--") + 1])
plan = json.loads((folder / "plan.json").read_text("utf-8"))
bpy.ops.wm.read_factory_settings(use_empty=True)
S = bpy.context.scene


# ---------- modelling helpers ----------
def linear(h):
    vals = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return [v / 12.92 if v < .04 else ((v + .055) / 1.055) ** 2.4 for v in vals] + [1]


def mat(color, rough=.55, glow=0, clay=True):
    m = bpy.data.materials.new("m")
    m.use_nodes = True
    n, p = m.node_tree, m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = linear(color)
    p.inputs["Roughness"].default_value = rough
    if glow:
        p.inputs["Emission Color"].default_value = linear(color)
        p.inputs["Emission Strength"].default_value = glow
    if clay:  # soft dents, like modelling clay
        noise, bump = n.nodes.new("ShaderNodeTexNoise"), n.nodes.new("ShaderNodeBump")
        noise.inputs["Scale"].default_value = 5
        bump.inputs["Strength"].default_value = .18
        n.links.new(noise.outputs[0], bump.inputs["Height"])
        n.links.new(bump.outputs[0], p.inputs["Normal"])
    return m


def finish(ob, m, parent, smooth=True):
    ob.data.materials.append(m)
    ob.parent = parent
    if smooth:
        for f in ob.data.polygons:
            f.use_smooth = True
    return ob


def ball(m, parent, at, size, stretch=0, cut=False):
    """A sphere. stretch pulls the top up into a capsule; cut keeps only the top half."""
    bpy.ops.mesh.primitive_uv_sphere_add(segments=40, ring_count=24, radius=1)
    ob = bpy.context.object
    if cut:
        import bmesh
        b = bmesh.new(); b.from_mesh(ob.data)
        bmesh.ops.delete(b, geom=[v for v in b.verts if v.co.z < -.01], context="VERTS")
        b.to_mesh(ob.data); b.free()
    for v in ob.data.vertices:
        v.co = [v.co[i] * size[i] for i in range(3)]
        if stretch and v.co.z > 0:
            v.co.z += stretch
    ob.location = at
    return finish(ob, m, parent)


def block(m, at, size, parent=None, round=.05):
    bpy.ops.mesh.primitive_cube_add(size=1)
    ob = bpy.context.object
    for v in ob.data.vertices:
        v.co = [v.co[i] * size[i] for i in range(3)]
    ob.location = at
    if round:
        b = ob.modifiers.new("b", "BEVEL"); b.width, b.segments = round, 4
    return finish(ob, m, parent)


def tube(m, parent, points, thick):
    cu = bpy.data.curves.new("c", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.use_fill_caps, cu.resolution_u = "3D", thick, True, 8
    cu.splines.new("NURBS").points.add(points - 1)
    cu.splines[0].use_endpoint_u, cu.splines[0].order_u = True, 3
    ob = bpy.data.objects.new("c", cu)
    S.collection.objects.link(ob)
    cu.materials.append(m)
    ob.parent = parent
    return ob


def bend(ob, *pts):
    for p, co in zip(ob.data.splines[0].points, pts):
        p.co = (*co, 1)


def empty(parent=None):
    ob = bpy.data.objects.new("e", None)
    S.collection.objects.link(ob)
    ob.parent = parent
    return ob


# ---------- characters ----------
def person(a):
    skin, reaper = mat(a["color"]), a.get("extra") == "reaper"
    dark, white, mouth = mat("#120d18", .25, clay=False), mat("#ffffff", .2, clay=False), mat("#5a0d18", .5, clay=False)
    root = empty()
    body = empty(root)
    p = {"root": root, "body": body, "reaper": reaper}
    face = mat("#efe6d2") if reaper else skin
    if reaper:
        ball(skin, body, (0, 0, .5), (.5, .42, .5), .5)
        ball(skin, body, (0, .05, 1.0), (.47, .43, .42), .12)
        ball(face, body, (0, -.2, .95), (.37, .25, .4))
    else:
        ball(skin, body, (0, 0, .52), (.4, .36, .38), .4)
    fy = -.4 if reaper else -.31
    p["eyes"] = []
    for s in (-1, 1):
        eye = empty(body)
        eye.location = (s * .155, fy, 1.03 if reaper else .95)
        w = ball(white, eye, (0, 0, 0), (.142, .09, .142))
        pupil = ball(dark, eye, (0, -.075, 0), (.062, .035, .062))
        shine = ball(white, eye, (.02, -.105, .03), (.017, .012, .017))
        lid = ball(face, eye, (0, 0, 0), (.158, .108, .158), cut=True)
        low = ball(face, eye, (0, 0, 0), (.156, .106, .156), cut=True)
        p["eyes"].append((s, eye, w, pupil, shine, lid, low))
        foot = ball(skin, root, (s * .18, -.06, .06), (.15, .19, .08))
        foot.hide_render = reaper
    p["open"] = ball(mouth, body, (0, -.43 if reaper else -.355, .74 if reaper else .68), (.11, .05, .11))
    p["line"] = tube(dark, body, 5, .018)
    p["arms"] = [(s, tube(skin, body, 4, .062), ball(face, body, (0, 0, 0), (.095, .095, .095))) for s in (-1, 1)]
    if a.get("extra") == "tie":
        blue = mat("#2f6fe0")
        block(blue, (0, -.375, .49), (.13, .05, .08), body, .02)
        block(blue, (0, -.37, .34), (.1, .03, .26), body, .015)
    if a.get("extra") == "horns":
        for s in (-1, 1):
            bend(tube(mat("#fbeccb"), body, 3, .045), (s * .22, 0, 1.2), (s * .36, 0, 1.3), (s * .33, 0, 1.45))
    if reaper:
        p["scythe"] = empty(body)
        bend(tube(mat("#7a4a2b"), p["scythe"], 3, .028), (0, 0, -.55), (0, 0, .3), (0, 0, 1.15))
        n = 14  # blade: one flat curved piece, wide at the pole and pointed at the tip
        top = [(-.8 * i / n, 1.2 + .2 * math.sin(i / n * 2.6) - .3 * (i / n) ** 2) for i in range(n + 1)]
        low = [(x, z - .17 * (1 - i / n) ** .6 - .005) for i, (x, z) in enumerate(top)]
        me = bpy.data.meshes.new("blade")
        me.from_pydata([(x, y, z) for y in (-.018, .018) for x, z in top + low[::-1]], [],
                       [list(range(2 * n + 2)), list(range(4 * n + 3, 2 * n + 1, -1))]
                       + [[i, i + 2 * n + 2, (i + 1) % (2 * n + 2) + 2 * n + 2, (i + 1) % (2 * n + 2)] for i in range(2 * n + 2)])
        blade = bpy.data.objects.new("blade", me)
        S.collection.objects.link(blade)
        finish(blade, mat("#cfd8e6", .25, clay=False), p["scythe"], smooth=False)
    return p


# eyelid cover (0 open, 1 shut), eyelid tilt, smile curve
LOOKS = {"calm": (.14, 0, .02), "happy": (.05, 0, .09), "shock": (0, 0, 0), "angry": (.36, .38, -.06),
         "smug": (.42, 0, .06), "evil": (.32, .4, .08), "sleep": (1, 0, .02)}


def pose(p, a, t):
    root, body, mood = p["root"], p["body"], a["mood"]
    root.location = ((a["x"] + a["dx"] - 540) * U, a.get("z", 0), (GROUND - a["y"] - a["dy"]) * U)
    root.scale = [a["s"]] * 3 if a["show"] else [.0001] * 3
    root.rotation_euler = (0, a["rot"], a["look"] * .38)
    seed = a["x0"]
    talk = abs(math.sin(t * 19)) if a["talk"] else 0
    sy = 1 + math.sin(t * 3.4 + seed) * .012 + talk * .04 - a["squash"]
    body.scale = (2 - sy, 2 - sy, sy)
    lean = a["lean"] / 300
    body.rotation_euler = (-.12 if mood == "shock" else 0, lean * .45 + math.sin(t * 2.1 + seed) * .012, 0)
    cover, tilt, smile = LOOKS[mood]
    if (t + seed * .37) % 3.1 < .13:
        cover = 1
    for s, eye, w, pupil, shine, lid, low in p["eyes"]:
        eye.scale = [1.2 if mood == "shock" else 1] * 3
        k = .72 if mood == "shock" else 1
        pupil.scale = (k, 1, k)
        pupil.location.x, shine.location.x = a["look"] * .05, a["look"] * .05 + .02
        # the lid is a half shell that swings from the back of the eye to its front
        lid.rotation_euler = (-math.asin(max(1 - 2 * cover, 0)), -s * tilt, 0) if cover else (-math.pi / 2, 0, 0)
        low.rotation_euler = (math.pi / 2 + .62, 0, 0) if cover == 1 else (-math.pi / 2, 0, 0)
    z, fy = (.76, -.465) if p["reaper"] else (.68, -.385)
    gape = talk > 0 or mood == "shock"
    p["open"].scale = (1 - talk * .2, 1, .25 + talk * .75) if a["talk"] else (.6, 1, .75) if gape else [.0001] * 3
    p["line"].scale = [.0001] * 3 if gape else [1] * 3
    bend(p["line"], *[(x * .15, fy + abs(x) * .035, z - smile * (1 - x * x) + (.05 * x if mood == "smug" else 0)) for x in (-1, -.5, 0, .5, 1)])
    for s, arm, hand in p["arms"]:
        reach = lean if lean * s > 0 else 0
        up = {"shock": .5, "happy": .38}.get(mood, 0) if not reach else 0
        if a["talk"]:
            up += .1 + .12 * math.sin(t * 7 + s)
        wide = .47 if p["reaper"] else .37
        end = (s * (wide + .16) + reach * .9, -.2 - up * .3, .3 + up + abs(reach) * .35)
        if p["reaper"] and s > 0:
            end = (.62, -.22, .5)
            p["scythe"].location = (.62, -.22, .5)
        bend(arm, (s * (wide - .08), 0, .62), (s * (wide + .14), -.05, .55), (s * (wide + .17), -.12, .42 + up * .5), end)
        hand.location = end


# ---------- props and rooms ----------
def drill():
    root = empty()
    red, dark = mat("#f0b429"), mat("#2a2a33", .4)
    block(red, (0, 0, .42), (.5, .2, .22), root, .07)
    block(dark, (.1, 0, .2), (.15, .15, .36), root, .05)
    block(red, (.1, 0, .05), (.26, .2, .12), root, .04)
    bend(tube(mat("#cfd8e6", .25), root, 3, .03), (-.25, 0, .42), (-.4, 0, .42), (-.6, 0, .42))
    return root


def home():
    wall, trim, wood = mat("#2f7f86", .8), mat("#f3e6cf", .6), mat("#8a5230", .5)
    block(wall, (1, 1.6, 2), (16, .2, 9), round=0)
    block(mat("#c98a55", .6), (1, -1, -.1), (16, 8, .2), round=0)
    block(trim, (1, 1.46, .12), (16, .1, .26), round=.03)
    for i in range(3):  # oval rug
        ball(mat(["#f7d9a8", "#e2574c", "#f7d9a8"][i]), None, (0, -.3, .005 + i * .006), (2.0 - i * .35, 1.05 - i * .2, .02))
    # sofa
    red = mat("#e2574c", .8)
    block(red, (-.9, .95, .38), (2.1, .8, .5), round=.14)
    block(red, (-.9, 1.25, .8), (2.1, .3, .95), round=.14)
    for s in (-1, 1):
        block(red, (-.9 + s * 1.05, .9, .5), (.3, .85, .75), round=.13)
    # picture and lamp
    block(wood, (.45, 1.47, 2.1), (.75, .08, .95)); block(mat("#f6c667"), (.45, 1.42, 2.1), (.6, .06, .8), round=.01)
    ball(mat("#e2574c"), None, (.45, 1.39, 2.15), (.17, .03, .17))
    bend(tube(wood, None, 3, .03), (-2.15, 1.1, 0), (-2.15, 1.1, .8), (-2.15, 1.1, 1.7))
    ball(mat("#ffd98a", glow=2.5), None, (-2.15, 1.1, 1.65), (.32, .32, .38), cut=True)
    # front door, open on the night outside
    block(trim, (2.15, 1.44, 1.05), (1.45, .14, 2.35), round=.03)
    block(mat("#141a3d", glow=.5, clay=False), (2.15, 1.38, 1.0), (1.2, .06, 2.1), round=0)
    ball(mat("#fff3c4", glow=3, clay=False), None, (2.45, 1.34, 1.7), (.13, .01, .13))
    leaf = block(mat("#d98b3a"), (2.86, .95, 1.0), (.09, 1.0, 2.05), round=.03)
    leaf.rotation_euler.z = -.25
    ball(mat("#ffd98a", .2), None, (2.85, .5, .95), (.06, .06, .06))


def cake():
    root = empty()
    ball(mat("#f3e6cf"), root, (0, 0, .02), (.42, .42, .03))
    for i, c in enumerate(("#8a5230", "#ff9fc0")):
        ball(mat(c), root, (0, 0, .14 + i * .15), (.34 - i * .05, .34 - i * .05, .13))
    ball(mat("#e5333f", .2), root, (0, 0, .48), (.07, .07, .07))
    return root


def parcel():
    root = empty()
    block(mat("#c9965a"), (0, 0, .25), (.62, .5, .5), root, .03)
    block(mat("#f3e6cf"), (0, 0, .25), (.12, .515, .515), root, .02)
    return root


def shell(wall, floor):
    block(mat(wall, .8), (1, 1.6, 2), (16, .2, 9), round=0)
    block(mat(floor, .6), (1, -1, -.1), (16, 8, .2), round=0)
    block(mat("#f3e6cf", .6), (1, 1.46, .12), (16, .1, .26), round=.03)


def office():
    shell("#d8a24a", "#7a8794")
    wood, dark, white = mat("#8a5230", .5), mat("#2a2a33", .4), mat("#f1f0ea")
    block(wood, (-.7, 1.0, .78), (2.0, .75, .1)); block(wood, (-1.55, 1.0, .38), (.12, .7, .76)); block(wood, (.15, 1.0, .38), (.12, .7, .76))
    block(dark, (-1.0, 1.05, 1.2), (.75, .08, .5)); block(dark, (-1.0, 1.05, .9), (.1, .1, .2))
    block(mat("#7fd6ff", glow=.6, clay=False), (-1.0, 1.0, 1.2), (.65, .02, .4), round=0)
    for i in range(7):  # paperwork
        block(white, (-.15 + .02 * (i % 3), 1.0, .86 + i * .055), (.42, .32, .05), round=.01)
    block(dark, (.9, 1.46, 2.15), (.95, .06, .75)); block(white, (.9, 1.42, 2.15), (.85, .05, .65), round=.01)  # sales chart going down
    for i in range(4):
        block(mat("#e2574c"), (.62 + i * .19, 1.38, 1.95 + (3 - i) * .06), (.11, .03, .16 + (3 - i) * .12), round=.01)
    block(white, (2.2, 1.05, .5), (.5, .5, 1.0)); ball(mat("#8fd3ff", .15), None, (2.2, 1.05, 1.28), (.23, .23, .32))  # water cooler


def clinic():
    shell("#8fd6c1", "#dfe9ea")
    white, blue, steel = mat("#f7fbfb"), mat("#3f8fd0"), mat("#aeb9c4", .3)
    block(blue, (-.75, .95, .55), (1.5, .75, .22), round=.1)  # dentist chair
    back = block(blue, (-1.55, .95, 1.0), (.24, .75, 1.1), round=.1); back.rotation_euler.y = -.45
    block(steel, (-.75, .95, .22), (.25, .3, .5)); block(steel, (-.75, .95, .03), (.9, .6, .06))
    bend(tube(steel, None, 3, .035), (.35, 1.3, 0), (.35, 1.2, 2.2), (-.35, .95, 2.15))
    ball(mat("#fff6d8", glow=3), None, (-.4, .95, 2.05), (.3, .3, .13))
    block(white, (1.55, 1.2, .5), (1.3, .5, 1.0)); block(steel, (1.55, 1.15, 1.02), (1.35, .55, .06))
    tooth = mat("#ffffff", .25)  # giant model tooth
    ball(tooth, None, (1.6, 1.1, 1.45), (.27, .2, .24))
    for s in (-1, 1):
        ball(tooth, None, (1.6 + s * .13, 1.1, 1.22), (.1, .12, .2))
    block(white, (.95, 1.47, 2.35), (.62, .05, .62)); block(blue, (.95, 1.43, 2.35), (.42, .04, .13), round=.02); block(blue, (.95, 1.43, 2.35), (.13, .04, .42), round=.02)  # not red: the red cross is a protected emblem


def street():
    block(mat("#1c2350", glow=.25, clay=False), (1, 3.4, 3), (20, .1, 12), round=0)
    block(mat("#4b4f5f", .8), (1, -1, -.1), (16, 9.5, .2), round=0)
    block(mat("#8b8f9c", .8), (1, 1.3, .03), (16, 1.5, .14))
    lit, unlit = mat("#ffd46b", glow=1.6, clay=False), mat("#2a3166", clay=False)
    for i, (x, w, h) in enumerate(((-2.6, 1.7, 3.2), (-.9, 1.5, 4.2), (.8, 1.7, 2.8), (2.6, 1.7, 3.8), (4.4, 1.6, 3.0))):
        block(mat(("#5a3f7a", "#3f5a8c", "#7a4a5e")[i % 3], .8), (x, 2.9, h / 2), (w, .8, h), round=.04)
        for r in range(int(h / .75)):
            for c in (-1, 1):
                block(lit if (r * 3 + c + i) % 4 else unlit, (x + c * w * .23, 2.48, .75 + r * .7), (.3, .05, .38), round=.02)
    ball(mat("#fff3c4", glow=2.5, clay=False), None, (1.7, 3.2, 4.4), (.32, .05, .32))
    dark, wood = mat("#23252e", .4), mat("#a8693a", .5)
    bend(tube(dark, None, 3, .05), (.5, 1.2, 0), (.5, 1.2, 1.4), (.5, 1.2, 2.7)); ball(mat("#ffe2a0", glow=4), None, (.5, 1.2, 2.8), (.2, .2, .2))
    block(wood, (-1.0, 1.1, .5), (1.6, .45, .1)); block(wood, (-1.0, 1.32, .85), (1.6, .08, .35))
    for s in (-1, 1):
        block(dark, (-1.0 + s * .65, 1.1, .25), (.1, .4, .5))
    bend(tube(dark, None, 3, .035), (2.5, .9, 0), (2.5, .9, 1), (2.5, .9, 2.0)); block(mat("#2f6fe0"), (2.5, .87, 2.05), (.6, .06, .5)); block(mat("#ffffff"), (2.5, .83, 2.08), (.36, .03, .2))


ROOMS = {"home": home, "office": office, "clinic": clinic, "street": street}
PROPS = {"drill": drill, "cake": cake, "parcel": parcel}


def light(kind, at, aim, power, color, size=3):
    li = bpy.data.lights.new("l", kind)
    li.energy, li.color = power, color
    li.use_shadow = power > 400  # only the main light: the others cost time and barely show
    if kind == "AREA":
        li.size = size
    ob = bpy.data.objects.new("l", li)
    S.collection.objects.link(ob)
    ob.location = at
    e = empty(); e.location = aim
    c = ob.constraints.new("TRACK_TO"); c.target, c.track_axis, c.up_axis = e, "TRACK_NEGATIVE_Z", "UP_Y"


def setup():
    ROOMS[plan["scene"]]()
    light("AREA", (-2.5, -4.5, 5), (.3, 0, .8), 420, (1, .87, .7), 2.5)
    light("AREA", (4.5, -2.5, 3), (.5, 0, .8), 160, (.55, .7, 1), 3)
    light("AREA", (.5, 1.0, 6.5), (.5, 0, 1), 150, (1, .8, .9), 2)
    w = S.world = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs[0].default_value = (.33, .36, .5, 1)
    w.node_tree.nodes["Background"].inputs[1].default_value = .55
    cam = S.camera = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    S.collection.objects.link(cam)
    cam.data.sensor_fit = "VERTICAL"
    cam.data.sensor_height = 24
    S.render.engine = "BLENDER_EEVEE"
    S.eevee.taa_render_samples = plan["samples"]
    S.render.use_persistent_data = True
    S.render.use_compositing = S.render.use_sequencer = False
    S.render.resolution_x, S.render.resolution_y = plan["size"]
    S.render.image_settings.file_format = "JPEG"
    S.render.image_settings.quality = 95
    S.view_settings.view_transform = "AgX"
    S.view_settings.look = "AgX - Medium High Contrast"
    return cam


cam = setup()
actors = {k: PROPS[a["kind"]]() if "kind" in a else person(a) for k, a in plan["frames"][0]["cast"].items()}
DIST = 12
for i, f in enumerate(plan["frames"]):
    path = folder / f"{i:05}.jpg"
    if path.exists():
        continue
    for k, a in f["cast"].items():
        if "kind" in a:
            ob = actors[k]
            ob.location = ((a["x"] + a["dx"] - 540) * U, a.get("z", 0), (GROUND - a["y"] - a["dy"]) * U)
            ob.scale = [a["s"] * (1 if a["show"] else .0001)] * 3
        else:
            pose(actors[k], a, f["t"])
    x, y, zoom = f["cam"]
    shake = f["shake"] * U
    cam.location = ((x - 540) * U + math.sin(f["t"] * 70) * shake, -DIST, (GROUND - y) * U + .9 + math.cos(f["t"] * 83) * shake)
    cam.rotation_euler = (math.pi / 2 - .075, 0, 0)
    cam.data.lens = 24 * DIST / (1920 * U) * zoom
    S.render.filepath = str(folder / f"part.jpg")
    bpy.ops.render.render(write_still=True)
    (folder / "part.jpg").replace(path)  # a stopped render never leaves half a picture under its final name
print("DONE", len(plan["frames"]))
