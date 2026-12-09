"""Build and render the SKR Tek Stage 3 3D portfolio scenes in Blender 5.3+.

Usage (headless):
  blender --background --factory-startup --python ./renders/build_scene.py -- exploded
  blender --background --factory-startup --python ./renders/build_scene.py -- clamped
  blender --background --factory-startup --python ./renders/build_scene.py -- anim

Optional flags after `--`:
  --engine BLENDER_EEVEE|CYCLES   (default: CYCLES)
  --res 1600 1000                 (default: 1600 1000 for stills, 1280 720 for anim)
  --frames 100                    (default: 100 for anim)
  --fps 24                        (default: 24)
  --save-blend                    (save .blend alongside output)

Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path

import bpy
import bmesh
import mathutils


ROOT = Path(__file__).resolve().parent.parent
RENDERS_DIR = ROOT / "renders"
MESHES_DIR = RENDERS_DIR / "scene_meshes"
DUT_MAP_PATH = ROOT / "extracted" / "dut_map.json"

DUT_GLB = RENDERS_DIR / "dut_esp32_poe.glb"
CARRIER_GLB = RENDERS_DIR / "carrier_pcb.glb"
BASE_OBJ = MESHES_DIR / "base_plate.obj"
REG_OBJ = MESHES_DIR / "dut_registration_plate.obj"
PRESS_OBJ = MESHES_DIR / "pressure_plate.obj"

# Carrier PCB KiCad -> CAD XY alignment offset (mm -> m)
CARRIER_OFFSET_MM = (-100.0, 140.0, 0.0)

# Fixture geometry constants (matching mech_fixture/build_fixture.py)
PLATE_CENTER_XY_MM = (14.0, 40.0)
PLATE_W_MM = 100.0
PLATE_H_MM = 120.0
STANDOFF_INSET_MM = 8.0
ACRYLIC_THICKNESS_MM = 3.0

# Z stackup positions (mm)
Z_STACK_EXPLODED_MM = {
    "base": 0.0,
    "carrier": 28.0,
    "reg": 58.0,
    "dut": 86.0,
    "pressure": 122.0,
}

Z_STACK_CLAMPED_MM = {
    "base": 0.0,
    "carrier": 6.0,      # 3 mm spacer above base top (3.0 mm) clears J1 tails (-1.405 mm)
    "reg": 14.5,         # 3 mm plate (14.5..17.5 mm)
    "dut": 17.5,         # DUT bottom at 17.5 mm (9.99 mm pogo span; EXT1/EXT2 clear carrier by 1.37 mm)
    "pressure": 24.3,    # Clears U6 (22.75 mm) by 1.55 mm under solid acrylic
}

# Verified keepout-free bare FR4 pusher-pin XY coordinates (mm) on DUT (>= 4.0 mm from cutout edge)
PUSHER_PIN_COORDS_MM = [
    (2.0, 56.5),
    (26.0, 56.5),
    (2.0, 78.0),
    (26.0, 78.0),
]

PRESSURE_ANIM_START_Z_MM = 48.0  # Well above DUT tallest component (~15 + 16.7 = 31.7 mm)

ATTRIBUTION_TEXT = "Reference DUT: OLIMEX ESP32-POE, Apache-2.0 — SKR Tek"


def mm(val: float) -> float:
    return val * 0.001


def parse_args() -> argparse.Namespace:
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    else:
        argv = ["exploded"]

    parser = argparse.ArgumentParser(description="SKR Tek Stage 3 Blender Renderer")
    parser.add_argument(
        "mode",
        choices=["exploded", "clamped", "anim", "top_check"],
        help="Render mode: exploded still, clamped still, clamping animation, or top orthographic check",
    )
    parser.add_argument(
        "--engine",
        default="CYCLES",
        choices=["BLENDER_EEVEE", "CYCLES"],
        help="Blender render engine",
    )
    parser.add_argument("--res", nargs=2, type=int, default=None, metavar=("W", "H"))
    parser.add_argument("--frames", type=int, default=100, help="Animation frame count")
    parser.add_argument("--fps", type=int, default=24, help="Animation FPS")
    parser.add_argument("--save-blend", action="store_true", help="Save .blend file")
    return parser.parse_args(argv)


def clear_scene() -> None:
    bpy.ops.wm.read_factory_settings(use_empty=True)


def get_or_create_collection(name: str, parent=None):
    if name in bpy.data.collections:
        return bpy.data.collections[name]
    col = bpy.data.collections.new(name)
    if parent is None:
        bpy.context.scene.collection.children.link(col)
    else:
        parent.children.link(col)
    return col


def move_objects_to_collection(objs, col) -> None:
    for ob in objs:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        col.objects.link(ob)


def make_acrylic_material(
    name: str,
    tint=(0.74, 0.82, 0.88, 1.0),
    edge_tint=(0.30, 0.42, 0.52, 1.0),
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["IOR"].default_value = 1.49
    bsdf.inputs["Alpha"].default_value = 1.0

    # Distinguish 3 mm laser-cut side edges (|Normal.Z| < 0.5) from planar top/bottom faces
    geom = nt.nodes.new("ShaderNodeNewGeometry")
    sep_xyz = nt.nodes.new("ShaderNodeSeparateXYZ")
    abs_z = nt.nodes.new("ShaderNodeMath")
    abs_z.operation = "ABSOLUTE"
    is_edge = nt.nodes.new("ShaderNodeMath")
    is_edge.operation = "LESS_THAN"
    is_edge.inputs[1].default_value = 0.5

    mix_color = nt.nodes.new("ShaderNodeMix")
    mix_color.data_type = "RGBA"
    mix_color.inputs["A"].default_value = tint
    mix_color.inputs["B"].default_value = edge_tint

    mix_rough = nt.nodes.new("ShaderNodeMix")
    mix_rough.data_type = "FLOAT"
    mix_rough.inputs["A"].default_value = 0.06
    mix_rough.inputs["B"].default_value = 0.22

    mix_trans = nt.nodes.new("ShaderNodeMix")
    mix_trans.data_type = "FLOAT"
    mix_trans.inputs["A"].default_value = 0.72
    mix_trans.inputs["B"].default_value = 0.42

    nt.links.new(geom.outputs["Normal"], sep_xyz.inputs["Vector"])
    nt.links.new(sep_xyz.outputs["Z"], abs_z.inputs[0])
    nt.links.new(abs_z.outputs["Value"], is_edge.inputs[0])

    nt.links.new(is_edge.outputs["Value"], mix_color.inputs["Factor"])
    nt.links.new(is_edge.outputs["Value"], mix_rough.inputs["Factor"])
    nt.links.new(is_edge.outputs["Value"], mix_trans.inputs["Factor"])

    nt.links.new(mix_color.outputs["Result"], bsdf.inputs["Base Color"])
    nt.links.new(mix_rough.outputs["Result"], bsdf.inputs["Roughness"])
    nt.links.new(mix_trans.outputs["Result"], bsdf.inputs["Transmission Weight"])
    return mat


def make_metal_material(
    name: str,
    color=(0.78, 0.80, 0.82, 1.0),
    roughness: float = 0.24,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = 1.0
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def make_delrin_material(
    name: str = "M_Delrin_White",
    color=(0.92, 0.92, 0.90, 1.0),
    roughness: float = 0.35,
) -> bpy.types.Material:
    mat = bpy.data.materials.new(name=name)
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = color
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = roughness
    return mat


def make_backdrop_material() -> bpy.types.Material:
    mat = bpy.data.materials.new(name="M_StudioBackdrop")
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Base Color"].default_value = (0.015, 0.018, 0.024, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.0
    bsdf.inputs["Roughness"].default_value = 0.78
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.18
    return mat


def import_plate_obj(obj_path: Path, name: str, col, mat: bpy.types.Material) -> bpy.types.Object:
    before = set(bpy.data.objects)
    bpy.ops.wm.obj_import(
        filepath=str(obj_path),
        forward_axis="Y",
        up_axis="Z",
        global_scale=0.001,
    )
    imported = [ob for ob in bpy.data.objects if ob not in before]
    if not imported:
        raise RuntimeError(f"Failed to import {obj_path}")
    ob = imported[0]
    ob.name = name
    move_objects_to_collection([ob], col)
    if ob.type == "MESH":
        ob.data.materials.clear()
        ob.data.materials.append(mat)
        with bpy.context.temp_override(
            object=ob,
            active_object=ob,
            selected_objects=[ob],
            selected_editable_objects=[ob],
        ):
            bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)

        bm = bmesh.new()
        bm.from_mesh(ob.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(ob.data)
        bm.free()
        ob.data.update()

        with bpy.context.temp_override(
            object=ob,
            active_object=ob,
            selected_objects=[ob],
            selected_editable_objects=[ob],
        ):
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(30.0))

        bevel = ob.modifiers.new(name="Bevel", type="BEVEL")
        bevel.width = mm(0.2)
        bevel.segments = 2
        bevel.limit_method = "ANGLE"
        bevel.angle_limit = math.radians(30.0)
        bevel.use_clamp_overlap = True
        bevel.miter_outer = "MITER_ARC"
        bevel.harden_normals = True

        wn = ob.modifiers.new(name="WeightedNormal", type="WEIGHTED_NORMAL")
        wn.mode = "FACE_AREA"
        wn.keep_sharp = True
    return ob


def import_glb_under_empty(
    glb_path: Path,
    empty_name: str,
    col,
    offset_mm=(0.0, 0.0, 0.0),
) -> bpy.types.Object:
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(glb_path))
    imported = [ob for ob in bpy.data.objects if ob not in before]
    move_objects_to_collection(imported, col)

    root_empty = bpy.data.objects.new(empty_name, None)
    root_empty.empty_display_type = "PLAIN_AXES"
    root_empty.empty_display_size = 0.01
    col.objects.link(root_empty)

    ox, oy, oz = (mm(offset_mm[0]), mm(offset_mm[1]), mm(offset_mm[2]))
    for ob in imported:
        if ob.parent is None:
            ob.parent = root_empty
            ob.location = (
                ob.location.x + ox,
                ob.location.y + oy,
                ob.location.z + oz,
            )
    return root_empty


def create_cylinder(
    name: str,
    radius_mm: float,
    z_bottom_mm: float,
    z_top_mm: float,
    x_mm: float,
    y_mm: float,
    col,
    mat: bpy.types.Material,
    vertices: int = 24,
) -> bpy.types.Object:
    height = max(0.1, z_top_mm - z_bottom_mm)
    z_mid = 0.5 * (z_bottom_mm + z_top_mm)
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices,
        radius=mm(radius_mm),
        depth=mm(height),
        location=(mm(x_mm), mm(y_mm), mm(z_mid)),
    )
    ob = bpy.context.active_object
    ob.name = name
    move_objects_to_collection([ob], col)
    ob.data.materials.clear()
    ob.data.materials.append(mat)
    for poly in ob.data.polygons:
        poly.use_smooth = True
    return ob


def add_hardware(
    dut_map: dict,
    z_base_mm: float,
    z_carrier_mm: float,
    z_reg_mm: float,
    z_dut_mm: float,
    z_pressure_mm: float,
    z_top_mm: float,
    col,
    mat_steel: bpy.types.Material,
    mat_brass: bpy.types.Material,
    mat_delrin: bpy.types.Material,
    is_clamped: bool = False,
) -> None:
    cx, cy = PLATE_CENTER_XY_MM
    dx = PLATE_W_MM / 2.0 - STANDOFF_INSET_MM
    dy = PLATE_H_MM / 2.0 - STANDOFF_INSET_MM
    corners = [
        (cx - dx, cy - dy),
        (cx + dx, cy - dy),
        (cx + dx, cy + dy),
        (cx - dx, cy + dy),
    ]

    # 4 corner M4 guide posts / standoffs
    for idx, (px, py) in enumerate(corners, start=1):
        create_cylinder(
            f"Standoff_M4_{idx}",
            radius_mm=2.0,
            z_bottom_mm=z_base_mm,
            z_top_mm=z_top_mm + 4.0,
            x_mm=px,
            y_mm=py,
            col=col,
            mat=mat_steel,
        )
        # Hex/knurled collar at base
        create_cylinder(
            f"Standoff_Collar_{idx}",
            radius_mm=3.2,
            z_bottom_mm=z_base_mm + ACRYLIC_THICKNESS_MM,
            z_top_mm=z_carrier_mm,
            x_mm=px,
            y_mm=py,
            col=col,
            mat=mat_steel,
            vertices=6,
        )
        # Sliding stop collar + return-spring coils around M4 guide post in clamped/top_check modes
        if is_clamped and z_pressure_mm > (z_reg_mm + ACRYLIC_THICKNESS_MM):
            collar_top = z_reg_mm + ACRYLIC_THICKNESS_MM + 2.0
            create_cylinder(
                f"Standoff_StopCollar_{idx}",
                radius_mm=3.2,
                z_bottom_mm=z_reg_mm + ACRYLIC_THICKNESS_MM,
                z_top_mm=collar_top,
                x_mm=px,
                y_mm=py,
                col=col,
                mat=mat_steel,
                vertices=16,
            )
            # Ribbed return-spring zone between stop collar and pressure_plate underside
            spring_span = z_pressure_mm - collar_top
            num_coils = 4
            for c_idx in range(num_coils):
                cz0 = collar_top + (c_idx + 0.2) * (spring_span / num_coils)
                cz1 = cz0 + 0.55
                create_cylinder(
                    f"ReturnSpring_{idx}_{c_idx}",
                    radius_mm=2.7,
                    z_bottom_mm=cz0,
                    z_top_mm=min(cz1, z_pressure_mm),
                    x_mm=px,
                    y_mm=py,
                    col=col,
                    mat=mat_steel,
                    vertices=16,
                )

    # Non-conductive Delrin (POM) pusher pins contacting bare FR4 zones on DUT top copper
    if is_clamped and z_pressure_mm > (z_dut_mm + 1.60):
        for idx, (px, py) in enumerate(PUSHER_PIN_COORDS_MM, start=1):
            create_cylinder(
                f"PusherPin_Delrin_{idx}",
                radius_mm=1.0,
                z_bottom_mm=z_dut_mm + 1.60,
                z_top_mm=z_pressure_mm,
                x_mm=px,
                y_mm=py,
                col=col,
                mat=mat_delrin,
                vertices=16,
            )

    # 3 DUT registration guide pins (2.1 mm diameter = 1.05 mm radius)
    for mh in dut_map.get("mounting_holes", []):
        create_cylinder(
            f"GuidePin_{mh['ref']}",
            radius_mm=1.05,
            z_bottom_mm=z_base_mm,
            z_top_mm=z_dut_mm + 4.5,
            x_mm=mh["x"],
            y_mm=mh["y"],
            col=col,
            mat=mat_brass,
        )

    # Pogo-pin receptacles + spring probes at primary test-net pads
    carrier_top_z = z_carrier_mm + 1.51
    # In exploded mode keep pogo probes at realistic ~10 mm length; in clamped/anim span to DUT bottom
    probe_top_z = carrier_top_z + 10.5 if (z_dut_mm - carrier_top_z) > 20.0 else z_dut_mm
    for net_name, entry in dut_map.get("test_net_pads", {}).items():
        primary = entry.get("primary")
        if not primary:
            continue
        safe_net = "".join(c if c.isalnum() else "_" for c in net_name)
        # R75-3W receptacle barrel
        create_cylinder(
            f"PogoReceptacle_{safe_net}",
            radius_mm=0.65,
            z_bottom_mm=carrier_top_z - 1.5,
            z_top_mm=carrier_top_z + 2.5,
            x_mm=primary["x"],
            y_mm=primary["y"],
            col=col,
            mat=mat_brass,
            vertices=16,
        )
        # P75 spring plunger
        create_cylinder(
            f"PogoProbe_{safe_net}",
            radius_mm=0.38,
            z_bottom_mm=carrier_top_z + 2.5,
            z_top_mm=probe_top_z,
            x_mm=primary["x"],
            y_mm=primary["y"],
            col=col,
            mat=mat_brass,
            vertices=14,
        )


def setup_studio_environment(
    target_center_mm: tuple[float, float, float],
    stack_height_mm: float,
    mode: str,
    col,
) -> bpy.types.Object:
    tx, ty, tz = (mm(v) for v in target_center_mm)

    # World ambient
    world = bpy.data.worlds.new("StudioWorld")
    bpy.context.scene.world = world
    nt = world.node_tree
    bg = next(n for n in nt.nodes if n.type == "BACKGROUND")
    bg.inputs["Color"].default_value = (0.025, 0.030, 0.038, 1.0)
    bg.inputs["Strength"].default_value = 0.35

    # Ground plane
    bpy.ops.mesh.primitive_plane_add(size=2.0, location=(tx, ty, -0.002))
    ground = bpy.context.active_object
    ground.name = "Studio_Floor"
    move_objects_to_collection([ground], col)
    ground.data.materials.clear()
    ground.data.materials.append(make_backdrop_material())

    # Aim target empty
    target = bpy.data.objects.new("Camera_Target", None)
    target.location = (tx, ty, tz)
    col.objects.link(target)

    # 3-point area lighting (physically balanced for 100x120 mm subject)
    def add_area_light(name, loc_mm, energy, size_mm, color=(1.0, 1.0, 1.0)):
        ldata = bpy.data.lights.new(name=name, type="AREA")
        ldata.energy = energy
        ldata.size = mm(size_mm)
        ldata.color = color
        lob = bpy.data.objects.new(name, ldata)
        lob.location = (mm(loc_mm[0]), mm(loc_mm[1]), mm(loc_mm[2]))
        direction = target.location - lob.location
        lob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
        col.objects.link(lob)
        return lob

    add_area_light("Light_Key", (240.0, -180.0, 270.0), energy=3.2, size_mm=260.0, color=(1.0, 0.98, 0.95))
    add_area_light("Light_Fill", (-220.0, -150.0, 170.0), energy=1.4, size_mm=320.0, color=(0.82, 0.90, 1.0))
    add_area_light("Light_Rim", (-110.0, 270.0, 230.0), energy=2.4, size_mm=240.0, color=(0.90, 0.96, 1.0))

    # Camera: 3/4 product view framed with margin, or straight top-down orthographic for alignment check
    cam_data = bpy.data.cameras.new("Main_Camera")
    cam_data.clip_start = 0.01
    cam_data.clip_end = 5.0
    cam_ob = bpy.data.objects.new("Main_Camera", cam_data)
    col.objects.link(cam_ob)

    if mode == "top_check":
        cam_data.type = "ORTHO"
        cam_data.ortho_scale = 0.145
        cam_ob.location = (tx, ty, mm(250.0))
        cam_ob.rotation_euler = (0.0, 0.0, 0.0)
    else:
        cam_data.lens = 68.0
        if mode == "exploded":
            cam_loc_mm = (360.0, -330.0, 290.0)
        else:
            cam_loc_mm = (315.0, -285.0, 235.0)
        cam_ob.location = (mm(cam_loc_mm[0]), mm(cam_loc_mm[1]), mm(cam_loc_mm[2]))
        direction = target.location - cam_ob.location
        cam_ob.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.camera = cam_ob
    return cam_ob


def configure_render(args: argparse.Namespace, output_path: Path) -> None:
    scene = bpy.context.scene
    try:
        scene.render.engine = args.engine
    except TypeError:
        scene.render.engine = "CYCLES"

    if scene.render.engine == "BLENDER_EEVEE":
        if hasattr(scene.eevee, "use_raytracing"):
            scene.eevee.use_raytracing = True
        scene.eevee.taa_render_samples = 64 if args.mode != "anim" else 32
    else:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        oneapi_found = False
        try:
            prefs.compute_device_type = "ONEAPI"
            prefs.refresh_devices()
            for dev in prefs.devices:
                if dev.type == "ONEAPI":
                    dev.use = True
                    oneapi_found = True
        except Exception:
            oneapi_found = False
        scene.cycles.device = "GPU" if oneapi_found else "CPU"
        scene.cycles.samples = 64 if args.mode != "anim" else 40
        scene.cycles.use_adaptive_sampling = True
        scene.cycles.adaptive_threshold = 0.02
        scene.cycles.use_denoising = True
        try:
            scene.cycles.denoiser = "OPENIMAGEDENOISE"
        except TypeError:
            pass
        scene.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
        scene.cycles.max_bounces = 12
        scene.cycles.transmission_bounces = 8
        scene.cycles.transparent_max_bounces = 8
        scene.cycles.glossy_bounces = 6
        scene.render.use_persistent_data = args.mode == "anim"

    if args.res:
        res_x, res_y = args.res
    elif args.mode == "anim":
        res_x, res_y = 1280, 720
    else:
        res_x, res_y = 1600, 1000

    scene.render.resolution_x = res_x
    scene.render.resolution_y = res_y
    scene.render.resolution_percentage = 100

    # Color management
    try:
        scene.view_settings.view_transform = "AgX"
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        scene.view_settings.view_transform = "Standard"
    scene.view_settings.exposure = -0.35

    # Metadata stamp for attribution
    scene.render.use_stamp = True
    scene.render.use_stamp_date = False
    scene.render.use_stamp_time = False
    scene.render.use_stamp_render_time = False
    scene.render.use_stamp_frame = args.mode == "anim"
    scene.render.use_stamp_frame_range = False
    scene.render.use_stamp_memory = False
    scene.render.use_stamp_hostname = False
    scene.render.use_stamp_camera = False
    scene.render.use_stamp_lens = False
    scene.render.use_stamp_scene = False
    scene.render.use_stamp_marker = False
    scene.render.use_stamp_filename = False
    scene.render.use_stamp_note = True
    scene.render.stamp_note_text = ATTRIBUTION_TEXT
    scene.render.stamp_font_size = 16

    scene.render.filepath = str(output_path)


def animate_pressure_plate(plate_ob: bpy.types.Object, frames: int, fps: int) -> None:
    scene = bpy.context.scene
    scene.frame_start = 1
    scene.frame_end = frames
    scene.render.fps = fps

    start_z = mm(PRESSURE_ANIM_START_Z_MM)
    end_z = mm(Z_STACK_CLAMPED_MM["pressure"])
    land_frame = int(round(frames * 0.72))

    plate_ob.location.z = start_z
    plate_ob.keyframe_insert(data_path="location", index=2, frame=1)

    plate_ob.location.z = end_z
    plate_ob.keyframe_insert(data_path="location", index=2, frame=land_frame)
    plate_ob.keyframe_insert(data_path="location", index=2, frame=frames)

    # Smooth bezier easing
    if plate_ob.animation_data and plate_ob.animation_data.action:
        action = plate_ob.animation_data.action
        for fc in getattr(action, "fcurves", []):
            for kp in fc.keyframe_points:
                kp.interpolation = "BEZIER"
                kp.handle_left_type = "AUTO_CLAMPED"
                kp.handle_right_type = "AUTO_CLAMPED"


def main() -> None:
    args = parse_args()
    clear_scene()

    dut_map = json.loads(DUT_MAP_PATH.read_text(encoding="utf-8"))

    col_plates = get_or_create_collection("Fixture_Plates")
    col_pcbs = get_or_create_collection("PCBs_and_DUT")
    col_hw = get_or_create_collection("Hardware_and_Pogos")
    col_studio = get_or_create_collection("Studio_Rig")

    mat_acrylic_base = make_acrylic_material(
        "M_Acrylic_Base",
        tint=(0.72, 0.80, 0.87, 1.0),
        edge_tint=(0.28, 0.39, 0.49, 1.0),
    )
    mat_acrylic_reg = make_acrylic_material(
        "M_Acrylic_Reg",
        tint=(0.74, 0.83, 0.88, 1.0),
        edge_tint=(0.30, 0.42, 0.51, 1.0),
    )
    mat_acrylic_press = make_acrylic_material(
        "M_Acrylic_Press",
        tint=(0.76, 0.85, 0.91, 1.0),
        edge_tint=(0.32, 0.44, 0.54, 1.0),
    )
    mat_steel = make_metal_material("M_StainlessSteel", (0.76, 0.78, 0.80, 1.0), 0.25)
    mat_brass = make_metal_material("M_GoldBrass", (0.90, 0.70, 0.24, 1.0), 0.20)
    mat_delrin = make_delrin_material("M_Delrin_White")

    z_cfg = Z_STACK_EXPLODED_MM if args.mode == "exploded" else Z_STACK_CLAMPED_MM

    base_ob = import_plate_obj(BASE_OBJ, "Plate_Base", col_plates, mat_acrylic_base)
    base_ob.location.z = mm(z_cfg["base"])

    reg_ob = import_plate_obj(REG_OBJ, "Plate_Registration", col_plates, mat_acrylic_reg)
    reg_ob.location.z = mm(z_cfg["reg"])

    press_ob = import_plate_obj(PRESS_OBJ, "Plate_Pressure", col_plates, mat_acrylic_press)
    press_ob.location.z = mm(z_cfg["pressure"])

    carrier_root = import_glb_under_empty(
        CARRIER_GLB,
        "Carrier_PCB_Root",
        col_pcbs,
        offset_mm=CARRIER_OFFSET_MM,
    )
    carrier_root.location.z = mm(z_cfg["carrier"])

    dut_root = import_glb_under_empty(
        DUT_GLB,
        "DUT_ESP32_POE_Root",
        col_pcbs,
        offset_mm=(0.0, 0.0, 0.0),
    )
    dut_root.location.z = mm(z_cfg["dut"])

    top_hw_z = z_cfg["pressure"] + 6.0 if args.mode == "exploded" else PRESSURE_ANIM_START_Z_MM + 4.0
    if args.mode in ("clamped", "top_check"):
        top_hw_z = z_cfg["pressure"] + 6.0

    add_hardware(
        dut_map=dut_map,
        z_base_mm=z_cfg["base"],
        z_carrier_mm=z_cfg["carrier"],
        z_reg_mm=z_cfg["reg"],
        z_dut_mm=z_cfg["dut"],
        z_pressure_mm=z_cfg["pressure"],
        z_top_mm=top_hw_z,
        col=col_hw,
        mat_steel=mat_steel,
        mat_brass=mat_brass,
        mat_delrin=mat_delrin,
        is_clamped=args.mode in ("clamped", "top_check"),
    )

    if args.mode == "exploded":
        target_z = 58.0
        stack_h = 130.0
    elif args.mode in ("clamped", "top_check"):
        target_z = 16.0
        stack_h = 38.0
    else:
        target_z = 22.0
        stack_h = 55.0

    setup_studio_environment(
        target_center_mm=(PLATE_CENTER_XY_MM[0], PLATE_CENTER_XY_MM[1], target_z),
        stack_height_mm=stack_h,
        mode=args.mode,
        col=col_studio,
    )

    if args.mode in ("exploded", "clamped", "top_check"):
        if args.mode == "top_check":
            out_file = RENDERS_DIR / "top_alignment_check.png"
        elif args.mode == "clamped":
            out_file = RENDERS_DIR / "clamped.png"
        else:
            out_file = RENDERS_DIR / "exploded.png"
        configure_render(args, out_file)
        bpy.context.scene.render.image_settings.file_format = "PNG"
        if args.save_blend:
            bpy.ops.wm.save_as_mainfile(filepath=str(RENDERS_DIR / f"jig_{args.mode}.blend"))
        bpy.ops.render.render(write_still=True)
        print(f"RENDERED_STILL: {out_file}")
    else:
        animate_pressure_plate(press_ob, frames=args.frames, fps=args.fps)
        out_mp4 = RENDERS_DIR / "jig_clamping.mp4"
        configure_render(args, out_mp4)
        scene = bpy.context.scene
        try:
            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = "VIDEO"
            scene.render.image_settings.file_format = "FFMPEG"
            scene.render.ffmpeg.format = "MPEG4"
            scene.render.ffmpeg.codec = "H264"
            scene.render.ffmpeg.constant_rate_factor = "MEDIUM"
            if args.save_blend:
                bpy.ops.wm.save_as_mainfile(filepath=str(RENDERS_DIR / "jig_anim.blend"))
            bpy.ops.render.render(animation=True)
            print(f"RENDERED_ANIM: {out_mp4}")
        except Exception as exc:
            print(f"FFMPEG_FALLBACK ({exc}): rendering PNG sequence")
            frames_dir = RENDERS_DIR / "anim_frames"
            frames_dir.mkdir(parents=True, exist_ok=True)
            if hasattr(scene.render.image_settings, "media_type"):
                scene.render.image_settings.media_type = "IMAGE"
            scene.render.image_settings.file_format = "PNG"
            scene.render.filepath = str(frames_dir / "frame_")
            bpy.ops.render.render(animation=True)
            print(f"RENDERED_FRAMES: {frames_dir}")


if __name__ == "__main__":
    main()
