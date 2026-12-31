"""Boolean-cut ground sections, GPU launches, later cuts, preview/bake/reload."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import bmesh
import bpy


ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import crowd_gpu_addon as addon

addon.register()


def cube(collection, name, centers, size=1):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    for center in centers:
        created = bmesh.ops.create_cube(bm, size=size)
        bmesh.ops.translate(bm, verts=created["verts"], vec=center)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def close(a, b):
    return all(abs(a[r][c] - b[r][c]) < 2e-4 for r in range(4) for c in range(4))


class GroundDebris(unittest.TestCase):
    def setUp(self):
        addon._clear_preview(bpy.context.scene)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        self.settings = self.scene.gpu_crowd
        self.source = bpy.data.collections.new("Boolean Ground Sources")
        self.scene.collection.children.link(self.source)
        self.sections = cube(self.source, "Precut Ground", [(0, 0, 0.5), (4, 0, 0.5)])
        self.untouched = cube(self.source, "Untouched Ground", [(15, 0, 0.5)])
        uv = self.sections.data.uv_layers.new(name="Ground UV")
        for loop in self.sections.data.loops:
            uv.data[loop.index].uv = (0.25, 0.75)
        color = self.sections.data.color_attributes.new(name="Ground Tint", type="FLOAT_COLOR", domain="POINT")
        for item in color.data:
            item.color = (0.2, 0.4, 0.6, 1)
        material = bpy.data.materials.new("Ground Material")
        self.sections.data.materials.append(material)
        self.cutter = cube(self.scene.collection, "Boolean Cutter", [(-0.4, 0, 0.85)], 0.4)
        self.cutter.hide_render = True
        self.boolean = self.sections.modifiers.new("Prepared Boolean", "BOOLEAN")
        self.boolean.operation = "DIFFERENCE"
        self.boolean.object = self.cutter
        base = bpy.data.meshes.new("Remaining Terrain")
        base.from_pydata([(-30, -10, 0), (30, -10, 0), (30, 10, 0), (-30, 10, 0)],
                         [], [(0, 1, 2, 3)])
        self.ground = bpy.data.objects.new("Remaining Terrain", base)
        self.scene.collection.objects.link(self.ground)
        self.center = bpy.data.objects.new("Ground Blast", None)
        self.scene.collection.objects.link(self.center)
        second_center = bpy.data.objects.new("Second Ground Blast", None)
        second_center.location.x = 4
        self.scene.collection.objects.link(second_center)
        s = self.settings
        s.ground_only, s.ground_debris, s.ground = True, self.source, self.ground
        s.obstacles = self.source
        s.start_frame, s.end_frame = 1, 120
        s.blast_object, s.blast_frame = self.center, 10
        s.blast_radius, s.blast_falloff = 1.5, 0
        s.blast_speed, s.blast_upward = 0, 4
        s.explode_ground = True
        s.fracture_scatter = s.fracture_spin = 0
        for center, frame, radius, ground, repeat in (
                (second_center, 35, 1.5, True, False),
                (self.center, 65, 100, False, False),
                (self.center, 95, 100, False, True)):
            blast = s.blasts.add()
            blast.center, blast.frame, blast.radius = center, frame, radius
            blast.speed, blast.upward, blast.falloff = 0, 4, 0
            blast.explode_ground, blast.repeat_fracture = ground, repeat
            blast.fracture_count = 2
            blast.fracture_scatter = blast.fracture_spin = 0
        self.original = [(obj, [tuple(v.co) for v in obj.data.vertices],
                          [tuple(p.vertices) for p in obj.data.polygons])
                         for obj in (self.sections, self.untouched)]
        self.scene.frame_set(1)
        bpy.context.view_layer.update()

    def tearDown(self):
        addon._clear_preview(bpy.context.scene)

    def test_boolean_loose_sections_later_blasts_bake_reload_and_source_ownership(self):
        evaluated = self.sections.evaluated_get(bpy.context.evaluated_depsgraph_get())
        mesh = evaluated.to_mesh()
        try:
            expected_colors = {
                (tuple(round(value, 5) for value in evaluated.matrix_world @ vertex.co),
                 tuple(round(value, 5) for value in mesh.color_attributes["Ground Tint"].data[index].color))
                for index, vertex in enumerate(mesh.vertices)}
        finally:
            evaluated.to_mesh_clear()
        inputs = []
        engine_json = addon._engine_json

        def capture(engine, payload, mode=None):
            if mode == "--rigid":
                inputs.append((len(payload["bodies"]), [
                    sum(len(mesh["triangles"]) for mesh in frame if mesh["collection"] == 3)
                    for frame in payload["colliders"]]))
                self.assertFalse(any(mesh.get("object") in {self.sections.name, self.untouched.name}
                                     for frame in payload["colliders"] for mesh in frame))
            return engine_json(engine, payload, mode)

        with patch.object(addon, "_engine_json", capture):
            adapter = addon._build_preview(bpy.context, self.settings)
        self.assertTrue(adapter)
        self.assertEqual([count for count, _triangles in inputs], [2, 6])
        self.assertGreater(inputs[0][1][8], inputs[0][1][9])
        self.assertGreater(inputs[0][1][33], inputs[0][1][34])
        runtime = addon._PREVIEWS[self.scene.as_pointer()]
        self.assertEqual(len(runtime["agents"]), 0)
        self.assertEqual(len(runtime["ground"]), 3)
        self.assertEqual(sum(len(group[2]) for group in runtime["debris"]), 6)
        self.assertTrue(self.sections.hide_get())
        self.assertFalse(self.sections.hide_render)
        snapshots = {}
        for frame, active in ((1, 0), (11, 1), (40, 2), (70, 2), (100, 4), (1, 0), (100, 4)):
            self.scene.frame_set(frame)
            bpy.context.view_layer.update()
            pieces = [obj for group in runtime["debris"] for obj, _matrices in group[2] if not obj.hide_render]
            self.assertEqual(len(pieces), active)
            self.assertEqual(sum(not obj.hide_render for obj, _matrices, _end in runtime["ground"]),
                             3 - (1 if frame >= 10 else 0) - (1 if frame >= 35 else 0))
            snapshots[frame] = [obj.matrix_world.copy() for obj in pieces]
        first = runtime["debris"][0][2][0]
        self.assertGreater(first[1][12].translation.z, first[1][8].translation.z + 0.2)
        self.assertGreater(first[1][68].translation.z, first[1][63].translation.z + 0.2)
        rest = runtime["ground"][0][0]
        self.assertEqual(rest.data.materials[0], self.sections.data.materials[0])
        self.assertIn("Ground UV", rest.data.uv_layers)
        self.assertIn("Ground Tint", rest.data.color_attributes)
        actual_colors = {
            (tuple(round(value, 5) for value in matrices[0] @ vertex.co),
             tuple(round(value, 5) for value in obj.data.color_attributes["Ground Tint"].data[index].color))
            for obj, matrices, _end in runtime["ground"] if obj["gpu_ground_source"] == self.sections.name
            for index, vertex in enumerate(obj.data.vertices)}
        self.assertEqual(actual_colors, expected_colors)
        self.assertNotEqual(sum(len(obj.data.polygons) for obj, _m, _end in runtime["ground"]
                                if obj["gpu_ground_source"] == self.sections.name),
                            len(self.sections.data.polygons))
        for obj, coordinates, polygons in self.original:
            self.assertEqual([tuple(v.co) for v in obj.data.vertices], coordinates)
            self.assertEqual([tuple(p.vertices) for p in obj.data.polygons], polygons)
        self.assertEqual(self.boolean.object, self.cutter)
        old_preview = self.settings.preview_collection
        meshes = set(bpy.data.meshes)
        self.settings.fracture_ground = True
        self.settings.fracture_count, self.settings.rigid_piece_limit = 32, 32
        second = self.settings.blasts[0]
        second.fracture_ground, second.fracture_count = True, 32
        with self.assertRaisesRegex(ValueError, "Limit"):
            addon._build_preview(bpy.context, self.settings)
        self.assertEqual(self.settings.preview_collection, old_preview)
        self.assertEqual(set(bpy.data.meshes), meshes)
        self.settings.fracture_ground, self.settings.rigid_piece_limit = False, 16384
        second.fracture_ground, second.fracture_count = False, 2
        before = set(bpy.data.collections)
        addon._bake(bpy.context, self.settings)
        baked = next(col for col in bpy.data.collections if col not in before)
        name = baked.name
        self.assertTrue(self.sections.hide_render)
        addon._clear_preview(self.scene)
        self.assertTrue(self.sections.hide_get())
        for frame, expected in snapshots.items():
            self.scene.frame_set(frame)
            bpy.context.view_layer.update()
            active = [obj for obj in baked.objects if obj.get("gpu_ground_dynamic") and not obj.hide_render]
            self.assertEqual(len(active), len(expected))
            self.assertTrue(all(close(obj.matrix_world, matrix) for obj, matrix in zip(active, expected)))
        with tempfile.TemporaryDirectory(prefix="gpu_ground_") as folder:
            path = os.path.join(folder, "ground_bake.blend")
            bpy.ops.wm.save_as_mainfile(filepath=path)
            bpy.ops.wm.open_mainfile(filepath=path)
        self.scene = bpy.context.scene
        self.scene.frame_set(100)
        bpy.context.view_layer.update()
        baked = bpy.data.collections[name]
        self.assertEqual(sum(obj.get("gpu_ground_dynamic", False) and not obj.hide_render
                             for obj in baked.objects), 4)
        sections = bpy.data.objects["Precut Ground"]
        self.assertTrue(sections.hide_render)
        for obj in list(baked.objects):
            bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.collections.remove(baked)
        self.assertEqual(bpy.ops.gpu_crowd.restore_ground_sources(), {"FINISHED"})
        self.assertFalse(sections.hide_render)
        self.assertFalse(sections.hide_get())

    def test_selected_ground_source_is_not_its_own_collider_and_can_be_further_cut(self):
        self.settings.end_frame = 25
        self.settings.blasts.clear()
        self.settings.ground = self.sections
        self.settings.fracture_ground, self.settings.fracture_count = True, 3
        self.untouched.hide_set(True)
        self.untouched.hide_render = True
        addon._build_preview(bpy.context, self.settings)
        runtime = addon._PREVIEWS[self.scene.as_pointer()]
        pieces = runtime["debris"][0][2]
        self.assertEqual(len(pieces), 3)
        self.assertTrue(all(matrices[18].translation.z > matrices[8].translation.z + 0.1
                            for _obj, matrices in pieces))
        source_names = {self.sections.name, self.untouched.name}
        colliders = addon.rigid._colliders(bpy.context, self.settings, addon._mesh_collision_frames, {
            "_ground_source_names": source_names,
            "_ground_colliders": [[] for _ in range(25)],
        })
        self.assertEqual(colliders, [])
        addon._clear_preview(self.scene)
        self.assertFalse(self.sections.hide_get())
        self.assertFalse(self.sections.hide_render)
        self.assertTrue(self.untouched.hide_get())
        self.assertTrue(self.untouched.hide_render)

    def test_invalid_animated_boolean_preserves_previous_preview(self):
        self.settings.end_frame = 25
        self.settings.blasts.clear()
        addon._build_preview(bpy.context, self.settings)
        old_preview = self.settings.preview_collection
        meshes = set(bpy.data.meshes)
        self.boolean.show_viewport = False
        self.boolean.keyframe_insert(data_path="show_viewport", frame=1)
        self.boolean.show_viewport = True
        self.boolean.keyframe_insert(data_path="show_viewport", frame=25)
        with self.assertRaisesRegex(ValueError, "animated deformation or topology"):
            addon._build_preview(bpy.context, self.settings)
        self.assertEqual(self.settings.preview_collection, old_preview)
        self.assertEqual(set(bpy.data.meshes), meshes)

    def test_ground_debris_and_crowds_with_animated_remaining_sections(self):
        self.settings.ground_only = False
        self.settings.end_frame = 50
        while len(self.settings.blasts) > 1:
            self.settings.blasts.remove(1)
        source = bpy.data.collections.new("Crowd Source")
        self.scene.collection.children.link(source)
        cube(source, "Crowd Unit", [(0, 0, 0.5)])
        curve = bpy.data.curves.new("Crowd Path", "CURVE")
        curve.dimensions = "3D"
        spline = curve.splines.new("POLY")
        spline.points.add(1)
        spline.points[0].co = (-4, 5, 0, 1)
        spline.points[1].co = (8, 5, 0, 1)
        path = bpy.data.objects.new("Crowd Path", curve)
        self.scene.collection.objects.link(path)
        self.settings.source, self.settings.path = source, path
        self.settings.count = self.settings.columns = 1
        self.untouched.keyframe_insert(data_path="location", frame=1)
        self.untouched.location.z = 0.2
        self.untouched.keyframe_insert(data_path="location", frame=20)
        self.scene.frame_set(1)
        bpy.context.view_layer.objects.active = self.sections
        self.sections.select_set(True)
        bpy.ops.object.modifier_apply(modifier=self.boolean.name)
        self.sections.keyframe_insert(data_path="location", frame=1)
        self.sections.location.x = 0.2
        self.sections.keyframe_insert(data_path="location", frame=10)
        captured = []
        engine_json = addon._engine_json

        def capture(engine, payload, mode=None):
            if mode == "--rigid":
                captured.extend(body["velocity"][0] for body in payload["bodies"])
            return engine_json(engine, payload, mode)

        with patch.object(addon, "_engine_json", capture):
            addon._build_preview(bpy.context, self.settings)
        self.assertGreater(captured[0], 0)
        runtime = addon._PREVIEWS[self.scene.as_pointer()]
        self.assertEqual(len(runtime["agents"]), 1)
        self.assertEqual(len(runtime["debris"]), 2)
        _obj, matrices, end = next(entry for entry in runtime["ground"]
                                   if entry[0]["gpu_ground_source"] == self.untouched.name)
        self.assertEqual(end, 50)
        self.assertAlmostEqual(matrices[25].translation.z - matrices[0].translation.z, 0.2, places=5)
        self.scene.frame_set(30)
        self.assertNotEqual(runtime["agents"][0][2][29][3], "DEAD")

    def test_no_fracture_suffix_preserves_ground_and_later_shockwaves(self):
        self.settings.blast_radius = 3
        self.settings.fracture_ground = True
        self.settings.fracture_count = 4
        for object_name, mesh_name in (
                ("Protected Ground-x", "Protected Ground Data"),
                ("Protected Ground", "Protected Ground Data-x")):
            with self.subTest(object_name=object_name, mesh_name=mesh_name):
                addon._clear_preview(self.scene)
                self.sections.name, self.sections.data.name = object_name, mesh_name
                addon._build_preview(bpy.context, self.settings)
                runtime = addon._PREVIEWS[self.scene.as_pointer()]
                self.assertEqual(len(runtime["ground"]), 2)
                pieces = [entry for group in runtime["debris"] for entry in group[2]]
                self.assertEqual(len(pieces), 1)
                obj, matrices = pieces[0]
                self.assertTrue(obj.data["gpu_fracture_whole"])
                self.assertGreater(matrices[18].translation.z, matrices[8].translation.z + 0.1)
                self.assertGreater(matrices[68].translation.z, matrices[63].translation.z + 0.2)
                self.scene.frame_set(100)
                bpy.context.view_layer.update()
                self.assertFalse(obj.hide_render)
                self.assertEqual([tuple(v.co) for v in self.sections.data.vertices], self.original[0][1])

    def test_thousands_of_prefractured_ground_sections(self):
        self.settings.blasts.clear()
        self.settings.obstacles = self.settings.ground = None
        self.settings.start_frame, self.settings.end_frame = 1, 32
        self.settings.blast_frame, self.settings.blast_radius, self.settings.blast_upward = 1, 100, 2
        source = bpy.data.collections.new("Thousands of Ground Pieces")
        self.scene.collection.children.link(source)
        obj = cube(source, "Prefractured Ground", [
            ((i % 64) * 0.5, (i // 64) * 0.5, 0.1) for i in range(2048)], 0.2)
        self.settings.ground_debris = source
        original = [tuple(vertex.co) for vertex in obj.data.vertices]
        addon._build_preview(bpy.context, self.settings)
        runtime = addon._PREVIEWS[self.scene.as_pointer()]
        self.assertEqual(len(runtime["ground"]), 2048)
        self.assertEqual(sum(len(group[2]) for group in runtime["debris"]), 2048)
        self.assertTrue(all(matrices[3].translation.z > 0.2 and matrices[-1].translation.z >= 0.098
                            for group in runtime["debris"] for _obj, matrices in group[2]))
        self.assertEqual([tuple(vertex.co) for vertex in obj.data.vertices], original)
        print("2,048 prefractured ground sections launched and simulated on the Rust GPU solver", flush=True)


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(
        unittest.defaultTestLoader.loadTestsFromTestCase(GroundDebris))
    addon.unregister()
    if not result.wasSuccessful():
        raise SystemExit(1)
