import os
import sys
import tempfile

import bmesh
import bpy
from mathutils import Matrix

ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import crowd_gpu_addon as addon

addon.register()
scene = bpy.context.scene
settings = scene.gpu_crowd
source = bpy.data.collections.new("Rigid Crowd Source")
scene.collection.children.link(source)
mesh = bpy.data.meshes.new("Rigid Unit")
bm = bmesh.new()
bmesh.ops.create_cube(bm, size=1)
bm.to_mesh(mesh)
bm.free()
unit = bpy.data.objects.new("Rigid Unit", mesh)
source.objects.link(unit)
unit.location.z = 0.5
original = [tuple(v.co) for v in mesh.vertices]
proxy_mesh = mesh.copy()
proxy_obj = bpy.data.objects.new("Rigid Shear Test", proxy_mesh)
scene.collection.objects.link(proxy_obj)
matrix = Matrix(((2, 0.3, 0, 3), (0, 0.5, 0.2, -1), (0, 0, 1.4, 4), (0, 0, 0, 1)))
expected = [matrix @ vertex.co for vertex in mesh.vertices]
spec = addon.rigid.prepare_piece(proxy_obj, matrix, (1, 2, 3), (0, 1, 0), 2, 20, 1)
actual = addon.rigid._matrix(spec["position"] + spec["rotation"] + [0] * 6)
assert all((actual @ vertex.co - point).length < 1e-5 for vertex, point in zip(proxy_mesh.vertices, expected))
assert all(abs(vertex.co[axis]) <= spec["half_extents"][axis] + 1e-5
           for vertex in proxy_mesh.vertices for axis in range(3))
bpy.data.objects.remove(proxy_obj, do_unlink=True)
bpy.data.meshes.remove(proxy_mesh)
curve = bpy.data.curves.new("Rigid Path", "CURVE")
curve.dimensions = "3D"
spline = curve.splines.new("POLY")
spline.points.add(1)
spline.points[0].co = (0, 0, 0, 1)
spline.points[1].co = (10, 0, 0, 1)
path = bpy.data.objects.new("Rigid Path", curve)
scene.collection.objects.link(path)
center = bpy.data.objects.new("Rigid Blast", None)
scene.collection.objects.link(center)
ground_mesh = bpy.data.meshes.new("Rigid Ground")
ground_mesh.from_pydata([(-20, -20, 0), (20, -20, 0), (20, 20, 0), (-20, 20, 0)],
                       [], [(0, 1, 2, 3)])
ground = bpy.data.objects.new("Rigid Ground", ground_mesh)
scene.collection.objects.link(ground)
settings.source, settings.path, settings.ground = source, path, ground
settings.count = settings.columns = 1
settings.start_frame, settings.end_frame = 1, 120
settings.blast_object, settings.blast_frame = center, 5
settings.blast_radius, settings.blast_falloff = 100, 0
settings.blast_strength, settings.blast_speed, settings.blast_upward = 1, 1, 2
settings.fracture_units, settings.fracture_count = True, 2
settings.fracture_scatter, settings.fracture_spin = 0.2, 0.5
for frame, repeat in ((40, False), (65, True), (90, True)):
    blast = settings.blasts.add()
    blast.center, blast.frame = center, frame
    blast.radius, blast.strength, blast.falloff = 100, 1, 0
    blast.speed, blast.upward = 2, 5
    blast.repeat_fracture, blast.fracture_count = repeat, 2
settings.rigid_fracture_depth = 3
bpy.context.view_layer.update()
before = set(bpy.data.collections)
addon._bake(bpy.context, settings)
baked = next(collection for collection in bpy.data.collections if collection not in before)
baked_name = baked.name
addon._build_preview(bpy.context, settings)
runtime = addon._PREVIEWS[scene.as_pointer()]
pieces = [obj for group in runtime["debris"] for obj, _matrices in group[2]]
baked_pieces = [obj for obj in baked.objects if obj.type == "MESH"]
assert len(pieces) == len(baked_pieces) == 14, len(pieces)
for frame, count in ((1, 0), (10, 2), (45, 2), (70, 4), (100, 8), (1, 0), (100, 8)):
    scene.frame_set(frame)
    bpy.context.view_layer.update()
    active = [obj for obj in pieces if not obj.hide_render]
    baked_active = [obj for obj in baked_pieces if not obj.hide_render]
    assert len(active) == len(baked_active) == count, (frame, len(active), len(baked_active))
    for a, b in zip(active, baked_active):
        assert all(abs(a.matrix_world[r][c] - b.matrix_world[r][c]) < 2e-4
                   for r in range(4) for c in range(4)), (frame, a.name)
scene.frame_set(39)
z_before = sum(obj.location.z for obj in pieces if not obj.hide_render)
scene.frame_set(45)
bpy.context.view_layer.update()
assert sum(obj.location.z for obj in pieces if not obj.hide_render) > z_before + 0.2
assert [tuple(v.co) for v in mesh.vertices] == original
old_preview = settings.preview_collection
before_meshes = set(bpy.data.meshes)
settings.fracture_count, settings.rigid_piece_limit = 8, 32
try:
    addon._build_preview(bpy.context, settings)
    raise AssertionError("Repeated fracture piece limit was not enforced")
except ValueError as error:
    assert "Limit" in str(error) or "limit" in str(error), error
assert settings.preview_collection == old_preview
assert set(bpy.data.meshes) == before_meshes
settings.fracture_count, settings.rigid_piece_limit = 2, 16384
preview_meshes = {obj.data.name for obj in pieces}
addon._clear_preview(scene)
assert all(bpy.data.meshes.get(name) is None for name in preview_meshes)
with tempfile.TemporaryDirectory(prefix="rigid_crowd_") as folder:
    filename = os.path.join(folder, "rigid_bake.blend")
    bpy.ops.wm.save_as_mainfile(filepath=filename)
    bpy.ops.wm.open_mainfile(filepath=filename)
    scene = bpy.context.scene
    scene.frame_set(100)
    assert sum(not obj.hide_render for obj in bpy.data.collections[baked_name].objects if obj.type == "MESH") == 8
    scene.frame_set(1)
    assert all(obj.hide_render for obj in bpy.data.collections[baked_name].objects if obj.type == "MESH")
print("Rust GPU rigid fracture, re-fracture, later shockwaves, preview/bake and reload passed")
