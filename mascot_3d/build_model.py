"""
Build the high-quality 3D mascot model matching the concept art in Blender 4.2 (Iteration 2 - Refined).
Refinements over v1:
- True saturated vinyl scarlet-red shader & rich warm cream / dark espresso materials + peach studio lighting
- Generous rounded toy bevels & concave step fillets on the 3-step staircase body + limb socket dimples
- Lowered, slightly fuller floating diamond with crisp overhead contact shadow on Step 3
- Deeper espresso glossy eyes, natural welcoming arched brows, slightly wider cute smile + full talking/joy/effort morphs
- Unified seamless manifold quad-topology 4-finger gloved hands (zero finger-palm pinching!)
- Sculpted chunky sneaker silhouette with concave instep dip, bulbous toe box, and crisp sole rim
- Expanded studio cyclorama so 360-degree camera angles never clip behind the wall
"""

import math
import os
import bpy
import bmesh
from mathutils import Vector, Matrix


PROJECT_DIR = r"c:\Users\user\Documents\ChatGPT\агент\mascot_3d"
BLEND_MODEL_PATH = os.path.join(PROJECT_DIR, "mascot_model.blend")


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def set_smooth_with_subsurf(obj, levels=2, render_levels=3):
    for p in obj.data.polygons:
        p.use_smooth = True
    mod = obj.modifiers.new(name="Subsurf", type="SUBSURF")
    mod.levels = levels
    mod.render_levels = render_levels
    mod.boundary_smooth = "PRESERVE_CORNERS"
    return mod


def make_collection(name, parent=None):
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


# ---------------------------------------------------------------------------
# MATERIALS (PBR + Subtle Subsurface + Studio Vinyl/Clay Finish)
# ---------------------------------------------------------------------------

def create_materials():
    mats = {}

    # 1. Vibrant Rich Scarlet-Cherry Toy Vinyl (matches #e8251f in concept art!)
    mat_red = bpy.data.materials.new("Mat_RedBody")
    mat_red.use_nodes = True
    nt = mat_red.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.74, 0.011, 0.007, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.23
    bsdf.inputs["IOR"].default_value = 1.49
    bsdf.inputs["Specular IOR Level"].default_value = 0.50
    bsdf.inputs["Subsurface Weight"].default_value = 0.03
    bsdf.inputs["Subsurface Radius"].default_value = (0.25, 0.03, 0.02)
    bsdf.inputs["Subsurface Scale"].default_value = 0.02
    bsdf.inputs["Coat Weight"].default_value = 0.16
    bsdf.inputs["Coat Roughness"].default_value = 0.14

    tex_coord = nt.nodes.new("ShaderNodeTexCoord")
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 70.0
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.55
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.010
    bump.inputs["Distance"].default_value = 0.002

    nt.links.new(tex_coord.outputs["Object"], noise.inputs["Vector"])
    nt.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    nt.links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["red"] = mat_red

    # 2. Dark Warm Charcoal Rubber (arms & legs, matches #443935)
    mat_limb = bpy.data.materials.new("Mat_DarkLimb")
    mat_limb.use_nodes = True
    nt = mat_limb.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.056, 0.042, 0.037, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.42
    bsdf.inputs["Specular IOR Level"].default_value = 0.42
    bsdf.inputs["Sheen Weight"].default_value = 0.08
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["limb"] = mat_limb

    # 3. Warm Ivory Cream Satin (gloves & shoes, matches #f4d7be / #e7c8b2)
    mat_cream = bpy.data.materials.new("Mat_WarmCream")
    mat_cream.use_nodes = True
    nt = mat_cream.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.91, 0.72, 0.54, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.40
    bsdf.inputs["Specular IOR Level"].default_value = 0.35
    bsdf.inputs["Subsurface Weight"].default_value = 0.04
    bsdf.inputs["Subsurface Radius"].default_value = (0.25, 0.18, 0.12)
    bsdf.inputs["Subsurface Scale"].default_value = 0.02
    bsdf.inputs["Sheen Weight"].default_value = 0.12
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["cream"] = mat_cream

    # 4. Deep Glossy Espresso Eye Enamel (matches #2a0702, clean single catchlight without softbox rectangle glare)
    mat_eye = bpy.data.materials.new("Mat_EyeGloss")
    mat_eye.use_nodes = True
    nt = mat_eye.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.018, 0.0022, 0.0011, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.24
    bsdf.inputs["Specular IOR Level"].default_value = 0.22
    bsdf.inputs["Coat Weight"].default_value = 0.0
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["eye"] = mat_eye

    # 5. Crisp White Eye Catchlight
    mat_catch = bpy.data.materials.new("Mat_EyeCatchlight")
    mat_catch.use_nodes = True
    nt = mat_catch.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.99, 0.98, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.05
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.98, 0.95, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.90
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["catchlight"] = mat_catch

    # 6. Dark Espresso Brows & Mouth Rim
    mat_brow = bpy.data.materials.new("Mat_FaceDark")
    mat_brow.use_nodes = True
    nt = mat_brow.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.020, 0.0025, 0.0014, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.28
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["face_dark"] = mat_brow

    # 7. Deep Mouth Cavity
    mat_cavity = bpy.data.materials.new("Mat_MouthCavity")
    mat_cavity.use_nodes = True
    nt = mat_cavity.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.024, 0.003, 0.004, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.72
    bsdf.inputs["Specular IOR Level"].default_value = 0.05
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["cavity"] = mat_cavity

    # 8. Coral Pink Tongue
    mat_tongue = bpy.data.materials.new("Mat_Tongue")
    mat_tongue.use_nodes = True
    nt = mat_tongue.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.85, 0.20, 0.24, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.34
    bsdf.inputs["Subsurface Weight"].default_value = 0.15
    bsdf.inputs["Subsurface Scale"].default_value = 0.015
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["tongue"] = mat_tongue

    # 9. Cartoon Teeth
    mat_teeth = bpy.data.materials.new("Mat_Teeth")
    mat_teeth.use_nodes = True
    nt = mat_teeth.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.98, 0.94, 0.89, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.20
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["teeth"] = mat_teeth

    # 10. Warm Peach Studio Backdrop (matches #fcecdf)
    mat_bg = bpy.data.materials.new("Mat_StudioBackdrop")
    mat_bg.use_nodes = True
    nt = mat_bg.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (1.0, 0.85, 0.72, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.94
    bsdf.inputs["Specular IOR Level"].default_value = 0.02
    bsdf.inputs["Emission Color"].default_value = (1.0, 0.86, 0.75, 1.0)
    bsdf.inputs["Emission Strength"].default_value = 0.12
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["backdrop"] = mat_bg

    # 11. Subtle Dark Limb Socket Rim
    mat_socket = bpy.data.materials.new("Mat_SocketShadow")
    mat_socket.use_nodes = True
    nt = mat_socket.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Base Color"].default_value = (0.16, 0.010, 0.008, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.55
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    mats["socket"] = mat_socket

    return mats


# ---------------------------------------------------------------------------
# GEOMETRY BUILDERS
# ---------------------------------------------------------------------------

def build_staircase_body(col, mats):
    """
    Build all-quad subdivided 3-step staircase block with plush vinyl bevels
    and clean concave step fillets.
    Dimensions:
      X: [-0.63, +0.63] (3 steps of 0.42m each)
      Y: [-0.195, +0.195] (0.39m depth)
      Bottom Z: 0.54
      Step 1 Z: 0.94, Step 2 Z: 1.22, Step 3 Z: 1.54
    """
    xs = [
        -0.63, -0.575, -0.47, -0.34, -0.265,
        -0.21, -0.155, -0.06, 0.06, 0.155,
        0.21, 0.265, 0.34, 0.47, 0.575, 0.63
    ]
    ys = [-0.195, -0.14, -0.065, 0.0, 0.065, 0.14, 0.195]
    zs = [
        0.54, 0.595, 0.69, 0.80, 0.885,
        0.94, 0.995, 1.08, 1.165,
        1.22, 1.275, 1.38, 1.485, 1.54
    ]

    nx, ny, nz = len(xs) - 1, len(ys) - 1, len(zs) - 1

    def cell_solid(ix, iy, iz):
        xc = 0.5 * (xs[ix] + xs[ix + 1])
        zc = 0.5 * (zs[iz] + zs[iz + 1])
        if xc < -0.21:
            return zc < 0.94
        elif xc < 0.21:
            return zc < 1.22
        else:
            return zc < 1.54

    bm = bmesh.new()
    verts = {}

    def get_v(i, j, k):
        key = (i, j, k)
        if key not in verts:
            verts[key] = bm.verts.new((xs[i], ys[j], zs[k]))
        return verts[key]

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                if not cell_solid(ix, iy, iz):
                    continue
                if ix == 0 or not cell_solid(ix - 1, iy, iz):
                    bm.faces.new((get_v(ix, iy + 1, iz), get_v(ix, iy, iz), get_v(ix, iy, iz + 1), get_v(ix, iy + 1, iz + 1)))
                if ix == nx - 1 or not cell_solid(ix + 1, iy, iz):
                    bm.faces.new((get_v(ix + 1, iy, iz), get_v(ix + 1, iy + 1, iz), get_v(ix + 1, iy + 1, iz + 1), get_v(ix + 1, iy, iz + 1)))
                if iy == 0 or not cell_solid(ix, iy - 1, iz):
                    bm.faces.new((get_v(ix, iy, iz), get_v(ix + 1, iy, iz), get_v(ix + 1, iy, iz + 1), get_v(ix, iy, iz + 1)))
                if iy == ny - 1 or not cell_solid(ix, iy + 1, iz):
                    bm.faces.new((get_v(ix + 1, iy + 1, iz), get_v(ix, iy + 1, iz), get_v(ix, iy + 1, iz + 1), get_v(ix + 1, iy + 1, iz + 1)))
                if iz == 0 or not cell_solid(ix, iy, iz - 1):
                    bm.faces.new((get_v(ix, iy + 1, iz), get_v(ix + 1, iy + 1, iz), get_v(ix + 1, iy, iz), get_v(ix, iy, iz)))
                if iz == nz - 1 or not cell_solid(ix, iy, iz + 1):
                    bm.faces.new((get_v(ix, iy, iz + 1), get_v(ix + 1, iy, iz + 1), get_v(ix + 1, iy + 1, iz + 1), get_v(ix, iy + 1, iz + 1)))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.edges.ensure_lookup_table()
    sharp_edges = [
        e for e in bm.edges
        if len(e.link_faces) == 2 and e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0) > math.radians(45)
    ]

    bmesh.ops.bevel(
        bm,
        geom=sharp_edges,
        offset=0.040,
        offset_type="OFFSET",
        segments=2,
        profile=0.5,
        affect="EDGES",
        clamp_overlap=True,
        miter_outer="ARC",
        miter_inner="ARC",
    )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    for v in bm.verts:
        v.co += v.normal * 0.004

    mesh = bpy.data.meshes.new("Mesh_Body")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new("Mascot_Body", mesh)
    col.objects.link(obj)
    obj.data.materials.append(mats["red"])
    set_smooth_with_subsurf(obj, levels=2, render_levels=3)
    return obj


def build_socket_ring(col, mats, name, loc, rot_euler, radius=0.044):
    """Build a subtle recessed dark collar ring at limb attachment points for natural ambient occlusion."""
    bm = bmesh.new()
    n_maj, n_min = 24, 10
    r_maj, r_min = radius, 0.0055
    rings = []
    for i in range(n_maj):
        a = (i / n_maj) * 2.0 * math.pi
        cx = math.cos(a) * r_maj
        cy = math.sin(a) * r_maj
        ring = []
        for j in range(n_min):
            b = (j / n_min) * 2.0 * math.pi
            rr = r_maj + math.cos(b) * r_min
            pz = math.sin(b) * r_min
            ring.append(bm.verts.new((math.cos(a) * rr, math.sin(a) * rr, pz)))
        rings.append(ring)
    for i in range(n_maj):
        i2 = (i + 1) % n_maj
        for j in range(n_min):
            j2 = (j + 1) % n_min
            bm.faces.new((rings[i][j], rings[i2][j], rings[i2][j2], rings[i][j2]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Mesh_" + name)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.location = loc
    obj.rotation_euler = rot_euler
    obj.data.materials.append(mats["socket"])
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def build_diamond(col, mats):
    """
    Floating rounded diamond above Step 3.
    Centered at (0.42, 0.0, 1.875) -> ~0.075m gap above Step 3 top (1.54),
    size ~0.39m x 0.39m rotated 45 deg around Y with thick plush bevels.
    """
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co.x *= 0.385
        v.co.y *= 0.175
        v.co.z *= 0.385

    bmesh.ops.subdivide_edges(bm, edges=bm.edges[:], cuts=2, use_grid_fill=True)
    bm.edges.ensure_lookup_table()
    sharp = [e for e in bm.edges if len(e.link_faces) == 2 and e.link_faces[0].normal.angle(e.link_faces[1].normal, 0.0) > math.radians(35)]
    bmesh.ops.bevel(
        bm,
        geom=sharp,
        offset=0.048,
        offset_type="OFFSET",
        segments=3,
        profile=0.5,
        affect="EDGES",
        clamp_overlap=True,
        miter_outer="ARC",
    )
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    for v in bm.verts:
        r_xz = math.sqrt(v.co.x ** 2 + v.co.z ** 2) / 0.27
        pillow = max(0.0, 1.0 - r_xz ** 2) * 0.016
        if abs(v.co.y) > 0.04:
            v.co.y += math.copysign(pillow, v.co.y)

    rot = Matrix.Rotation(math.radians(45.0), 4, "Y")
    bmesh.ops.transform(bm, matrix=rot, verts=bm.verts)
    for v in bm.verts:
        v.co.z *= 1.06

    mesh = bpy.data.meshes.new("Mesh_Diamond")
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new("Mascot_Diamond", mesh)
    col.objects.link(obj)
    obj.location = (0.42, 0.0, 1.875)
    obj.data.materials.append(mats["red"])
    set_smooth_with_subsurf(obj, levels=2, render_levels=3)
    return obj


def build_face_features(col, mats):
    """
    Build 3D facial features on Step 3 front face (Y ~ -0.197):
    - Deep espresso glossy eyes with crisp catchlights and Blink/Happy/Wide/Squint Shape Keys
    - Friendly welcoming arched eyebrows with Raise/Furrow/Sad Shape Keys
    - Continuous 3D lip loop + cavity + tongue + teeth with Talk_A/Talk_O/Talk_E/Smile_Open/Smile_Wide/Effort Shape Keys
    """
    face_y = -0.197
    objs = {}

    # --- EYES ---
    eye_specs = [
        ("Mascot_Eye_R", 0.358, 1.376),
        ("Mascot_Eye_L", 0.526, 1.376),
    ]
    for ename, ex, ez in eye_specs:
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=28, v_segments=20, radius=1.0)
        for v in bm.verts:
            v.co.x *= 0.023
            v.co.y *= 0.013
            v.co.z *= 0.039
            if v.co.y > 0:
                v.co.y *= 0.35
        mesh = bpy.data.meshes.new("Mesh_" + ename)
        bm.to_mesh(mesh)
        bm.free()

        eye = bpy.data.objects.new(ename, mesh)
        col.objects.link(eye)
        eye.location = (ex, face_y, ez)
        eye.data.materials.append(mats["eye"])
        set_smooth_with_subsurf(eye, levels=1, render_levels=2)

        eye.shape_key_add(name="Basis")
        basis = eye.data.shape_keys.key_blocks["Basis"].data

        sk_blink = eye.shape_key_add(name="Blink")
        for i in range(len(basis)):
            co = basis[i].co.copy()
            nx = co.x / 0.023
            co.z = co.z * 0.13 - 0.009 - 0.005 * (1.0 - nx * nx)
            co.x *= 1.10
            sk_blink.data[i].co = co

        sk_happy = eye.shape_key_add(name="Happy")
        for i in range(len(basis)):
            co = basis[i].co.copy()
            nx = co.x / 0.023
            co.z = co.z * 0.18 + 0.014 * (1.0 - nx * nx * 1.15)
            co.x *= 1.14
            sk_happy.data[i].co = co

        sk_wide = eye.shape_key_add(name="Wide")
        for i in range(len(basis)):
            co = basis[i].co.copy()
            co.x *= 1.22
            co.z *= 1.22
            co.y *= 1.15
            sk_wide.data[i].co = co

        sk_squint = eye.shape_key_add(name="Squint")
        for i in range(len(basis)):
            co = basis[i].co.copy()
            co.z = co.z * 0.55 + 0.006
            co.x *= 1.08
            sk_squint.data[i].co = co

        # Primary upper-right crisp catchlight
        bm_c = bmesh.new()
        bmesh.ops.create_uvsphere(bm_c, u_segments=14, v_segments=10, radius=0.0052)
        for v in bm_c.verts:
            v.co.y *= 0.40
        m_c = bpy.data.meshes.new("Mesh_Catch_" + ename)
        bm_c.to_mesh(m_c)
        bm_c.free()
        catch = bpy.data.objects.new(ename + "_Catchlight", m_c)
        col.objects.link(catch)
        catch.parent = eye
        catch.location = (0.0068, -0.0126, 0.0145)
        catch.data.materials.append(mats["catchlight"])
        catch.visible_shadow = False
        for p in catch.data.polygons:
            p.use_smooth = True

        objs[ename] = eye
        objs[ename + "_Catch"] = catch

    # --- EYEBROWS (Warm friendly upward arches matching concept art!) ---
    # side = +1 for Right brow (viewer left X=0.344), -1 for Left brow (viewer right X=0.538)
    brow_specs = [
        ("Mascot_Brow_R", 0.346, 1.442, 1.0),
        ("Mascot_Brow_L", 0.536, 1.444, -1.0),
    ]
    for bname, bx, bz, side in brow_specs:
        bm = bmesh.new()
        segs_u = 16
        segs_v = 10
        r_tube = 0.0072
        width = 0.050
        rings = []
        for iu in range(segs_u + 1):
            t = (iu / segs_u) * 2.0 - 1.0  # -1 (left) .. +1 (right)
            px = t * (width * 0.5)
            # Friendly arch: higher toward inner brow (+0.004 * side * t), lower outer tail!
            pz = 0.010 * (1.0 - t * t) + 0.0045 * side * t
            taper = math.sqrt(max(0.06, 1.0 - (t * 0.95) ** 4))
            dz_dx = (-2.0 * 0.010 * t / (width * 0.5)) + (0.0045 * side / (width * 0.5))
            tan = Vector((1.0, 0.0, dz_dx)).normalized()
            nrm = Vector((-tan.z, 0.0, tan.x)).normalized()
            binrm = Vector((0.0, 1.0, 0.0))
            ring = []
            for iv in range(segs_v):
                ang = (iv / segs_v) * 2.0 * math.pi
                pt = Vector((px, 0.0, pz)) + (nrm * math.cos(ang) + binrm * math.sin(ang)) * (r_tube * taper)
                ring.append(bm.verts.new(pt))
            rings.append(ring)

        for iu in range(segs_u):
            for iv in range(segs_v):
                iv2 = (iv + 1) % segs_v
                bm.faces.new((rings[iu][iv], rings[iu + 1][iv], rings[iu + 1][iv2], rings[iu][iv2]))
        bm.faces.new(rings[0][::-1])
        bm.faces.new(rings[-1])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

        mesh = bpy.data.meshes.new("Mesh_" + bname)
        bm.to_mesh(mesh)
        bm.free()

        brow = bpy.data.objects.new(bname, mesh)
        col.objects.link(brow)
        brow.location = (bx, face_y - 0.001, bz)
        brow.data.materials.append(mats["face_dark"])
        set_smooth_with_subsurf(brow, levels=1, render_levels=2)

        brow.shape_key_add(name="Basis")
        basis_verts = brow.data.shape_keys.key_blocks["Basis"].data

        sk_up = brow.shape_key_add(name="Raise")
        for i in range(len(basis_verts)):
            co = basis_verts[i].co.copy()
            nx = co.x / 0.025
            co.z += 0.018 + 0.008 * (1.0 - nx * nx)
            sk_up.data[i].co = co

        sk_furrow = brow.shape_key_add(name="Furrow")
        for i in range(len(basis_verts)):
            co = basis_verts[i].co.copy()
            nx = co.x / 0.025
            inner = nx * side
            co.z -= 0.008 + 0.015 * inner
            sk_furrow.data[i].co = co

        sk_sad = brow.shape_key_add(name="Sad")
        for i in range(len(basis_verts)):
            co = basis_verts[i].co.copy()
            nx = co.x / 0.025
            inner = nx * side
            co.z += 0.010 * inner - 0.005
            sk_sad.data[i].co = co

        objs[bname] = brow

    # --- ANIMATABLE 3D MOUTH ASSEMBLY ---
    mouth_x = 0.442
    mouth_z = 1.334
    mouth_y = face_y - 0.001

    bm_lip = bmesh.new()
    n_u = 32
    n_v = 10
    r_lip = 0.0072

    def eval_smile_center(u_norm):
        if u_norm <= 0.5:
            s = u_norm * 2.0
        else:
            s = 1.0 - (u_norm - 0.5) * 2.0
        t = s * 2.0 - 1.0
        px = t * 0.041
        pz = -0.012 + 0.021 * (t * t)
        return px, pz, t, (u_norm <= 0.5)

    rings = []
    for iu in range(n_u):
        u_norm = iu / n_u
        px, pz, t, is_lower = eval_smile_center(u_norm)
        dt = 0.001
        dx = 0.041 * dt
        dz = 0.021 * 2.0 * t * dt
        sign = 1.0 if is_lower else -1.0
        tan = Vector((dx * sign, 0.0, dz * sign)).normalized()
        nrm = Vector((-tan.z, 0.0, tan.x)).normalized()
        binrm = Vector((0.0, 1.0, 0.0))
        ring = []
        for iv in range(n_v):
            ang = (iv / n_v) * 2.0 * math.pi
            pt = Vector((px, 0.0, pz)) + (nrm * math.cos(ang) + binrm * math.sin(ang)) * r_lip
            ring.append(bm_lip.verts.new(pt))
        rings.append(ring)

    for iu in range(n_u):
        iu2 = (iu + 1) % n_u
        for iv in range(n_v):
            iv2 = (iv + 1) % n_v
            bm_lip.faces.new((rings[iu][iv], rings[iu2][iv], rings[iu2][iv2], rings[iu][iv2]))
    bmesh.ops.recalc_face_normals(bm_lip, faces=bm_lip.faces)

    mesh_lip = bpy.data.meshes.new("Mesh_Mouth_Lip")
    bm_lip.to_mesh(mesh_lip)
    bm_lip.free()

    mouth_lip = bpy.data.objects.new("Mascot_Mouth_Lip", mesh_lip)
    col.objects.link(mouth_lip)
    mouth_lip.location = (mouth_x, mouth_y, mouth_z)
    mouth_lip.data.materials.append(mats["face_dark"])
    set_smooth_with_subsurf(mouth_lip, levels=1, render_levels=2)

    bm_cav = bmesh.new()
    cav_center = bm_cav.verts.new((0.0, 0.0014, 0.0))
    cav_ring = []
    for iu in range(n_u):
        u_norm = iu / n_u
        px, pz, t, is_lower = eval_smile_center(u_norm)
        cav_ring.append(bm_cav.verts.new((px, 0.0014, pz)))
    for iu in range(n_u):
        iu2 = (iu + 1) % n_u
        bm_cav.faces.new((cav_center, cav_ring[iu], cav_ring[iu2]))
    bmesh.ops.recalc_face_normals(bm_cav, faces=bm_cav.faces)
    for f in bm_cav.faces:
        if f.normal.y > 0:
            f.normal_flip()

    mesh_cav = bpy.data.meshes.new("Mesh_Mouth_Cavity")
    bm_cav.to_mesh(mesh_cav)
    bm_cav.free()

    mouth_cav = bpy.data.objects.new("Mascot_Mouth_Cavity", mesh_cav)
    col.objects.link(mouth_cav)
    mouth_cav.location = (mouth_x, mouth_y + 0.0005, mouth_z)
    mouth_cav.data.materials.append(mats["cavity"])
    for p in mouth_cav.data.polygons:
        p.use_smooth = True

    bm_tng = bmesh.new()
    bmesh.ops.create_uvsphere(bm_tng, u_segments=20, v_segments=14, radius=1.0)
    for v in bm_tng.verts:
        v.co.x *= 0.020
        v.co.y *= 0.0028
        v.co.z *= 0.011
    mesh_tng = bpy.data.meshes.new("Mesh_Mouth_Tongue")
    bm_tng.to_mesh(mesh_tng)
    bm_tng.free()
    tng_orig = [v.co.copy() for v in mesh_tng.vertices]

    mouth_tongue = bpy.data.objects.new("Mascot_Mouth_Tongue", mesh_tng)
    col.objects.link(mouth_tongue)
    mouth_tongue.location = (mouth_x, mouth_y - 0.0010, mouth_z - 0.012)
    mouth_tongue.data.materials.append(mats["tongue"])
    set_smooth_with_subsurf(mouth_tongue, levels=1, render_levels=2)

    bm_tth = bmesh.new()
    bmesh.ops.create_cube(bm_tth, size=1.0)
    bmesh.ops.subdivide_edges(bm_tth, edges=bm_tth.edges[:], cuts=2, use_grid_fill=True)
    for v in bm_tth.verts:
        v.co.x *= 0.038
        v.co.y *= 0.0024
        v.co.z *= 0.0080
    mesh_tth = bpy.data.meshes.new("Mesh_Mouth_Teeth")
    bm_tth.to_mesh(mesh_tth)
    bm_tth.free()
    tth_orig = [v.co.copy() for v in mesh_tth.vertices]

    mouth_teeth = bpy.data.objects.new("Mascot_Mouth_Teeth", mesh_tth)
    col.objects.link(mouth_teeth)
    mouth_teeth.location = (mouth_x, mouth_y - 0.0006, mouth_z + 0.008)
    mouth_teeth.data.materials.append(mats["teeth"])
    set_smooth_with_subsurf(mouth_teeth, levels=1, render_levels=2)

    for obj in (mouth_lip, mouth_cav, mouth_tongue, mouth_teeth):
        obj.shape_key_add(name="Basis")

    sk_tng_b = mouth_tongue.data.shape_keys.key_blocks["Basis"]
    sk_tth_b = mouth_teeth.data.shape_keys.key_blocks["Basis"]
    for i, co in enumerate(tng_orig):
        sk_tng_b.data[i].co = Vector((co.x * 0.01, co.y * 0.01 + 0.004, co.z * 0.01))
    for i, co in enumerate(tth_orig):
        sk_tth_b.data[i].co = Vector((co.x * 0.01, co.y * 0.01 + 0.004, co.z * 0.01))

    def make_mouth_shape(key_name, fn_curve, tng=(0.0, 0.0, 0.0, False), tth=(0.0, 0.0, 0.0, False)):
        sk_lip = mouth_lip.shape_key_add(name=key_name)
        sk_cav = mouth_cav.shape_key_add(name=key_name)
        sk_tng = mouth_tongue.shape_key_add(name=key_name)
        sk_tth = mouth_teeth.shape_key_add(name=key_name)

        lip_basis = mouth_lip.data.shape_keys.key_blocks["Basis"].data
        cav_basis = mouth_cav.data.shape_keys.key_blocks["Basis"].data

        cx_sum, cz_sum = 0.0, 0.0
        for iu in range(n_u):
            u_norm = iu / n_u
            old_x, old_z, t, is_lower = eval_smile_center(u_norm)
            new_x, new_z = fn_curve(t, is_lower)
            dx = new_x - old_x
            dz = new_z - old_z
            cx_sum += new_x
            cz_sum += new_z
            for iv in range(n_v):
                idx = iu * n_v + iv
                co = lip_basis[idx].co.copy()
                co.x += dx
                co.z += dz
                sk_lip.data[idx].co = co
            c_co = cav_basis[1 + iu].co.copy()
            c_co.x = new_x
            c_co.z = new_z
            c_co.y = 0.0014
            sk_cav.data[1 + iu].co = c_co
        sk_cav.data[0].co = Vector((cx_sum / n_u, 0.0014, cz_sum / n_u))

        tsx, tsz, toz, tshow = tng
        for i, co in enumerate(tng_orig):
            if tshow:
                sk_tng.data[i].co = Vector((co.x * tsx, co.y, co.z * tsz + toz))
            else:
                sk_tng.data[i].co = Vector((co.x * 0.01, co.y * 0.01 + 0.004, co.z * 0.01))

        hsx, hsz, hoz, hshow = tth
        for i, co in enumerate(tth_orig):
            if hshow:
                sk_tth.data[i].co = Vector((co.x * hsx, co.y, co.z * hsz + hoz))
            else:
                sk_tth.data[i].co = Vector((co.x * 0.01, co.y * 0.01 + 0.004, co.z * 0.01))

    make_mouth_shape(
        "Talk_A",
        lambda t, low: (t * 0.036, (-0.024 + 0.028 * t * t) if low else (0.011 - 0.007 * t * t)),
        tng=(0.95, 0.85, -0.005, True),
        tth=(0.82, 0.88, -0.0045, True),
    )
    make_mouth_shape(
        "Talk_O",
        lambda t, low: (
            t * 0.021 * math.sqrt(max(0.15, 1.0 - 0.45 * t * t)),
            (-0.025 + 0.025 * t * t) if low else (0.019 - 0.019 * t * t),
        ),
        tng=(0.60, 0.60, -0.006, True),
        tth=(0.0, 0.0, 0.0, False),
    )
    make_mouth_shape(
        "Talk_E",
        lambda t, low: (t * 0.044, (-0.014 + 0.020 * t * t) if low else (0.010 - 0.004 * t * t)),
        tng=(0.92, 0.65, 0.002, True),
        tth=(0.98, 0.78, -0.0040, True),
    )
    make_mouth_shape(
        "Smile_Open",
        lambda t, low: (t * 0.047, (-0.030 + 0.040 * t * t) if low else (0.010 - 0.001 * t * t)),
        tng=(1.05, 0.90, -0.007, True),
        tth=(1.00, 0.90, -0.0038, True),
    )
    make_mouth_shape(
        "Smile_Wide",
        lambda t, low: (t * 0.049, -0.014 + 0.028 * (t * t)),
        tng=(0.0, 0.0, 0.0, False),
        tth=(0.0, 0.0, 0.0, False),
    )
    make_mouth_shape(
        "Effort",
        lambda t, low: (t * 0.034, -0.004 + 0.004 * (t * t) + 0.004 * math.sin(t * math.pi)),
        tng=(0.0, 0.0, 0.0, False),
        tth=(0.0, 0.0, 0.0, False),
    )

    objs["Mascot_Mouth_Lip"] = mouth_lip
    objs["Mascot_Mouth_Cavity"] = mouth_cav
    objs["Mascot_Mouth_Tongue"] = mouth_tongue
    objs["Mascot_Mouth_Teeth"] = mouth_teeth
    return objs


def build_rubber_limb_mesh(name, start, end, radius, segments=22, rings=28, tip_taper=1.0):
    bm = bmesh.new()
    p0 = Vector(start)
    p1 = Vector(end)
    axis = p1 - p0
    dir_v = axis.normalized()
    up_ref = Vector((0, 1, 0)) if abs(dir_v.y) < 0.9 else Vector((1, 0, 0))
    u = dir_v.cross(up_ref).normalized()
    v = dir_v.cross(u).normalized()

    loop_rings = []
    for ir in range(rings + 1):
        t = ir / rings
        c = p0.lerp(p1, t)
        # Taper smoothly only in final 8% inside the cuff/collar so tip never peeks through!
        if tip_taper < 1.0 and t > 0.90:
            k = (t - 0.90) / 0.10
            r_cur = radius * (1.0 - (1.0 - tip_taper) * k * k)
        else:
            r_cur = radius
        ring = []
        for iseg in range(segments):
            ang = (iseg / segments) * 2.0 * math.pi
            pt = c + (u * math.cos(ang) + v * math.sin(ang)) * r_cur
            ring.append(bm.verts.new(pt))
        loop_rings.append(ring)

    for ir in range(rings):
        for iseg in range(segments):
            iseg2 = (iseg + 1) % segments
            bm.faces.new((loop_rings[ir][iseg], loop_rings[ir][iseg2], loop_rings[ir + 1][iseg2], loop_rings[ir + 1][iseg]))

    bm.faces.new(loop_rings[0][::-1])
    bm.faces.new(loop_rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    mesh = bpy.data.meshes.new("Mesh_" + name)
    bm.to_mesh(mesh)
    bm.free()
    return mesh


def build_gloved_hand(col, mats, name, side_sign):
    """
    Build a UNIFIED MANIFOLD ALL-QUAD cartoon glove (cuff + chubby padded palm + 4 plump smooth digits)!
    Uses open-loop edge-ring extrusion with evenly spaced 60-degree circularized 6-gon rings
    (zero internal crossing faces!) so Subsurf creates completely smooth, plump cartoon fingers
    with natural webbing and zero pinching or ribbing artifacts!
    """
    bm = bmesh.new()

    px_vals = [0.008, 0.044, 0.082, 0.116]
    py_vals = [-0.038, 0.0, 0.038]
    pz_vals = [-0.060, -0.021, 0.021, 0.060]

    nx, ny, nz = len(px_vals) - 1, len(py_vals) - 1, len(pz_vals) - 1
    p_verts = {}

    def gv(i, j, k):
        key = (i, j, k)
        if key not in p_verts:
            x = px_vals[i]
            y = py_vals[j]
            z = pz_vals[k]
            if i == 0:
                y *= 1.02
                z *= 0.88
            elif i == 1:
                y *= 1.06
                z *= 0.98
            elif i == 2:
                y *= 1.08
                z *= 1.06
            elif i == 3:
                y *= 0.95
                z *= 1.02
            p_verts[key] = bm.verts.new((x * side_sign, y, z))
        return p_verts[key]

    finger_faces = {0: [], 1: [], 2: []}
    thumb_faces = []

    for ix in range(nx):
        for iy in range(ny):
            for iz in range(nz):
                if ix == 0:
                    bm.faces.new((gv(ix, iy + 1, iz), gv(ix, iy, iz), gv(ix, iy, iz + 1), gv(ix, iy + 1, iz + 1)))
                if ix == nx - 1:
                    f = bm.faces.new((gv(ix + 1, iy, iz), gv(ix + 1, iy + 1, iz), gv(ix + 1, iy + 1, iz + 1), gv(ix + 1, iy, iz + 1)))
                    finger_faces[iz].append(f)
                if iy == 0:
                    bm.faces.new((gv(ix, iy, iz), gv(ix + 1, iy, iz), gv(ix + 1, iy, iz + 1), gv(ix, iy, iz + 1)))
                if iy == ny - 1:
                    bm.faces.new((gv(ix + 1, iy + 1, iz), gv(ix, iy + 1, iz), gv(ix, iy + 1, iz + 1), gv(ix + 1, iy + 1, iz + 1)))
                if iz == 0:
                    bm.faces.new((gv(ix, iy + 1, iz), gv(ix + 1, iy + 1, iz), gv(ix + 1, iy, iz), gv(ix, iy, iz)))
                if iz == nz - 1:
                    f = bm.faces.new((gv(ix, iy, iz + 1), gv(ix + 1, iy, iz + 1), gv(ix + 1, iy + 1, iz + 1), gv(ix, iy + 1, iz + 1)))
                    if ix == 1:
                        thumb_faces.append(f)

    if side_sign < 0:
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    # Record ordered boundary edge loops for each digit BEFORE deleting the interior cap faces!
    def extract_ordered_loop(faces_pair):
        edge_counts = {}
        for f in faces_pair:
            for e in f.edges:
                edge_counts[e] = edge_counts.get(e, 0) + 1
        b_edges = [e for e, cnt in edge_counts.items() if cnt == 1]
        # Walk boundary edges in consistent order around faces_pair normal
        # Pick starting edge from first face where it matches face vertex loop order
        f0 = faces_pair[0]
        start_v = None
        next_v = None
        for i in range(len(f0.verts)):
            v1 = f0.verts[i]
            v2 = f0.verts[(i + 1) % len(f0.verts)]
            for e in b_edges:
                if (e.verts[0] == v1 and e.verts[1] == v2) or (e.verts[0] == v2 and e.verts[1] == v1):
                    start_v, next_v = v1, v2
                    break
            if start_v is not None:
                break
        ordered = [start_v, next_v]
        used = set()
        for e in b_edges:
            if set(e.verts) == {start_v, next_v}:
                used.add(e)
                break
        while len(ordered) < len(b_edges):
            cur = ordered[-1]
            for e in b_edges:
                if e in used:
                    continue
                if e.verts[0] == cur:
                    ordered.append(e.verts[1])
                    used.add(e)
                    break
                elif e.verts[1] == cur:
                    ordered.append(e.verts[0])
                    used.add(e)
                    break
        # Delete the interior 2 faces so the loop is clean open boundary!
        bmesh.ops.delete(bm, geom=faces_pair, context="FACES_ONLY")
        return ordered

    digit_loops = [
        (extract_ordered_loop(finger_faces[2]), (0.97, -0.05, 0.14), 0.086, 0.0225, False),
        (extract_ordered_loop(finger_faces[1]), (1.00, -0.06, 0.00), 0.094, 0.0235, False),
        (extract_ordered_loop(finger_faces[0]), (0.96, -0.05, -0.15), 0.078, 0.0215, False),
        (extract_ordered_loop(thumb_faces),     (0.55, -0.22, 0.80), 0.082, 0.0245, True),
    ]

    for base_loop, dir_vec, length, rad, is_thumb in digit_loops:
        d = Vector((dir_vec[0] * side_sign, dir_vec[1], dir_vec[2])).normalized()
        n_loop = len(base_loop)  # 6 vertices
        center0 = sum((v.co for v in base_loop), Vector((0, 0, 0))) / n_loop

        # Relax root loop gently toward a clean oval web base (no pinch!)
        for v in base_loop:
            v.co = center0 + (v.co - center0) * Vector((1.0, 0.88, 0.74))

        # Compute clean orthonormal frame aligned with first vertex angle so there is zero twist!
        v0_rel = base_loop[0].co - center0
        v0_proj = (v0_rel - d * v0_rel.dot(d))
        if v0_proj.length < 1e-5:
            v0_proj = Vector((0, 1, 0))
        u_ax = v0_proj.normalized()
        w_ax = d.cross(u_ax).normalized()
        # Check winding direction of base_loop around d
        v1_rel = base_loop[1].co - center0
        v1_proj = (v1_rel - d * v1_rel.dot(d)).normalized()
        ang_sign = 1.0 if w_ax.dot(v1_proj) >= 0 else -1.0

        # Build smooth tubular rings + plump rounded dome cap
        # Ring profile: (dist_fraction, radius_multiplier)
        profile = [
            (0.14, 0.94),
            (0.38, 1.03),
            (0.66, 1.02),
            (0.84, 0.88),
            (0.95, 0.58),
            (1.00, 0.22),
        ]
        prev_ring = base_loop
        for step_i, (df, r_mul) in enumerate(profile):
            # Subtle natural curl for thumb/fingers
            curl_off = Vector((0, -0.005 * df * df, 0)) if not is_thumb else Vector((0, -0.006 * df * df, 0))
            c = center0 + d * (length * df) + curl_off
            new_ring = []
            for k in range(n_loop):
                a = ang_sign * (k / n_loop) * 2.0 * math.pi
                pt_circle = c + (u_ax * math.cos(a) + w_ax * math.sin(a)) * (rad * r_mul)
                if step_i == 0:
                    # Smooth blend from palm rectangle to clean circular 6-gon
                    pt = (prev_ring[k].co + d * (length * df)).lerp(pt_circle, 0.75)
                else:
                    pt = pt_circle
                new_ring.append(bm.verts.new(pt))
            for k in range(n_loop):
                k2 = (k + 1) % n_loop
                bm.faces.new((prev_ring[k], prev_ring[k2], new_ring[k2], new_ring[k]))
            prev_ring = new_ring

        # Cap rounded dome tip cleanly with a center tip vertex (fan of triangles -> Subsurf smooths cleanly!)
        tip_c = center0 + d * (length * 1.02) + Vector((0, -0.005, 0))
        v_tip = bm.verts.new(tip_c)
        for k in range(n_loop):
            k2 = (k + 1) % n_loop
            bm.faces.new((prev_ring[k], prev_ring[k2], v_tip))

    # Snug rolled wrist cuff torus hugging wrist root X=0.012 with inner hole > tapered tip (0.026m)!
    cuff_major_r = 0.050
    cuff_minor_r = 0.020
    n_maj = 28
    n_min = 16
    cuff_rings = []
    for imaj in range(n_maj):
        a = (imaj / n_maj) * 2.0 * math.pi
        cy = math.cos(a) * cuff_major_r * 0.94
        cz = math.sin(a) * cuff_major_r * 1.04
        ring = []
        for imin in range(n_min):
            b = (imin / n_min) * 2.0 * math.pi
            px = math.cos(b) * cuff_minor_r + 0.012
            rad_off = math.sin(b) * cuff_minor_r
            py = cy + math.cos(a) * rad_off
            pz = cz + math.sin(a) * rad_off
            ring.append(bm.verts.new((px * side_sign, py, pz)))
        cuff_rings.append(ring)
    for imaj in range(n_maj):
        imaj2 = (imaj + 1) % n_maj
        for imin in range(n_min):
            imin2 = (imin + 1) % n_min
            bm.faces.new((cuff_rings[imaj][imin], cuff_rings[imaj2][imin], cuff_rings[imaj2][imin2], cuff_rings[imaj][imin2]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Mesh_" + name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mats["cream"])
    set_smooth_with_subsurf(obj, levels=2, render_levels=3)
    return obj


def build_shoe(col, mats, name):
    """
    Build a chunky, iconic Pixar cartoon sneaker matching zoom_legs_shoes.png:
    - Ankle well centered at (0, +0.025), shoe extends forward to toe at Y = -0.24
    - Distinct concave instep dip in front of ankle collar + plump rounded toe dome!
    - Crisp horizontal sole rim step at Z ~ 0.052m!
    """
    bm = bmesh.new()
    n_ang = 36

    # (z, y_center, rx, ry, toe_bias_y, instepshift)
    # By shifting y_center forward at lower Z, we sculpt a real sneaker profile:
    # vertical heel at back (+0.115), prominent forward bulbous toe (-0.235) with an instep dip at Z=0.145!
    slices = [
        # Flat sole bottom & rounded sole bumper (Z = 0.0 .. 0.047)
        (0.000, -0.055, 0.090, 0.162, 0.11),
        (0.008, -0.056, 0.106, 0.180, 0.13),
        (0.032, -0.056, 0.109, 0.184, 0.13),
        (0.047, -0.055, 0.106, 0.179, 0.12),
        # Crisp sole-to-upper recessed groove (3 tight rings for sharp clean sneaker sole step!)
        (0.049, -0.054, 0.092, 0.165, 0.10),
        (0.053, -0.054, 0.090, 0.163, 0.10),
        (0.058, -0.053, 0.096, 0.167, 0.11),
        # Bulbous rounded toe box dome (Z = 0.088 .. 0.116)
        (0.088, -0.050, 0.096, 0.165, 0.12),
        (0.116, -0.040, 0.089, 0.150, 0.10),
        # Concave sneaker instep / tongue curve!
        (0.138, -0.008, 0.078, 0.108, 0.03),
        (0.156, +0.015, 0.068, 0.078, 0.00),
        # Ankle collar neck
        (0.174, +0.025, 0.058, 0.062, 0.00),
    ]

    rings = []
    for z, yc, rx, ry, bulge in slices:
        ring = []
        for ia in range(n_ang):
            a = (ia / n_ang) * 2.0 * math.pi  # -pi/2 is -Y (toe), +pi/2 is +Y (heel)
            ca = math.cos(a)
            sa = math.sin(a)
            toe_factor = 1.0 + bulge * max(0.0, -sa)
            sq = 1.0 / ((abs(ca) ** 2.3 + abs(sa) ** 2.3) ** (1.0 / 2.3))
            px = ca * rx * toe_factor * (0.86 + 0.14 * sq)
            py = yc + sa * ry * (0.86 + 0.14 * sq)
            ring.append(bm.verts.new((px, py, z)))
        rings.append(ring)

    for iz in range(len(rings) - 1):
        for ia in range(n_ang):
            ia2 = (ia + 1) % n_ang
            bm.faces.new((rings[iz][ia], rings[iz][ia2], rings[iz + 1][ia2], rings[iz + 1][ia]))

    # Close flat sole bottom
    bot_inner = [bm.verts.new((v.co.x * 0.55, v.co.y * 0.55 - 0.025, 0.0)) for v in rings[0]]
    for ia in range(n_ang):
        ia2 = (ia + 1) % n_ang
        bm.faces.new((rings[0][ia], bot_inner[ia], bot_inner[ia2], rings[0][ia2]))
    bm.faces.new(bot_inner[::-1])

    # Recessed ankle well so dark leg tube enters cleanly
    well_outer = []
    well_inner = []
    for ia in range(n_ang):
        a = (ia / n_ang) * 2.0 * math.pi
        well_outer.append(bm.verts.new((math.cos(a) * 0.044, 0.025 + math.sin(a) * 0.044, 0.178)))
        well_inner.append(bm.verts.new((math.cos(a) * 0.036, 0.025 + math.sin(a) * 0.036, 0.140)))
    for ia in range(n_ang):
        ia2 = (ia + 1) % n_ang
        bm.faces.new((rings[-1][ia], rings[-1][ia2], well_outer[ia2], well_outer[ia]))
        bm.faces.new((well_outer[ia], well_outer[ia2], well_inner[ia2], well_inner[ia]))
    bm.faces.new(well_inner)

    # Puffy ankle collar torus around (0, +0.025, 0.188) with inner hole > leg radius (0.041m)
    col_maj_rx = 0.063
    col_maj_ry = 0.065
    col_min_r = 0.020
    n_cmin = 14
    col_rings = []
    for ia in range(n_ang):
        a = (ia / n_ang) * 2.0 * math.pi
        cx = math.cos(a) * col_maj_rx
        cy = 0.025 + math.sin(a) * col_maj_ry
        ring = []
        for ib in range(n_cmin):
            b = (ib / n_cmin) * 2.0 * math.pi
            rad = math.cos(b) * col_min_r
            pz = 0.188 + math.sin(b) * col_min_r
            px = cx + math.cos(a) * rad
            py = cy + math.sin(a) * rad
            ring.append(bm.verts.new((px, py, pz)))
        col_rings.append(ring)
    for ia in range(n_ang):
        ia2 = (ia + 1) % n_ang
        for ib in range(n_cmin):
            ib2 = (ib + 1) % n_cmin
            bm.faces.new((col_rings[ia][ib], col_rings[ia2][ib], col_rings[ia2][ib2], col_rings[ia][ib2]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    mesh = bpy.data.meshes.new("Mesh_" + name)
    bm.to_mesh(mesh)
    bm.free()

    obj = bpy.data.objects.new(name, mesh)
    col.objects.link(obj)
    obj.data.materials.append(mats["cream"])
    set_smooth_with_subsurf(obj, levels=1, render_levels=2)
    return obj


# ---------------------------------------------------------------------------
# STUDIO CYCLORAMA, LIGHTING & CAMERA
# ---------------------------------------------------------------------------

def build_studio_scene(mats):
    scene = bpy.context.scene
    col_studio = make_collection("Studio")

    # Wide, spacious studio bowl cyclorama (extends to +/-8m so back/side cameras are always inside!)
    bm = bmesh.new()
    pts_yz = [
        (-8.0, 0.0),
        (3.5, 0.0),
        (4.5, 0.20),
        (5.4, 0.70),
        (6.0, 1.50),
        (6.3, 2.60),
        (6.4, 7.50),
    ]
    rows = []
    nx = 16
    for py, pz in pts_yz:
        row = []
        for ix in range(nx + 1):
            px = -9.0 + (18.0 * ix / nx)
            row.append(bm.verts.new((px, py, pz)))
        rows.append(row)
    for r in range(len(rows) - 1):
        for ix in range(nx):
            bm.faces.new((rows[r][ix], rows[r][ix + 1], rows[r + 1][ix + 1], rows[r + 1][ix]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)

    m_bg = bpy.data.meshes.new("Mesh_Cyclorama")
    bm.to_mesh(m_bg)
    bm.free()
    bg_obj = bpy.data.objects.new("Studio_Cyclorama", m_bg)
    col_studio.objects.link(bg_obj)
    bg_obj.data.materials.append(mats["backdrop"])
    set_smooth_with_subsurf(bg_obj, levels=2, render_levels=2)

    world = bpy.data.worlds.new("World_Studio")
    scene.world = world
    world.use_nodes = True
    wn = world.node_tree.nodes
    wn.clear()
    wout = wn.new("ShaderNodeOutputWorld")
    wbg = wn.new("ShaderNodeBackground")
    wbg.inputs["Color"].default_value = (1.0, 0.90, 0.82, 1.0)
    wbg.inputs["Strength"].default_value = 0.72
    world.node_tree.links.new(wbg.outputs["Background"], wout.inputs["Surface"])

    def add_area_light(name, loc, target, energy, size, color=(1.0, 0.96, 0.92)):
        ldata = bpy.data.lights.new(name, type="AREA")
        ldata.energy = energy
        ldata.size = size
        ldata.color = color
        lobj = bpy.data.objects.new(name, ldata)
        col_studio.objects.link(lobj)
        lobj.location = loc
        direction = Vector(target) - Vector(loc)
        lobj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        return lobj

    # Warm soft studio lighting that preserves deep red saturation while keeping studio peach bright & airy
    add_area_light("Light_Key", (-1.9, -3.4, 3.2), (0.1, 0.0, 1.1), energy=225.0, size=2.2, color=(1.0, 0.96, 0.93))
    add_area_light("Light_Fill", (2.8, -2.6, 1.8), (0.0, 0.0, 1.05), energy=95.0, size=3.2, color=(1.0, 0.91, 0.84))
    # Focused overhead light directly above diamond to cast soft shadow onto Step 3 top!
    add_area_light("Light_Top", (0.42, -0.15, 3.35), (0.42, 0.0, 1.54), energy=165.0, size=0.60, color=(1.0, 0.97, 0.94))
    add_area_light("Light_Rim", (-2.2, 2.8, 2.5), (0.0, 0.0, 1.1), energy=120.0, size=2.0, color=(1.0, 0.94, 0.88))
    # Dedicated broad cyclorama wall wash so background stays soft warm peach (#FCECDF) instead of dark shadow
    add_area_light("Light_Backdrop", (0.0, 1.5, 3.8), (0.0, 6.2, 2.2), energy=950.0, size=5.5, color=(1.0, 0.92, 0.86))
    add_area_light("Light_Backdrop_Side", (-4.5, 1.2, 2.5), (3.0, 4.5, 1.5), energy=450.0, size=4.5, color=(1.0, 0.92, 0.86))

    cam_data = bpy.data.cameras.new("Camera_Main")
    cam_data.lens = 58.0
    cam_obj = bpy.data.objects.new("Camera_Main", cam_data)
    col_studio.objects.link(cam_obj)
    cam_pos = Vector((-1.30, -4.35, 1.82))
    cam_target = Vector((0.02, 0.0, 1.05))
    cam_obj.location = cam_pos
    cam_obj.rotation_euler = (cam_target - cam_pos).to_track_quat("-Z", "Y").to_euler()
    scene.camera = cam_obj

    scene.view_settings.view_transform = "AgX"
    try:
        scene.view_settings.look = "AgX - Punchy"
    except Exception:
        try:
            scene.view_settings.look = "AgX - Medium High Contrast"
        except Exception:
            scene.view_settings.look = "None"
    scene.view_settings.exposure = -0.15


def build_full_character():
    clear_scene()
    mats = create_materials()
    col_char = make_collection("Mascot_Character")

    body = build_staircase_body(col_char, mats)
    diamond = build_diamond(col_char, mats)
    build_face_features(col_char, mats)

    # Arm sockets & limbs
    build_socket_ring(col_char, mats, "Socket_Arm_R", (-0.626, 0.0, 0.77), (0.0, math.radians(-90.0), 0.0), radius=0.039)
    build_socket_ring(col_char, mats, "Socket_Arm_L", (0.626, 0.0, 1.06), (0.0, math.radians(90.0), 0.0), radius=0.039)
    build_socket_ring(col_char, mats, "Socket_Leg_R", (-0.17, 0.0, 0.546), (math.radians(180.0), 0.0, 0.0), radius=0.043)
    build_socket_ring(col_char, mats, "Socket_Leg_L", (0.23, 0.0, 0.546), (math.radians(180.0), 0.0, 0.0), radius=0.043)

    arm_r_mesh = build_rubber_limb_mesh("Mascot_Arm_R", (-0.60, 0.0, 0.77), (-1.032, 0.0, 0.77), radius=0.035, segments=22, rings=28, tip_taper=0.72)
    arm_r = bpy.data.objects.new("Mascot_Arm_R", arm_r_mesh)
    col_char.objects.link(arm_r)
    arm_r.data.materials.append(mats["limb"])
    set_smooth_with_subsurf(arm_r, levels=1, render_levels=2)

    arm_l_mesh = build_rubber_limb_mesh("Mascot_Arm_L", (0.60, 0.0, 1.06), (1.032, 0.0, 1.06), radius=0.035, segments=22, rings=28, tip_taper=0.72)
    arm_l = bpy.data.objects.new("Mascot_Arm_L", arm_l_mesh)
    col_char.objects.link(arm_l)
    arm_l.data.materials.append(mats["limb"])
    set_smooth_with_subsurf(arm_l, levels=1, render_levels=2)

    glove_r = build_gloved_hand(col_char, mats, "Mascot_Glove_R", side_sign=-1.0)
    glove_r.location = (-1.02, 0.0, 0.77)

    glove_l = build_gloved_hand(col_char, mats, "Mascot_Glove_L", side_sign=+1.0)
    glove_l.location = (1.02, 0.0, 1.06)

    leg_r_mesh = build_rubber_limb_mesh("Mascot_Leg_R", (-0.17, 0.0, 0.58), (-0.17, 0.0, 0.16), radius=0.041, segments=22, rings=24, tip_taper=0.82)
    leg_r = bpy.data.objects.new("Mascot_Leg_R", leg_r_mesh)
    col_char.objects.link(leg_r)
    leg_r.data.materials.append(mats["limb"])
    set_smooth_with_subsurf(leg_r, levels=1, render_levels=2)

    leg_l_mesh = build_rubber_limb_mesh("Mascot_Leg_L", (0.23, 0.0, 0.58), (0.23, 0.0, 0.16), radius=0.041, segments=22, rings=24, tip_taper=0.82)
    leg_l = bpy.data.objects.new("Mascot_Leg_L", leg_l_mesh)
    col_char.objects.link(leg_l)
    leg_l.data.materials.append(mats["limb"])
    set_smooth_with_subsurf(leg_l, levels=1, render_levels=2)

    shoe_r = build_shoe(col_char, mats, "Mascot_Shoe_R")
    shoe_r.location = (-0.17, -0.025, 0.0)

    shoe_l = build_shoe(col_char, mats, "Mascot_Shoe_L")
    shoe_l.location = (0.23, -0.025, 0.0)

    build_studio_scene(mats)

    bpy.ops.wm.save_as_mainfile(filepath=BLEND_MODEL_PATH)
    print("Saved refined v2 model to:", BLEND_MODEL_PATH)


if __name__ == "__main__":
    build_full_character()
