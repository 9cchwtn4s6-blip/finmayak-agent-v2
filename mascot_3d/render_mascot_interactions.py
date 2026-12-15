"""Render the idle, glass tap and tablet clips from the original mascot rig."""

import math
import random
import sys
import wave
from array import array
from pathlib import Path

import bpy
from mathutils import Euler, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from build_idle_animation import new_action, setup_render
from rig_utils import keyframe_all, reset_pose, set_body_squash, set_face, set_finger_curl, set_hand_pose, set_world_loc, set_world_rot

FPS = 60
TAP_CONTACTS = (49, 73)
TAP_END = 137
TABLET_START = 69
TABLET_END = 253


def pose(rig, frame, *, l=None, r=None, lean=0, sway=0, lift=0, blink=0, glance=0,
         look_x=0, smile=.62, tilt=0, contact=None):
    reset_pose(rig)
    set_world_loc(rig, "CTRL_COG", (sway, 0, -.024 + lift))
    set_world_rot(rig, "DEF_Body_Mid", lean, sway * -55, 0)
    set_world_rot(rig, "DEF_Body_Top", lean * .35, 0, 0)
    set_world_loc(rig, "CTRL_Diamond", (0, 0, .012 + lift * .3))
    set_world_rot(rig, "CTRL_Diamond", 0, sway * 70 + tilt, 0)
    set_body_squash(rig, .976 + lift * .65)
    set_world_loc(rig, "IK_Foot_R", (-.05, 0, 0))
    set_world_loc(rig, "IK_Foot_L", (.03, .01, 0))
    set_world_rot(rig, "IK_Foot_R", 0, 0, 14)
    set_world_rot(rig, "IK_Foot_L", 0, 0, -20)
    for side, (loc, rotation, hand), pole in (
        ("L", l or ((-.10, -.12, .08), (-38, -24, -14), "present"), (.02, .18, -.48)),
        ("R", r or ((.12, -.14, -.04), (18, -10, 14), "present"), (0, .20, -.45)),
    ):
        set_world_loc(rig, f"IK_Hand_{side}", loc)
        set_world_rot(rig, f"IK_Hand_{side}", *rotation)
        set_hand_pose(rig, side, hand)
        if hand == "point":
            set_finger_curl(rig, side, "Thumb", (47, 42))
        set_world_loc(rig, f"Pole_Elbow_{side}", pole)
    set_face(rig, blink_L=blink, blink_R=blink, mouth_smile_wide=smile,
             brow_raise_L=.40, brow_raise_R=.40, eye_look_y=glance, eye_look_x=look_x)
    if contact:
        side, wrist, target = contact
        aim_finger(rig, side, Vector(wrist), Vector(target))
    keyframe_all(rig, frame)


def aim_finger(rig, side, wrist, target):
    """Solve the IK wrist position against the evaluated fingertip bone."""
    for _ in range(8):
        bpy.context.view_layer.update()
        tip = rig.matrix_world @ rig.pose.bones[f"DEF_Index_{side}_3"].tail
        delta = target - tip
        if delta.length < .002:
            break
        wrist += rig.matrix_world.inverted().to_3x3() @ delta * .67
        if wrist.length > 1:
            break
        set_world_loc(rig, f"IK_Hand_{side}", wrist)


def degrees(x, y, z):
    return Euler(tuple(map(math.radians, (x, y, z))), "XYZ")


def smooth(action):
    if not action:
        return
    for curve in action.fcurves:
        for key in curve.keyframe_points:
            key.interpolation = "BEZIER"
            key.handle_left_type = key.handle_right_type = "AUTO_CLAMPED"


def slate_material(name, color, glow=0, *, metal=0, roughness=.43):
    material = bpy.data.materials.new(name)
    material.diffuse_color = (*color, 1)
    material.use_nodes = True
    shader = material.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*color, 1)
    shader.inputs["Roughness"].default_value = roughness
    shader.inputs["Metallic"].default_value = metal
    shader.inputs["Emission Color"].default_value = (*color, 1)
    shader.inputs["Emission Strength"].default_value = glow
    return material


def build_tablet():
    slate = bpy.data.objects.new("Dock tablet", None)
    bpy.context.collection.objects.link(slate)
    edge = slate_material("Tablet | satin aluminum", (.15, .16, .18), metal=.47, roughness=.29)
    dark = slate_material("Tablet | graphite", (.032, .034, .039), roughness=.32)
    glass = slate_material("Tablet | paper display", (.49, .52, .55), .32, roughness=.27)
    ink = slate_material("Tablet | ink", (.078, .12, .17), .12)
    muted = slate_material("Tablet | separators", (.26, .31, .37), .12)
    selected = slate_material("Tablet | active control", (.70, .092, .062), .65)
    selected_light = slate_material("Tablet | control center", (.92, .48, .42), .45)

    def rectangle(name, size, offset, material, radius):
        bpy.ops.mesh.primitive_cube_add(size=1)
        item = bpy.context.object
        item.name = name
        item.dimensions = size
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        item.parent = slate
        item.location = offset
        item.data.materials.append(material)
        bezel = item.modifiers.new("Rounded corners", "BEVEL")
        bezel.width = radius
        bezel.segments = 4
        item.modifiers.new("Soft normals", "WEIGHTED_NORMAL")

        return item

    rectangle("Tablet body", (.72, .042, .45), (0, 0, 0), edge, .019)
    rectangle("Tablet glass bezel", (.704, .014, .433), (0, -.02, 0), dark, .012)
    rectangle("Tablet display", (.638, .006, .369), (0, -.028, 0), glass, .005)
    rectangle("Tablet camera", (.012, .002, .012), (0, -.028, .199), muted, .001)
    rectangle("Tablet heading", (.192, .003, .021), (-.184, -.032, .124), ink, .001)
    rectangle("Progress track", (.171, .003, .010), (.173, -.032, .122), muted, .001)
    rectangle("Progress fill", (.097, .004, .011), (.136, -.034, .122), selected, .001)
    rows = []
    for i, length in enumerate((.26, .197, .226)):
        height = .047 - .088 * i
        rectangle("Row label", (length, .003, .017), (-.205 + length / 2, -.033, height), ink, .001)
        rectangle("Row divider", (.552, .002, .004), (0, -.033, height - .042), muted, .001)
        control = rectangle("Checkbox", (.044, .003, .038), (-.264, -.033, height), muted, .001)
        light = rectangle("Checkbox active", (.039, .002, .034), (-.264, -.036, height), selected, .001)
        rectangle("Checkbox inset", (.019, .002, .018), (0, -.002, 0), selected_light, .001).parent = light
        rows.append((control.location.copy(), light))
    return slate, rows


def ripple(scene, position, frame):
    material = bpy.data.materials.new(f"Glass echo {frame}")
    material.use_nodes = True
    material.surface_render_method = "DITHERED"
    nodes = material.node_tree.nodes
    nodes.clear()
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    emission = nodes.new("ShaderNodeEmission")
    emission.inputs[0].default_value = (.78, .29, .20, 1)
    mix = nodes.new("ShaderNodeMixShader")
    output = nodes.new("ShaderNodeOutputMaterial")
    for source, target in ((transparent.outputs[0], mix.inputs[1]),
                           (emission.outputs[0], mix.inputs[2]), (mix.outputs[0], output.inputs[0])):
        material.node_tree.links.new(source, target)
    shape = bpy.data.curves.new(f"Glass ring {frame}", "CURVE")
    shape.dimensions = "3D"
    shape.resolution_u = 1
    shape.bevel_depth = .005
    shape.bevel_resolution = 2
    ring = shape.splines.new("POLY")
    ring.points.add(63)
    for i, point in enumerate(ring.points):
        theta = math.tau * i / 64
        point.co = (.10 * math.cos(theta), .10 * math.sin(theta), 0, 1)
    ring.use_cyclic_u = True
    obj = bpy.data.objects.new(shape.name, shape)
    scene.collection.objects.link(obj)
    obj.rotation_euler = scene.camera.rotation_euler
    toward_camera = (scene.camera.matrix_world.translation - position).normalized()
    obj.location = position + toward_camera * .055
    shape.materials.append(material)
    for key, size, alpha in ((frame - 2, .14, 0), (frame, .24, .78), (frame + 5, .61, .43),
                             (frame + 13, 1.18, .16), (frame + 21, 1.53, 0)):
        obj.scale = (size,) * 3
        obj.keyframe_insert(data_path="scale", frame=key)
        mix.inputs[0].default_value = alpha
        mix.inputs[0].keyframe_insert(data_path="default_value", frame=key)
    smooth(obj.animation_data.action)
    smooth(material.node_tree.animation_data.action)
    return obj


def write_glass_taps(path):
    """Two short dry pencil clicks, timed to the contact frames."""
    rate = 48000
    audio = array("h", [0]) * round(rate * (TAP_END - 1) / FPS)
    rng = random.Random(4631)
    for frame, weight, tint in zip(TAP_CONTACTS, (1.0, .74), (1.0, 1.045), strict=True):
        offset = round(rate * (frame - 1) / FPS)
        for index in range(round(rate * .17)):
            t = index / rate
            knock = .66 * math.sin(math.tau * 1030 * tint * t) * math.exp(-t * 188)
            glass = (.36 * math.sin(math.tau * 2920 * tint * t) + .14 * math.sin(math.tau * 4160 * t)) * math.exp(-t * 77)
            edge = .44 * rng.uniform(-1, 1) * math.exp(-t * 770)
            audio[offset + index] = round(6100 * weight * (knock + glass + edge) * min(1, t * 9200))
    with wave.open(str(path), "wb") as stream:
        stream.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        stream.writeframes(audio.tobytes())


def render(scene, frames, destination):
    destination.mkdir(parents=True, exist_ok=True)
    for i, frame in enumerate(frames):
        scene.frame_set(frame)
        scene.render.filepath = str(destination / f"frame_{i:03d}.png")
        bpy.ops.render.render(write_still=True)


def build_tap(scene, rig):
    action = new_action(rig, "07_Glass_Tap")
    presses = (
        (1, None, None, 0, 0, 0, .62),
        (12, None, None, 0, .08, .18, .62),
        (26, (-.17, -.16, .15), (-19, -20, -35), 1.8, .45, .22, .58),
        (39, (-.23, -.235, .25), (-12, -16, -71), 2.8, .55, .28, .54),
        (45, (-.235, -.23, .257), (-10, -13, -72), 3.0, .55, .28, .55),
        (49, (-.231, -.26, .253), (-12, -16, -86), 4.0, .52, .28, .59),
        (51, (-.231, -.26, .253), (-12, -16, -86), 4.0, .52, .28, .59),
        (57, (-.215, -.213, .278), (-12, -21, -67), 2.8, .52, .30, .58),
        (65, (-.245, -.215, .265), (-13, -15, -73), 3.0, .52, .30, .62),
        (73, (-.235, -.26, .263), (-12, -18, -87), 4.3, .46, .22, .66),
        (75, (-.235, -.26, .263), (-12, -18, -87), 4.3, .45, .22, .67),
        (82, (-.24, -.195, .23), (-19, -23, -61), 2.8, .30, .16, .66),
        (99, (-.16, -.127, .133), (-35, -24, -25), .9, .06, 0, .70),
        (105, None, None, .2, 0, 0, .67),
        (109, None, None, .1, 0, 0, .67),
        (114, None, None, .1, 0, 0, .66),
        (119, None, None, 0, 0, 0, .64),
        (137, None, None, 0, 0, 0, .62),
    )
    targets = {49: (.814, -.427, 1.393), 51: (.814, -.427, 1.393),
               73: (.812, -.427, 1.400), 75: (.812, -.427, 1.400)}
    for frame, wrist, rotation, lean, eye, glance, smile in presses:
        hand = (wrist, rotation, "point" if 39 <= frame <= 82 else "present") if wrist else None
        target = ("L", wrist, targets[frame]) if frame in targets else None
        pose(rig, frame, l=hand, lean=lean, look_x=eye, glance=glance, smile=smile,
             tilt=lean * -.65, sway=lean * .0035, lift=lean * .001,
             blink=.82 if frame == 109 else 0, contact=target)
    smooth(action)
    effects = []
    for frame in TAP_CONTACTS:
        scene.frame_set(frame)
        p = rig.matrix_world @ rig.pose.bones["DEF_Index_L_3"].tail
        effects.append(ripple(scene, p, frame))
        print(f"GLASS_CONTACT frame={frame} error={(p - Vector(targets[frame])).length:.4f}")
    return effects


def build_tablet_action(scene, rig):
    action = new_action(rig, "08_Tablet_Review")
    slate, rows = build_tablet()
    # Introduce the tablet from behind the body at full size, led by the supporting hand.
    # The seated pose is identical on the two sides of the loop seam.
    ready = ((-.015, -.325, .845), (-54, -5, 6), (-.504, -.239, .979), .72, 0, 0)
    reading = (
        (1, ((.35, .29, .72), (-78, -83, -8), None, 0, 0, 0)),
        (13, ((.35, .29, .72), (-78, -83, -8), None, .09, 0, 0)),
        (24, ((.68, .10, .677), (-74, -83, -9), None, .22, 0, .8)),
        (35, ((.765, -.141, .669), (-68, -79, -8), None, .44, 0, 0)),
        (43, ((.601, -.324, .708), (-64, -61, -3), (-.705, -.177, .857), .52, 0, 0)),
        (53, ((.284, -.378, .812), (-59, -35, 3), (-.607, -.216, .926), .66, 0, 0)),
        (69, ready),
        (82, ((-.019, -.331, .844), (-53, -7, 7), (-.465, -.243, .976), .87, 0, 0)),
        (97, ((-.02, -.334, .839), (-53, -7, 7), (-.435, -.25, .923), .93, 1, 0)),
        (100, ((-.02, -.334, .839), (-53, -7, 7), (-.435, -.25, .923), .93, 1, 0)),
        (111, ((-.017, -.322, .848), (-54, -5, 6), (-.491, -.221, .988), .78, 0, 0)),
        (132, ((-.011, -.321, .849), (-53, -4, 5), (-.479, -.242, .948), .85, 0, 0)),
        (147, ((-.018, -.333, .840), (-55, -7, 7), (-.438, -.270, .895), .93, 2, 0)),
        (151, ((-.018, -.333, .840), (-55, -7, 7), (-.438, -.270, .895), .93, 2, 0)),
        (165, ((-.013, -.323, .850), (-54, -5, 6), (-.492, -.232, .966), .72, 0, 0)),
        (184, ((-.010, -.319, .846), (-53, -4, 5), (-.526, -.234, .967), .22, 0, 0)),
        (197, ((-.009, -.317, .847), (-53, -4, 4), (-.543, -.231, .947), .03, 0, .93)),
        (205, ((-.011, -.320, .845), (-54, -4, 5), (-.535, -.233, .946), .24, 0, 0)),
        (230, ((-.014, -.324, .844), (-54, -5, 6), (-.514, -.236, .976), .58, 0, 0)),
        (253, ready),
    )
    contacts = {}
    for frame, (xyz, angles, cursor, attention, click, blink) in reading:
        origin, orientation = Vector(xyz), degrees(*angles)
        slate.location = origin
        slate.rotation_euler = orientation
        slate.keyframe_insert(data_path="location", frame=frame)
        slate.keyframe_insert(data_path="rotation_euler", frame=frame)
        holding = None
        if frame >= 24:
            grip = origin + orientation.to_matrix() @ Vector((.451, -.006, .039))
            rotation = (-20, 25, 156) if frame >= 53 else (20, 18, 145)
            holding = (grip - Vector((1.03, 0, 1.06)), rotation, "relaxed")
        tap_hand = None
        target = None
        if cursor:
            wrist = Vector(cursor) - Vector((-1.03, 0, .77))
            tap_hand = (wrist, (4, 13, 156), "point" if frame >= TABLET_START else "relaxed")
            if click:
                center = rows[click - 1][0].copy()
                center.y -= .027
                target = ("R", wrist, origin + orientation.to_matrix() @ center)
                contacts[frame] = target[2]
        pose(rig, frame, l=holding, r=tap_hand, lean=2.8 * attention, glance=-attention,
             look_x=-attention * .24, smile=.55 + (1 - attention) * .1,
             sway=-.018 * attention, tilt=attention * -2.0, blink=blink, contact=target)
    for row, hit in ((rows[0][1], 97), (rows[1][1], 147)):
        for frame, size in ((1, .001), (hit - 3, .001), (hit + 1, 1.12),
                            (hit + 7, 1), (hit + 29, 1), (hit + 44, .001), (253, .001)):
            row.scale = (size,) * 3
            row.keyframe_insert(data_path="scale", frame=frame)
        smooth(row.animation_data.action)
    smooth(action)
    smooth(slate.animation_data.action)
    for frame, target in contacts.items():
        scene.frame_set(frame)
        tip = rig.matrix_world @ rig.pose.bones["DEF_Index_R_3"].tail
        print(f"TABLET_CONTACT frame={frame} error={(tip - target).length:.4f}")
    return slate, rows


def main(output, *, preview=False, tablet_only=False):
    scene = bpy.context.scene
    rig = bpy.data.objects["Mascot_Rig"]
    setup_render(scene)
    scene.eevee.taa_render_samples = 12 if preview else 22
    size = 380 if preview else 560
    scene.render.resolution_x = scene.render.resolution_y = size

    idle = new_action(rig, "06_Calm_Idle")
    for frame, sway, lift, blink in (
        (1, 0, 0, 0), (43, .021, .016, 0), (73, .013, .008, 0),
        (79, .011, .005, 1), (85, .006, .004, 0), (130, -.018, .013, 0), (193, 0, 0, 0),
    ):
        pose(rig, frame, sway=sway, lift=lift, blink=blink)
    smooth(idle)
    if not tablet_only:
        effects = build_tap(scene, rig)
        tap_frames = (1, 26, 39, 49, 55, 61, 73, 79, 99) if preview else range(1, TAP_END, 2)
        render(scene, tap_frames, output / "tap")
        write_glass_taps(output / "glass.wav")
        for effect in effects:
            effect.hide_render = True
    build_tablet_action(scene, rig)
    intro = (1, 22, 29, 35, 43, 53, 67) if preview else range(1, TABLET_START, 2)
    review = (69, 92, 97, 104, 132, 147, 156, 196, 252) if preview else range(TABLET_START, TABLET_END, 2)
    render(scene, intro, output / "tablet-in")
    render(scene, review, output / "tablet")
    if not preview and not tablet_only:
        for obj in [bpy.data.objects["Dock tablet"], *bpy.data.objects["Dock tablet"].children_recursive]:
            obj.hide_render = True
        rig.animation_data.action = idle
        render(scene, range(1, 193, 2), output / "idle")


if __name__ == "__main__":
    directory, *options = sys.argv[sys.argv.index("--") + 1:]
    main(Path(directory).resolve(), preview="preview" in options, tablet_only="tablet" in options)
