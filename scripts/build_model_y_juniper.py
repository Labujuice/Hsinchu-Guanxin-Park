#!/usr/bin/env python3
"""Tesla Model Y Juniper (refresh) parametric reconstruction, Blender 4.x headless.

Run: blender --background --python build_vehicle.py
Convention (blender-vehicle-reconstructor skill): 1 unit = 1 m, Z up,
+Y forward, +X right, origin at horizontal center on the ground plane.
Reference: 50 audited photos in refs/ (front/rear/side/front34/rear34 x10).
"""
import bpy
import bmesh
import math
import os
from mathutils import Vector

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

PARAMS = {
    "name": "model_y_juniper",
    "length": 4.790,          # m, user spec
    "width": 1.920,           # m, mirrors excluded
    "width_mirrors": 2.129,   # m, mirrors included
    "height": 1.624,          # m
    "wheelbase": 2.890,       # m
    "track": 1.636,           # m
    "ground_clearance": 0.167,
    "tire": "255/45 R19",
    "tire_diameter": 0.712,   # 19in rim + 2 x 255*0.45 sidewall
    "tire_width": 0.255,
    # estimated from reference photos:
    "lightbar_z": 0.93,       # [Estimated from photo]
    "headlight_z": 0.80,      # [Estimated from photo]
    "rear_lightbar_z": 1.075, # [Estimated from photo]
    "beltline_z": 1.12,       # [Estimated from photo]
    "arch_radius": 0.415,      # [Estimated from photo]
}

# ---------------------------------------------------------------- scene reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.unit_settings.system = "METRIC"
scene.unit_settings.length_unit = "METERS"

COLLECTIONS = {}
for cname in ("01_Main_Hull", "02_Superstructure", "03_Propulsion",
              "04_Details_Sensors", "99_Reference_Mesh"):
    col = bpy.data.collections.new(cname)
    scene.collection.children.link(col)
    COLLECTIONS[cname] = col


def link(obj, collection):
    COLLECTIONS[collection].objects.link(obj)
    return obj


# ---------------------------------------------------------------- materials
def material(name, color, roughness=0.5, metallic=0.0, emission=None,
             emission_strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (*color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = 0.6 if name == "Paint" else 0.0
    if emission is not None:
        bsdf.inputs["Emission Color"].default_value = (*emission, 1.0)
        bsdf.inputs["Emission Strength"].default_value = emission_strength
    return m


PAINT = material("Paint", (0.125, 0.14, 0.17), 0.28, 0.55)
_pnt = PAINT.node_tree
_noise = _pnt.nodes.new("ShaderNodeTexNoise")
_noise.inputs["Scale"].default_value = 450.0
_noise.inputs["Detail"].default_value = 2.0
_bump = _pnt.nodes.new("ShaderNodeBump")
_bump.inputs["Strength"].default_value = 0.18
_bump.inputs["Distance"].default_value = 0.0015
_pnt.links.new(_noise.outputs["Fac"], _bump.inputs["Height"])
_pnt.links.new(_bump.outputs["Normal"],
               _pnt.nodes["Principled BSDF"].inputs["Normal"])      # Stealth Grey
GLASS = material("Glass", (0.006, 0.01, 0.016), 0.05, 0.2)
GLASS.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.93
BLACK = material("BlackTrim", (0.01, 0.01, 0.012), 0.65, 0.0)
DARKGREY = material("DarkGrey", (0.05, 0.05, 0.055), 0.5, 0.2)
TIRE = material("Tire", (0.008, 0.008, 0.009), 0.92, 0.0)
RIM = material("Rim", (0.55, 0.56, 0.58), 0.3, 0.9)
RIM_DARK = material("RimDark", (0.08, 0.08, 0.09), 0.4, 0.7)
LIGHT_F = material("FrontLightBar", (0.9, 0.95, 1.0), 0.2, 0.0,
                   emission=(0.85, 0.92, 1.0), emission_strength=6.0)
LIGHT_R = material("RearLightBar", (0.35, 0.01, 0.01), 0.2, 0.0,
                   emission=(1.0, 0.02, 0.02), emission_strength=5.0)
PLATE = material("Plate", (0.85, 0.86, 0.87), 0.4, 0.0)
CHROME = material("Chrome", (0.7, 0.72, 0.75), 0.15, 1.0)
CREASE = material("CreaseHighlight", (0.20, 0.21, 0.24), 0.3, 0.5)


# ---------------------------------------------------------------- helpers
def chaikin(points, iterations=2, closed=True):
    pts = list(points)
    for _ in range(iterations):
        out = []
        n = len(pts)
        rng = range(n) if closed else range(n - 1)
        if not closed:
            out.append(pts[0])
        for i in rng:
            a = pts[i]
            b = pts[(i + 1) % n]
            out.append(tuple(0.75 * a[k] + 0.25 * b[k] for k in range(len(a))))
            out.append(tuple(0.25 * a[k] + 0.75 * b[k] for k in range(len(a))))
        if not closed:
            out.append(pts[-1])
        pts = out
    return pts


def catmull_rom_stations(stations, steps=4):
    """Densify station parameter tuples with Catmull-Rom interpolation."""
    out = []
    flat = [tuple(s) for s in stations]
    for i in range(len(flat) - 1):
        p0 = flat[max(i - 1, 0)]
        p1, p2 = flat[i], flat[i + 1]
        p3 = flat[min(i + 2, len(flat) - 1)]
        for j in range(steps):
            t = j / steps
            out.append(tuple(
                0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t
                       + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t * t
                       + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t * t * t)
                for k in range(len(p1))))
    out.append(flat[-1])
    return out


def ring_points(hw, z_bot, z_top, top_hw, shoulder_z):
    """Full cross-section ring (x, z), CCW seen from +Y (front)."""
    h = z_top - z_bot
    hw = hw * 1.012  # compensate Chaikin corner-cutting shrinkage
    half = [
        (0.0, z_bot + 0.015),
        (0.60 * hw, z_bot),
        (0.86 * hw, z_bot + 0.045),
        (0.955 * hw, z_bot + 0.20 * h),
        (0.985 * hw, z_bot + 0.48 * h),
        (hw, shoulder_z - 0.07),
        (0.972 * hw, shoulder_z + 0.025),
        (top_hw + 0.14 * (hw - top_hw), z_top - 0.06),
        (top_hw, z_top - 0.015),
        (0.55 * top_hw, z_top + 0.004),
        (0.0, z_top + 0.008),
    ]
    ring = half + [(-x, z) for x, z in reversed(half[1:-1])]
    return chaikin(ring, iterations=2, closed=True)


def loft(name, stations, mat, collection, steps=4, top_mat=None, top_z=None):
    """stations: (y, half_width, z_bottom, z_top, top_half_width, shoulder_z),
    ordered front (+Y) to rear (-Y)."""
    dense = catmull_rom_stations(stations, steps=steps)
    rings = []
    for y, hw, zb, zt, thw, sh in dense:
        rings.append([(x, y, z) for x, z in ring_points(hw, zb, zt, thw, sh)])
    n = len(rings[0])
    verts = [v for ring in rings for v in ring]
    faces = []
    for i in range(len(rings) - 1):
        for j in range(n):
            a = i * n + j
            b = i * n + (j + 1) % n
            c = (i + 1) * n + (j + 1) % n
            d = (i + 1) * n + j
            faces.append((a, d, c, b))
    # end caps as centroid fans
    for si, flip in ((0, False), (len(rings) - 1, True)):
        ring = rings[si]
        cy = ring[0][1]
        cz = sum(v[2] for v in ring) / n
        ci = len(verts)
        verts.append((0.0, cy, cz))
        base = si * n
        for j in range(n):
            a, b = base + j, base + (j + 1) % n
            faces.append((ci, b, a) if flip else (ci, a, b))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    obj = bpy.data.objects.new(name, me)
    link(obj, collection)
    me.materials.append(mat)
    if top_mat is not None:
        me.materials.append(top_mat)
        for poly in me.polygons:
            if poly.center.z > top_z and poly.normal.z > 0.5:
                poly.material_index = 1
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.shade_smooth()
    wn = obj.modifiers.new("WeightedNormal", "WEIGHTED_NORMAL")
    wn.keep_sharp = True
    obj.select_set(False)
    return obj


def tube_polyline(name, points, radius, mat, collection="04_Details_Sensors"):
    verts, faces = [], []
    for i, p in enumerate(points):
        q = points[min(i + 1, len(points) - 1)]
        r = points[max(i - 1, 0)]
        tang = Vector(q) - Vector(r)
        tang.normalize()
        side = tang.cross(Vector((1, 0, 0)))
        if side.length < 0.1:
            side = tang.cross(Vector((0, 0, 1)))
        side.normalize()
        up = tang.cross(side)
        for k in range(8):
            a = 2 * math.pi * k / 8
            off = side * (radius * math.cos(a)) + up * (radius * math.sin(a))
            verts.append(tuple(Vector(p) + off))
    for i in range(len(points) - 1):
        for k in range(8):
            faces.append((i * 8 + k, i * 8 + (k + 1) % 8,
                          (i + 1) * 8 + (k + 1) % 8, (i + 1) * 8 + k))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    obj = bpy.data.objects.new(name, me)
    link(obj, collection)
    me.materials.append(mat)
    for poly in me.polygons:
        poly.use_smooth = True
    return obj


def add_box(name, loc, dims, mat, collection="04_Details_Sensors",
            rot=(0.0, 0.0, 0.0), bevel=0.008):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    obj = bpy.context.active_object
    obj.name = name
    obj.dimensions = dims
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    for col in list(obj.users_collection):
        col.objects.unlink(obj)
    link(obj, collection)
    obj.data.materials.append(mat)
    if bevel > 0:
        bev = obj.modifiers.new("Bevel", "BEVEL")
        bev.width = min(bevel, min(dims) * 0.45)
        bev.segments = 2
        bev.use_clamp_overlap = True
    return obj


def add_cylinder(name, loc, radius, depth, mat, collection="04_Details_Sensors",
                 rot=(0.0, 0.0, 0.0), vertices=32):
    bpy.ops.mesh.primitive_cylinder_add(location=loc, rotation=rot,
                                        radius=radius, depth=depth,
                                        vertices=vertices)
    obj = bpy.context.active_object
    obj.name = name
    for col in list(obj.users_collection):
        col.objects.unlink(obj)
    link(obj, collection)
    obj.data.materials.append(mat)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_smooth()
    return obj


def ribbon(name, points_top, points_bottom, mat, collection, thickness=0.012):
    """Surface strip between two polylines of equal length, solidified."""
    verts = list(points_top) + list(points_bottom)
    n = len(points_top)
    faces = [(i, i + 1, n + i + 1, n + i) for i in range(n - 1)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    obj = bpy.data.objects.new(name, me)
    link(obj, collection)
    me.materials.append(mat)
    sol = obj.modifiers.new("Solidify", "SOLIDIFY")
    sol.thickness = thickness
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.shade_smooth()
    obj.select_set(False)
    return obj


def arc_tube(name, center, radius, tube_r, mat, collection):
    """Half-torus tube in the YZ plane (wheel arch trim), opening downward."""
    cx, cy, cz = center
    seg, sides = 28, 10
    verts, faces = [], []
    for i in range(seg + 1):
        a = math.pi * i / seg          # 0 at rear, pi at front, top at pi/2
        py, pz = cy - radius * math.cos(a), cz + radius * math.sin(a)
        for j in range(sides):
            b = 2 * math.pi * j / sides
            verts.append((cx + tube_r * math.cos(b),
                          py + tube_r * math.sin(b) * math.cos(a),
                          pz - tube_r * math.sin(b) * math.sin(a)))
    for i in range(seg):
        for j in range(sides):
            a0 = i * sides + j
            b0 = i * sides + (j + 1) % sides
            faces.append((a0, b0, b0 + sides, a0 + sides))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    me.update()
    obj = bpy.data.objects.new(name, me)
    link(obj, collection)
    me.materials.append(mat)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    return obj


# ---------------------------------------------------------------- lower body
L2 = PARAMS["length"] / 2.0            # 2.395
HW = PARAMS["width"] / 2.0             # 0.96
AXLE = PARAMS["wheelbase"] / 2.0       # 1.445
WHEEL_R = PARAMS["tire_diameter"] / 2.0
TRACK2 = PARAMS["track"] / 2.0         # 0.818

body_stations = [
    # y,      hw,    z_bot, z_top, top_hw, shoulder
    (2.33,    0.74,  0.34,  0.93,  0.58,   0.75),
    (2.28,    0.88,  0.23,  0.945, 0.72,   0.81),
    (2.18,    0.945, 0.18,  0.97,  0.80,   0.87),
    (2.05,    HW,    0.165, 0.97,  0.83,   0.88),
    (1.75,    HW,    0.165, 1.00,  0.84,   0.92),
    (AXLE,    HW,    0.165, 1.02,  0.85,   0.94),
    (1.15,    0.95,  0.165, 1.05,  0.85,   0.97),
    (0.85,    0.94,  0.165, 1.08,  0.855,  0.99),
    (0.40,    0.932, 0.165, 1.11,  0.86,   1.015),
    (0.00,    0.932, 0.165, 1.12,  0.86,   1.025),
    (-0.50,   0.938, 0.165, 1.13,  0.87,   1.04),
    (-1.00,   0.955, 0.165, 1.155, 0.875,  1.06),
    (-AXLE,   HW,    0.165, 1.20,  0.88,   1.10),
    (-1.80,   0.958, 0.17,  1.20,  0.87,   1.105),
    (-2.10,   0.94,  0.19,  1.175, 0.84,   1.06),
    (-2.26,   0.90,  0.23,  1.14,  0.78,   1.00),
    (-2.33,   0.80,  0.33,  1.09,  0.66,   0.91),
]
body = loft("Body", body_stations, PAINT, "01_Main_Hull", steps=5)

def _gauss(v, c, w):
    return math.exp(-((v - c) / w) ** 2)

for v in body.data.vertices:
    x, y, z = v.co
    sx = 1.0 if x >= 0 else -1.0
    if abs(x) > 0.62:
        # concave door surfacing between the fenders
        if -1.30 < y < 1.10 and 0.28 < z < 1.10:
            fy = math.sin(math.pi * (y + 1.30) / 2.40) ** 1.5
            v.co.x -= sx * 0.038 * fy * _gauss(z, 0.60, 0.24) * (abs(x) / 0.96)
        # shoulder roll under the beltline + haunch peak line
        if -1.9 < y < 1.9:
            v.co.x -= sx * 0.011 * _gauss(z, 1.09, 0.06)
        v.co.x += sx * 0.009 * _gauss(y, -1.55, 0.55) * _gauss(z, 1.01, 0.05)
        # rear haunch + front fender crown bulge
        v.co.x += sx * 0.013 * _gauss(y, -1.45, 0.42) * _gauss(z, 0.98, 0.20)
        v.co.x += sx * 0.010 * _gauss(y, 1.45, 0.40) * _gauss(z, 0.92, 0.18)
    # plan-view taper: corners sweep back, center stays foremost
    if y > 1.55:
        v.co.y -= 0.24 * ((y - 1.55) / 0.78) ** 1.4 * (abs(x) / 0.96) ** 2.2
        v.co.x -= sx * 0.05 * ((y - 1.55) / 0.78) ** 2 * (abs(x) / 0.96)
    if y < -1.55:
        v.co.y += 0.20 * ((-y - 1.55) / 0.78) ** 1.4 * (abs(x) / 0.96) ** 2.2
        v.co.x -= sx * 0.045 * ((-y - 1.55) / 0.78) ** 2 * (abs(x) / 0.96)
    # front bumper lower corners tuck back
    if y > 2.0 and z < 0.62:
        v.co.y -= 0.06 * ((y - 2.0) / 0.33) * (abs(x) / 0.96) ** 2 * (0.62 - z)
    # hood leading edge rolls down into the fascia
    if y > 2.02 and z > 0.80:
        v.co.z -= 0.055 * ((y - 2.02) / 0.31) * min(1.0, (z - 0.80) / 0.18)
    if y > 2.15:
        v.co.y += 0.018 * _gauss(x, 0.0, 0.55) * _gauss(z, 0.62, 0.32)
    # hood crown over fenders, slight center valley
    if z > 0.88 and y > 0.85:
        v.co.z += 0.013 * _gauss(abs(x), 0.72, 0.20) - 0.007 * _gauss(x, 0.0, 0.42)
body.data.update()

_bm = bmesh.new()
_bm.from_mesh(body.data)
bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=1e-4)
bmesh.ops.recalc_face_normals(_bm, faces=_bm.faces)
_bm.to_mesh(body.data)
_bm.free()
sub = body.modifiers.new("Subsurf", "SUBSURF")
sub.levels = 2
sub.render_levels = 2

# wheel-arch cutouts (boolean, one cutter per side per axle)
for sx in (1, -1):
    for ay in (AXLE, -AXLE):
        cutter = add_cylinder(
            "ArchCutter", (sx * TRACK2, ay, WHEEL_R),
            PARAMS["arch_radius"], 0.62, BLACK,
            collection="99_Reference_Mesh", rot=(0, math.radians(90), 0),
            vertices=40)
        mod = body.modifiers.new("ArchCut", "BOOLEAN")
        mod.operation = "DIFFERENCE"
        mod.solver = "EXACT"
        mod.object = cutter
        bpy.context.view_layer.objects.active = body
        bpy.ops.object.modifier_apply(modifier=mod.name)
        bpy.data.objects.remove(cutter, do_unlink=True)

# underbody / inner fender block so arch tunnels read dark
add_box("Underbody", (0, 0, 0.20), (1.52, 3.9, 0.22), BLACK,
        collection="01_Main_Hull", bevel=0.03)
# side skirts
for sx in (1, -1):
    add_box(f"SideSkirt_{sx}", (sx * 0.915, 0, 0.19), (0.06, 1.95, 0.09),
            BLACK, collection="01_Main_Hull", bevel=0.02)

# ---------------------------------------------------------------- greenhouse
glass_stations = [
    (1.36,  0.75, 1.00, 1.08, 0.64, 1.05),
    (1.14,  0.81, 1.02, 1.29, 0.60, 1.20),
    (0.84,  0.82, 1.03, 1.47, 0.55, 1.34),
    (0.52,  0.82, 1.04, 1.57, 0.51, 1.45),
    (0.16,  0.81, 1.05, 1.615, 0.49, 1.51),
    (-0.28, 0.80, 1.06, PARAMS["height"] - 0.008, 0.48, 1.52),
    (-0.75, 0.79, 1.07, 1.60, 0.47, 1.51),
    (-1.15, 0.77, 1.09, 1.52, 0.45, 1.45),
    (-1.55, 0.73, 1.11, 1.40, 0.42, 1.34),
    (-1.90, 0.68, 1.13, 1.27, 0.39, 1.22),
    (-2.18, 0.64, 1.14, 1.18, 0.37, 1.16),
    (-2.32, 0.56, 1.13, 1.15, 0.34, 1.14),
]
ROOF = material("PanoramicRoof", (0.008, 0.010, 0.014), 0.08, 0.3)
glass = loft("GreenhouseGlass", glass_stations, GLASS, "02_Superstructure",
             steps=5, top_mat=ROOF, top_z=1.50)
_bm = bmesh.new()
_bm.from_mesh(glass.data)
bmesh.ops.remove_doubles(_bm, verts=_bm.verts, dist=1e-4)
bmesh.ops.recalc_face_normals(_bm, faces=_bm.faces)
_bm.to_mesh(glass.data)
_bm.free()
gsub = glass.modifiers.new("Subsurf", "SUBSURF")
gsub.levels = 2
gsub.render_levels = 2
SIDE_GLASS = material("SideGlass", (0.008, 0.014, 0.02), 0.04, 0.2)
SIDE_GLASS.node_tree.nodes["Principled BSDF"].inputs["Alpha"].default_value = 0.90
glass.data.materials.append(SIDE_GLASS)   # index 2
for poly in glass.data.polygons:
    if poly.material_index == 1:
        continue
    if abs(poly.normal.x) > 0.55 and poly.center.z < 1.52:
        poly.material_index = 2

# C-pillar body-color sails over the glass flanks
for sx in (1, -1):
    top = [(sx * 0.735, -1.05, 1.48), (sx * 0.70, -1.54, 1.36),
           (sx * 0.65, -1.88, 1.26), (sx * 0.62, -2.18, 1.17)]
    bot = [(sx * 0.85, -1.08, 1.12), (sx * 0.865, -1.58, 1.14),
           (sx * 0.855, -1.90, 1.15), (sx * 0.80, -2.20, 1.13)]
    ribbon(f"CPillar_{sx}", top, bot, PAINT, "02_Superstructure",
           thickness=0.014)
    # B-pillar and quarter-window divider (black, on glass surface)
    # B-pillar / quarter divider as flush ribbons on the glass surface
    ribbon(f"BPillar_{sx}",
           [(sx * 0.812, 0.09, 1.10), (sx * 0.805, 0.09, 1.32),
            (sx * 0.705, 0.09, 1.50)],
           [(sx * 0.812, 0.15, 1.10), (sx * 0.805, 0.15, 1.32),
            (sx * 0.705, 0.15, 1.50)],
           BLACK, "02_Superstructure", thickness=0.006)
    ribbon(f"QuarterDivider_{sx}",
           [(sx * 0.79, -1.00, 1.11), (sx * 0.78, -0.96, 1.30),
            (sx * 0.69, -0.92, 1.45)],
           [(sx * 0.79, -0.955, 1.11), (sx * 0.78, -0.915, 1.30),
            (sx * 0.69, -0.875, 1.45)],
           BLACK, "02_Superstructure", thickness=0.006)
    # window surround trim along beltline
    add_box(f"BeltTrim_{sx}", (sx * 0.845, -0.10, 1.085), (0.02, 1.95, 0.028),
            BLACK, collection="02_Superstructure", bevel=0.006)

for sx in (1, -1):
    wtrim = [(0.88, 0.79, 1.22), (0.55, 0.80, 1.38), (0.15, 0.79, 1.48),
             (-0.35, 0.78, 1.50), (-0.80, 0.77, 1.48), (-1.18, 0.75, 1.42)]
    ribbon(f"WindowTrim_{sx}",
           [(sx * x, y, z + 0.014) for y, x, z in wtrim],
           [(sx * x, y, z - 0.014) for y, x, z in wtrim],
           BLACK, "02_Superstructure", thickness=0.005)
    hood = [(2.24, 0.60, 0.925), (1.90, 0.70, 0.985), (1.45, 0.765, 1.035),
            (1.08, 0.805, 1.065)]
    ribbon(f"HoodLine_{sx}",
           [(sx * x, y, z) for y, x, z in hood],
           [(sx * (x - 0.016), y, z) for y, x, z in hood],
           DARKGREY, "04_Details_Sensors", thickness=0.003)

for sx in (1, -1):
    # side window front/rear outline edges
    ribbon(f"WindowFrontEdge_{sx}",
           [(sx * 0.80, 0.98, 1.12), (sx * 0.795, 0.86, 1.32),
            (sx * 0.72, 0.66, 1.47)],
           [(sx * 0.80, 0.945, 1.12), (sx * 0.795, 0.825, 1.32),
            (sx * 0.72, 0.625, 1.47)],
           BLACK, "02_Superstructure", thickness=0.005)

for sx in (1, -1):
    outline = [(0.98, 1.13, 0.795), (0.84, 1.34, 0.775), (0.62, 1.455, 0.72),
               (0.10, 1.53, 0.66), (-0.50, 1.53, 0.66),
               (-0.98, 1.47, 0.685), (-1.28, 1.32, 0.725),
               (-1.16, 1.13, 0.785), (-0.40, 1.11, 0.815),
               (0.40, 1.11, 0.815), (0.98, 1.13, 0.795)]
    tube_polyline(f"WindowFrame_{sx}",
                  [(sx * x, y, z) for y, z, x in outline],
                  0.013, BLACK, "02_Superstructure")

# interior: dash, screen, steering wheel, seats (seen through glass)
INTERIOR = material("Interior", (0.28, 0.28, 0.27), 0.8, 0.0)
DASH = material("Dash", (0.03, 0.03, 0.035), 0.7, 0.0)
add_box("Dash", (0, 1.00, 1.02), (1.42, 0.34, 0.16), DASH,
        collection="02_Superstructure", bevel=0.05)
add_box("CenterScreen", (0, 0.86, 1.08), (0.34, 0.03, 0.24), GLASS,
        collection="02_Superstructure", rot=(math.radians(-12), 0, 0),
        bevel=0.008)
bpy.ops.mesh.primitive_torus_add(location=(-0.42, 0.76, 1.05),
                                 rotation=(math.radians(68), 0, 0),
                                 major_radius=0.17, minor_radius=0.022,
                                 major_segments=28, minor_segments=10)
wheel_t = bpy.context.active_object
wheel_t.name = "SteeringWheel"
for col in list(wheel_t.users_collection):
    col.objects.unlink(wheel_t)
link(wheel_t, "02_Superstructure")
wheel_t.data.materials.append(DASH)
for sx in (1, -1):
    add_box(f"FrontSeatBase_{sx}", (sx * 0.42, 0.18, 0.62),
            (0.52, 0.52, 0.14), INTERIOR, collection="02_Superstructure",
            bevel=0.05)
    add_box(f"FrontSeatBack_{sx}", (sx * 0.42, -0.10, 0.95),
            (0.52, 0.13, 0.68), INTERIOR, collection="02_Superstructure",
            rot=(math.radians(14), 0, 0), bevel=0.05)
add_box("RearBenchBase", (0, -0.82, 0.64), (1.30, 0.50, 0.15), INTERIOR,
        collection="02_Superstructure", bevel=0.05)
add_box("RearBenchBack", (0, -1.08, 0.98), (1.30, 0.13, 0.62), INTERIOR,
        collection="02_Superstructure", rot=(math.radians(16), 0, 0),
        bevel=0.05)
add_box("CabinFloor", (0, 0, 0.42), (1.45, 2.6, 0.10), DASH,
        collection="02_Superstructure", bevel=0.03)

# rear spoiler lip
add_box("SpoilerLip", (0, -2.318, 1.132), (0.90, 0.15, 0.024), PAINT,
        collection="02_Superstructure", rot=(math.radians(7), 0, 0),
        bevel=0.01)

# ---------------------------------------------------------------- wheels
def build_wheel(name):
    """Wheel facing +X, origin at hub center. Returns list of objects."""
    objs = []
    # tire as lathe around X axis
    profile = [(-0.127, 0.295), (-0.128, 0.335), (-0.105, 0.352),
               (-0.05, WHEEL_R), (0.05, WHEEL_R), (0.105, 0.352),
               (0.128, 0.335), (0.127, 0.295), (0.115, 0.248),
               (-0.115, 0.248)]
    seg = 96
    verts, faces = [], []
    for i in range(seg):
        a = 2 * math.pi * i / seg
        for px, pr in profile:
            verts.append((px, pr * math.cos(a), pr * math.sin(a)))
    np_ = len(profile)
    for i in range(seg):
        for j in range(np_ - 1):
            a0 = i * np_ + j
            b0 = ((i + 1) % seg) * np_ + j
            faces.append((a0, b0, b0 + 1, a0 + 1))
    me = bpy.data.meshes.new(name + "_Tire")
    me.from_pydata(verts, [], faces)
    me.update()
    tire = bpy.data.objects.new(name + "_Tire", me)
    link(tire, "03_Propulsion")
    me.materials.append(TIRE)
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    objs.append(tire)
    # rim barrel + face
    rim = add_cylinder(name + "_Rim", (0.02, 0, 0), 0.248, 0.20, RIM_DARK,
                       collection="03_Propulsion",
                       rot=(0, math.radians(90), 0), vertices=40)
    objs.append(rim)
    # Crossflow aero cover: 10 twisted sector blades, alternating finish
    for k in range(10):
        a0 = 2 * math.pi * k / 10
        verts, faces = [], []
        for px, twist in ((0.095, 0.0), (0.135, 0.22)):
            for r, da in ((0.055, -0.13), (0.242, -0.16), (0.242, 0.16),
                          (0.055, 0.13)):
                a = a0 + da + twist * (r / 0.242)
                verts.append((px, r * math.cos(a), r * math.sin(a)))
        faces = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2),
                 (2, 6, 7, 3), (3, 7, 4, 0)]
        me = bpy.data.meshes.new(f"{name}_Blade{k}")
        me.from_pydata(verts, [], faces)
        me.update()
        blade = bpy.data.objects.new(f"{name}_Blade{k}", me)
        link(blade, "03_Propulsion")
        me.materials.append(RIM if k % 2 == 0 else RIM_DARK)
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
        objs.append(blade)
    bpy.ops.mesh.primitive_torus_add(location=(0.12, 0, 0),
                                     rotation=(0, math.radians(90), 0),
                                     major_radius=0.232, minor_radius=0.015,
                                     major_segments=40, minor_segments=10)
    lip = bpy.context.active_object
    lip.name = name + "_Lip"
    for col in list(lip.users_collection):
        col.objects.unlink(lip)
    link(lip, "03_Propulsion")
    lip.data.materials.append(RIM)
    objs.append(lip)
    disc = add_cylinder(name + "_BrakeDisc", (0.055, 0, 0), 0.175, 0.022,
                        RIM, collection="03_Propulsion",
                        rot=(0, math.radians(90), 0), vertices=36)
    objs.append(disc)
    caliper = add_box(name + "_Caliper", (0.075, -0.13, 0.09),
                      (0.05, 0.07, 0.11),
                      material("CaliperRed", (0.45, 0.02, 0.02), 0.4, 0.2),
                      collection="03_Propulsion", bevel=0.01)
    objs.append(caliper)
    for k in range(44):
        a = 2 * math.pi * k / 44
        tread = add_box(f"{name}_Tread{k}",
                        (0, 0.346 * math.cos(a), 0.346 * math.sin(a)),
                        (0.235, 0.052, 0.02), TIRE,
                        collection="03_Propulsion",
                        rot=(a + math.pi / 2, 0, 0.18 if k % 2 else -0.18),
                        bevel=0.004)
        objs.append(tread)
    for rr in (0.285, 0.315):
        bpy.ops.mesh.primitive_torus_add(
            location=(0.126, 0, 0), rotation=(0, math.radians(90), 0),
            major_radius=rr, minor_radius=0.004,
            major_segments=48, minor_segments=6)
        ring = bpy.context.active_object
        ring.name = name + f"_SidewallRing{rr}"
        for col in list(ring.users_collection):
            col.objects.unlink(ring)
        link(ring, "03_Propulsion")
        ring.data.materials.append(DARKGREY)
        objs.append(ring)
    bpy.ops.object.text_add(location=(0.128, 0.0, 0.298),
                            rotation=(math.radians(90), 0, math.radians(90)))
    txt = bpy.context.active_object
    txt.name = name + "_SidewallText"
    txt.data.body = "255/45 R19"
    txt.data.size = 0.042
    txt.data.align_x = "CENTER"
    txt.data.align_y = "CENTER"
    txt.data.extrude = 0.003
    for col in list(txt.users_collection):
        col.objects.unlink(txt)
    link(txt, "03_Propulsion")
    txt.data.materials.append(DARKGREY)
    objs.append(txt)
    cap = add_cylinder(name + "_CenterCap", (0.145, 0, 0), 0.032, 0.015,
                       RIM_DARK, collection="03_Propulsion",
                       rot=(0, math.radians(90), 0), vertices=24)
    objs.append(cap)
    for k in range(5):
        a = 2 * math.pi * k / 5
        lug = add_cylinder(f"{name}_Lug{k}",
                           (0.142, 0.052 * math.cos(a), 0.052 * math.sin(a)),
                           0.011, 0.014, RIM, collection="03_Propulsion",
                           rot=(0, math.radians(90), 0), vertices=6)
        objs.append(lug)
    hub = add_cylinder(name + "_Hub", (0.13, 0, 0), 0.055, 0.04, RIM_DARK,
                       collection="03_Propulsion",
                       rot=(0, math.radians(90), 0), vertices=24)
    objs.append(hub)
    return objs


wheel_proto = build_wheel("WheelProto")
placements = [(TRACK2, AXLE, 0), (-TRACK2, AXLE, math.pi),
              (TRACK2, -AXLE, 0), (-TRACK2, -AXLE, math.pi)]
for idx, (wx, wy, rz) in enumerate(placements):
    for src in wheel_proto:
        dup = src.copy()
        dup.data = src.data
        link(dup, "03_Propulsion")
        dup.name = f"Wheel{idx}_{src.name}"
        # rotate prototype (facing +X) about Z for the left side
        loc = Vector(src.location)
        rotm = Vector((math.cos(rz), math.sin(rz), 0))
        dup.location = (wx + loc.x * math.cos(rz) - loc.y * math.sin(rz),
                        wy + loc.x * math.sin(rz) + loc.y * math.cos(rz),
                        WHEEL_R + loc.z)
        dup.rotation_euler = (src.rotation_euler.x, src.rotation_euler.y,
                              src.rotation_euler.z + rz)
for src in wheel_proto:
    bpy.data.objects.remove(src, do_unlink=True)

# arch trim + body-color fender flare lips
for sx in (1, -1):
    for ay in (AXLE, -AXLE):
        arc_tube(f"ArchTrim_{sx}_{ay}", (sx * 0.945, ay, WHEEL_R),
                 PARAMS["arch_radius"] + 0.010, 0.024, BLACK,
                 "04_Details_Sensors")
        flare = arc_tube(f"FenderFlare_{sx}_{ay}", (sx * 0.95, ay, WHEEL_R),
                         PARAMS["arch_radius"] + 0.045, 0.032, PAINT,
                         "01_Main_Hull")

# ---------------------------------------------------------------- front fascia
# full-width LED light bar at the hood leading edge, ends sweeping up/back
for i in range(19):
    x = -0.85 + 0.0944 * i
    y = 2.378 - 0.17 * (x / 0.92) ** 2
    z = 0.935 + 0.024 * (abs(x) / 0.92) ** 3
    yaw = math.atan2(0.34 * x / 0.92 ** 2, 1.0)
    add_box(f"FrontLightGroove_{i}", (x, y - 0.020, z),
            (0.104, 0.030, 0.085), TIRE, rot=(0, 0, -yaw), bevel=0.010)
    add_box(f"FrontLightHousing_{i}", (x, y - 0.012, z),
            (0.102, 0.026, 0.052), BLACK, rot=(0, 0, -yaw), bevel=0.008)
    add_box(f"FrontLightBar_{i}", (x, y, z),
            (0.102, 0.022, 0.022), LIGHT_F, rot=(0, 0, -yaw), bevel=0.005)
# round matrix headlight units, one per side below the light-bar ends,
# housed in dark corner pods wrapping the bumper corner
for sx in (1, -1):
    add_box(f"HeadlightHousing_{sx}", (sx * 0.79, 2.235, 0.76),
            (0.27, 0.10, 0.165), BLACK, rot=(0, 0, -sx * math.radians(24)),
            bevel=0.014)
    # round barrel facing forward-outward
    add_cylinder(f"MatrixBarrel_{sx}", (sx * 0.80, 2.28, 0.765),
                 0.062, 0.07, DARKGREY,
                 rot=(math.radians(90), 0, -sx * math.radians(16)),
                 vertices=36)
    bpy.ops.mesh.primitive_torus_add(
        location=(sx * 0.812, 2.312, 0.765),
        rotation=(0, math.radians(16) * sx, 0),
        major_radius=0.056, minor_radius=0.007,
        major_segments=36, minor_segments=8)
    ring = bpy.context.active_object
    ring.name = f"MatrixRing_{sx}"
    for col in list(ring.users_collection):
        col.objects.unlink(ring)
    link(ring, "04_Details_Sensors")
    ring.data.materials.append(RIM)
    # 2x2 round matrix projectors inside the barrel
    for dx in (-0.025, 0.025):
        for dz in (-0.025, 0.025):
            add_cylinder(f"MatrixLens_{sx}_{dx}_{dz}",
                         (sx * 0.812 + dx, 2.315, 0.765 + dz),
                         0.016, 0.02, LIGHT_F,
                         rot=(math.radians(90), 0, 0), vertices=20)
    add_cylinder(f"MatrixCenter_{sx}", (sx * 0.812, 2.318, 0.765),
                 0.013, 0.02, LIGHT_F, rot=(math.radians(90), 0, 0),
                 vertices=20)
    # vertical air-curtain slot in bumper corner
    add_box(f"AirCurtain_{sx}", (sx * 0.865, 2.17, 0.50),
            (0.045, 0.09, 0.34), TIRE, rot=(0, 0, -sx * math.radians(30)),
            bevel=0.012)
# lower intake + valance lip
add_box("FrontIntake", (0, 2.32, 0.30), (1.28, 0.11, 0.17), TIRE,
        rot=(math.radians(-6), 0, 0), bevel=0.03)
add_box("FrontValance", (0, 2.27, 0.195), (1.38, 0.13, 0.055), BLACK,
        rot=(math.radians(-8), 0, 0), bevel=0.02)
add_box("FrontPlate", (0, 2.375, 0.545), (0.44, 0.018, 0.11), PLATE,
        rot=(math.radians(-4), 0, 0), bevel=0.004)

# ---------------------------------------------------------------- rear fascia
# indirect full-width tail light bar in black band
for i in range(17):
    x = -0.78 + 0.0975 * i
    y = -2.387 + 0.035 * (x / 0.82) ** 2
    yaw = math.atan2(0.07 * x / 0.82 ** 2, 1.0)
    add_box(f"RearLightBand_{i}", (x, y + 0.016, PARAMS["rear_lightbar_z"]),
            (0.10, 0.03, 0.105), BLACK, rot=(0, 0, yaw), bevel=0.01)
    add_box(f"RearLightBar_{i}", (x, y, PARAMS["rear_lightbar_z"]),
            (0.10, 0.016, 0.038), LIGHT_R, rot=(0, 0, yaw), bevel=0.006)
# plate moved down to rear bumper (Juniper signature)
add_box("RearPlate", (0, -2.38, 0.575), (0.44, 0.018, 0.115), PLATE,
        rot=(math.radians(5), 0, 0), bevel=0.004)
# diffuser + fins + reflectors
add_box("RearDiffuser", (0, -2.31, 0.30), (1.45, 0.14, 0.24), BLACK,
        rot=(math.radians(8), 0, 0), bevel=0.03)
for i in range(5):
    add_box(f"DiffuserFin_{i}", (-0.44 + 0.22 * i, -2.345, 0.26),
            (0.025, 0.10, 0.16), DARKGREY, bevel=0.005)
for sx in (1, -1):
    add_box(f"Reflector_{sx}", (sx * 0.72, -2.382, 0.47),
            (0.22, 0.025, 0.035), LIGHT_R, bevel=0.006)
add_box("TailgateCrease", (0, -2.375, 0.92), (1.35, 0.02, 0.018), DARKGREY,
        bevel=0.005)
add_box("RearPlateRecess", (0, -2.372, 0.575), (0.56, 0.02, 0.19), DARKGREY,
        rot=(math.radians(5), 0, 0), bevel=0.01)
for sx in (1, -1):
    add_box(f"TailgateGap_{sx}", (sx * 0.74, -2.36, 0.86),
            (0.014, 0.02, 0.52), DARKGREY, bevel=0.003)
    add_box(f"BumperGap_{sx}", (sx * 0.90, 2.13, 0.62),
            (0.012, 0.014, 0.55), DARKGREY,
            rot=(0, sx * math.radians(5), 0), bevel=0.003)
add_cylinder("ChargePort", (-0.955, -1.78, 0.98), 0.055, 0.012, DARKGREY,
             rot=(0, math.radians(90), 0), vertices=24)
for sx in (1, -1):
    add_box(f"RearLightWrap_{sx}", (sx * 0.815, -2.325, 1.075),
            (0.17, 0.035, 0.038), LIGHT_R,
            rot=(0, 0, -sx * math.radians(38)), bevel=0.01)
    add_cylinder(f"ParkingSensorF_{sx}", (sx * 0.55, 2.375, 0.45),
                 0.016, 0.012, DARKGREY, rot=(math.radians(90), 0, 0),
                 vertices=16)
add_box("FrontCamera", (0, 2.36, 0.86), (0.05, 0.03, 0.035), BLACK,
        bevel=0.008)
add_box("WiperBlade", (-0.18, 1.30, 1.145), (0.72, 0.025, 0.018), BLACK,
        rot=(math.radians(-48), 0, math.radians(4)), bevel=0.005)
add_box("WiperArm", (-0.52, 1.26, 1.12), (0.30, 0.018, 0.012), BLACK,
        rot=(math.radians(-48), 0, math.radians(28)), bevel=0.004)
# hood character lines running to the light-bar ends
for sx in (1, -1):
    pts = [(sx * 0.62, 1.30, 1.075), (sx * 0.68, 1.75, 1.015),
           (sx * 0.76, 2.10, 0.965), (sx * 0.82, 2.30, 0.945)]
    tube_polyline(f"HoodLine_{sx}", pts, 0.008, DARKGREY, "01_Main_Hull")
    # door lower sculpt line
    pts2 = [(sx * 0.905, 0.95, 0.42), (sx * 0.895, 0.30, 0.38),
            (sx * 0.895, -0.40, 0.38), (sx * 0.925, -1.05, 0.44)]
    tube_polyline(f"DoorSculpt_{sx}", pts2, 0.007, DARKGREY, "01_Main_Hull")
    # front fender vent behind front wheel
    add_box(f"FenderVent_{sx}", (sx * 0.945, 0.98, 0.82),
            (0.02, 0.16, 0.05), BLACK, rot=(0, 0, sx * math.radians(18)),
            bevel=0.008)
# fascia horizontal crease below headlights
for i in range(13):
    x = -0.72 + 0.12 * i
    y = 2.372 - 0.10 * (x / 0.85) ** 2
    yaw = math.atan2(0.20 * x / 0.85 ** 2, 1.0)
    add_box(f"FasciaCrease_{i}", (x, y, 0.655), (0.125, 0.018, 0.014),
            DARKGREY, rot=(0, 0, -yaw), bevel=0.004)
add_box("FrontPlateRecess", (0, 2.368, 0.545), (0.52, 0.02, 0.17),
        DARKGREY, rot=(math.radians(-4), 0, 0), bevel=0.01)
add_box("RearUndertray", (0, -1.95, 0.16), (1.32, 0.60, 0.05), BLACK,
        rot=(math.radians(7), 0, 0), bevel=0.02)
add_box("FrontUndertray", (0, 1.95, 0.15), (1.32, 0.60, 0.05), BLACK,
        rot=(math.radians(-6), 0, 0), bevel=0.02)
add_box("BellyPan", (0, 0, 0.16), (1.34, 3.3, 0.04), BLACK, bevel=0.02)
# TESLA lettering on tailgate
bpy.ops.object.text_add(location=(0, -2.388, 0.97),
                        rotation=(math.radians(90), 0, 0))
txt = bpy.context.active_object
txt.name = "TeslaLettering"
txt.data.body = "T E S L A"
txt.data.size = 0.06
txt.data.align_x = "CENTER"
txt.data.align_y = "CENTER"
txt.data.extrude = 0.004
for col in list(txt.users_collection):
    col.objects.unlink(txt)
link(txt, "04_Details_Sensors")
txt.data.materials.append(DARKGREY)

# ---------------------------------------------------------------- side details
mirror_tip = PARAMS["width_mirrors"] / 2.0
for sx in (1, -1):
    # mirror: stalk + housing, tip exactly at width_mirrors/2
    add_box(f"MirrorStalk_{sx}", (sx * 0.925, 1.06, 1.135),
            (0.11, 0.035, 0.035), BLACK, rot=(0, 0, sx * math.radians(8)),
            bevel=0.01)
    housing_w = 0.135
    add_box(f"Mirror_{sx}", (sx * (mirror_tip - housing_w / 2), 1.04, 1.165),
            (housing_w, 0.21, 0.115), PAINT, bevel=0.035)
    add_box(f"MirrorGlass_{sx}", (sx * (mirror_tip - housing_w / 2), 0.932, 1.165),
            (0.11, 0.012, 0.095), GLASS, bevel=0.02)
    add_box(f"MirrorSignal_{sx}", (sx * (mirror_tip - 0.02), 1.04, 1.14),
            (0.03, 0.16, 0.018), LIGHT_F, bevel=0.005)
    # flush door handles + side repeater camera
    for hy in (0.28, -0.82):
        add_box(f"Handle_{sx}_{hy}", (sx * 0.937, hy, 1.015),
                (0.018, 0.17, 0.028), DARKGREY, bevel=0.008)
    add_box(f"SideRepeater_{sx}", (sx * 0.953, 1.04, 0.94),
            (0.025, 0.13, 0.05), BLACK, rot=(0, 0, sx * math.radians(-12)),
            bevel=0.01)
    crease = [(1.90, 0.958, 0.855), (1.445, 0.963, 0.885), (0.85, 0.943, 0.935),
              (0.40, 0.935, 0.955), (0.0, 0.935, 0.97), (-0.50, 0.941, 0.99),
              (-1.00, 0.958, 1.02), (-1.445, 0.963, 1.045), (-1.90, 0.958, 1.05)]
    ribbon(f"CharacterLine_{sx}",
           [(sx * x, y, z + 0.016) for y, x, z in crease],
           [(sx * x, y, z - 0.016) for y, x, z in crease],
           CREASE, "04_Details_Sensors", thickness=0.004)
    # door shut lines (subtle)
    for dy in (0.62, -0.52, -1.18):
        add_box(f"DoorLine_{sx}_{dy}", (sx * 0.94, dy, 0.68),
                (0.010, 0.014, 0.62), DARKGREY,
                rot=(0, sx * math.radians(4), 0), bevel=0.003)

# ground (hidden by default so multiview bounds frame the car only;
# hero-render script unhides it for shadow-catcher shots)
bpy.ops.mesh.primitive_plane_add(size=90, location=(0, 0, 0))
ground = bpy.context.active_object
ground.name = "Ground"
for col in list(ground.users_collection):
    col.objects.unlink(ground)
link(ground, "99_Reference_Mesh")
ground.data.materials.append(material("GroundMat", (0.32, 0.33, 0.35), 0.7))
ground.hide_render = True

# ---------------------------------------------------------------- verify+export
bpy.context.view_layer.update()
mins = Vector((1e9, 1e9, 1e9))
maxs = Vector((-1e9, -1e9, -1e9))
for obj in scene.objects:
    if obj.type != "MESH" or obj.hide_render:
        continue
    for corner in obj.bound_box:
        w = obj.matrix_world @ Vector(corner)
        mins.x, mins.y, mins.z = min(mins.x, w.x), min(mins.y, w.y), min(mins.z, w.z)
        maxs.x, maxs.y, maxs.z = max(maxs.x, w.x), max(maxs.y, w.y), max(maxs.z, w.z)
size = maxs - mins
print(f"[VERIFY] bbox m: X(width+mirrors)={size.x:.3f} "
      f"Y(length)={size.y:.3f} Z(height)={size.z:.3f}")
print(f"[VERIFY] spec:  width_mirrors={PARAMS['width_mirrors']} "
      f"length={PARAMS['length']} height={PARAMS['height']}")
print(f"[VERIFY] ground clearance body z_min={mins.z:.3f} (tires touch 0)")

out = os.path.join(ROOT, "models", "model_y_juniper", "standalone", PARAMS["name"])
os.makedirs(os.path.dirname(out), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=out + ".blend")
for obj in scene.objects:
    obj.select_set(obj.type == "MESH" and not obj.hide_render)
bpy.ops.export_scene.gltf(filepath=out + ".glb", export_format="GLB",
                          use_selection=True, export_apply=True)
bpy.ops.wm.usd_export(filepath=out + ".usd", selected_objects_only=True)
print(f"[EXPORT] {out}.blend / .glb / .usd")

# ---------------------------------------------------------------- Gazebo conversion
from mathutils import Matrix
OUT = os.path.join(ROOT, "models", "model_y_juniper", "meshes")
os.makedirs(OUT, exist_ok=True)
# convert font objects (TESLA lettering, sidewall text) to meshes
for obj in list(bpy.context.scene.objects):
    if obj.type == "FONT":
        bpy.context.view_layer.objects.active = obj
        obj.select_set(True)
        bpy.ops.object.convert(target="MESH")
        obj.select_set(False)

dg = bpy.context.evaluated_depsgraph_get()


def evaluated_copy(obj):
    ev = obj.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev, depsgraph=dg)
    me.transform(obj.matrix_world)
    new = bpy.data.objects.new(obj.name + "_gz", me)
    bpy.context.scene.collection.objects.link(new)
    for mat in obj.data.materials:
        if mat:
            me.materials.append(mat)
    return new


def join_and_decimate(objs, name, ratio):
    bpy.ops.object.select_all(action="DESELECT")
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]
    bpy.ops.object.join()
    joined = bpy.context.active_object
    joined.name = name
    if ratio < 1.0:
        mod = joined.modifiers.new("Decimate", "DECIMATE")
        mod.ratio = ratio
        bpy.context.view_layer.objects.active = joined
        bpy.ops.object.modifier_apply(modifier=mod.name)
    tris = sum(len(p.vertices) - 2 for p in joined.data.polygons)
    print(f"[GZ] {name}: {tris} tris after decimate ratio {ratio}")
    return joined


def export_glb(obj, filename):
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    path = os.path.join(OUT, filename)
    bpy.ops.export_scene.gltf(filepath=path, export_format="GLB",
                              export_yup=True, export_apply=True,
                              use_selection=True)
    print(f"[GZ] exported {path}")


# --- body: everything except wheels and ground reference
body_src = [o for o in bpy.context.scene.objects
            if o.type == "MESH"
            and not o.name.startswith("Wheel")
            and "99_Reference_Mesh" not in [c.name for c in o.users_collection]]
body = join_and_decimate([evaluated_copy(o) for o in body_src],
                         "model_y_body", 0.22)
# +Y forward -> +X forward (right side +X -> -Y)
body.data.transform(Matrix.Rotation(math.radians(-90), 4, "Z"))
body.data.update()
export_glb(body, "body.glb")

# --- one wheel (Wheel0), recentered on hub, axle along Y, face out +Y
wheel_src = [o for o in bpy.context.scene.objects
             if o.type == "MESH" and o.name.startswith("Wheel0_")]
wheel = join_and_decimate([evaluated_copy(o) for o in wheel_src],
                          "model_y_wheel", 0.40)
# hub center from bounds of tire: use known placement of Wheel0
# (front right in standalone coords: x=+track/2, y=+wheelbase/2)
hub = Vector((0.818, 1.445, 0.356))
wheel.data.transform(Matrix.Translation(-hub))
# axle X -> Y, outer face (+X) -> +Y (left-side outward in Gazebo)
wheel.data.transform(Matrix.Rotation(math.radians(90), 4, "Z"))
# tread blocks overshoot the 0.356 m tire radius; scale to spec
wheel.data.transform(Matrix.Diagonal((0.947, 1.0, 1.0, 1.0)))
wheel.data.update()
export_glb(wheel, "wheel.glb")

for obj, label in ((body, "body"), (wheel, "wheel")):
    xs = [v.co.x for v in obj.data.vertices]
    ys = [v.co.y for v in obj.data.vertices]
    zs = [v.co.z for v in obj.data.vertices]
    print(f"[GZ] {label} bounds x[{min(xs):.3f},{max(xs):.3f}] "
          f"y[{min(ys):.3f},{max(ys):.3f}] z[{min(zs):.3f},{max(zs):.3f}]")
