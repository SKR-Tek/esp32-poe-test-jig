"""Convert STEP fixture plates to high-resolution OBJ meshes for Blender.

Uses CadQuery / OCP from the project .venv so stock Blender does not need
third-party STEP importer add-ons. Preserves millimeter coordinates.

Reference DUT: OLIMEX ESP32-POE, Apache-2.0
"""

from __future__ import annotations

from pathlib import Path

import cadquery as cq


ROOT = Path(__file__).resolve().parent.parent
MECH_OUT = ROOT / "mech_fixture" / "out"
MESH_OUT = Path(__file__).resolve().parent / "scene_meshes"

PLATES = [
    "base_plate",
    "dut_registration_plate",
    "pressure_plate",
]


def step_to_obj(
    step_path: Path,
    obj_path: Path,
    tolerance: float = 0.05,
    angular_tolerance: float = 0.1,
) -> dict:
    """Tessellate a STEP file into a Wavefront OBJ in millimeter units."""
    shape = cq.importers.importStep(str(step_path))
    solids = shape.solids().vals()
    if not solids:
        raise RuntimeError(f"No solids found in {step_path}")

    all_verts: list[tuple[float, float, float]] = []
    all_faces: list[tuple[int, int, int]] = []
    vert_offset = 1  # OBJ indices are 1-based

    for solid in solids:
        verts, tris = solid.tessellate(tolerance, angular_tolerance)
        for v in verts:
            all_verts.append((v.x, v.y, v.z))
        for a, b, c in tris:
            all_faces.append((a + vert_offset, b + vert_offset, c + vert_offset))
        vert_offset += len(verts)

    xs = [v[0] for v in all_verts]
    ys = [v[1] for v in all_verts]
    zs = [v[2] for v in all_verts]

    lines = [
        f"# Tessellated from {step_path.name} (units: mm)",
        f"o {step_path.stem}",
    ]
    for x, y, z in all_verts:
        lines.append(f"v {x:.6f} {y:.6f} {z:.6f}")
    for i, j, k in all_faces:
        lines.append(f"f {i} {j} {k}")

    obj_path.parent.mkdir(parents=True, exist_ok=True)
    obj_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    return {
        "name": step_path.stem,
        "vertices": len(all_verts),
        "triangles": len(all_faces),
        "bbox_mm": {
            "x": (round(min(xs), 3), round(max(xs), 3)),
            "y": (round(min(ys), 3), round(max(ys), 3)),
            "z": (round(min(zs), 3), round(max(zs), 3)),
        },
        "size_bytes": obj_path.stat().st_size,
    }


def main() -> None:
    MESH_OUT.mkdir(parents=True, exist_ok=True)
    for name in PLATES:
        step_path = MECH_OUT / f"{name}.step"
        obj_path = MESH_OUT / f"{name}.obj"
        if not step_path.exists():
            raise FileNotFoundError(f"Missing STEP file: {step_path}")
        info = step_to_obj(step_path, obj_path)
        print(
            f"{info['name']}: {info['vertices']} verts, {info['triangles']} tris, "
            f"bbox={info['bbox_mm']}, {info['size_bytes']} bytes"
        )


if __name__ == "__main__":
    main()
