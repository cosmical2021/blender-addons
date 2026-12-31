import os
import sys
import tempfile
import unittest
from copy import deepcopy

import bmesh
import bpy

ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import crowd_gpu_addon as addon

addon.register()


def cube(collection, name, center, scale):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.location = center
    obj.scale = scale
    return obj


def mesh_payload(obj):
    bpy.context.view_layer.update()
    obj.data.calc_loop_triangles()
    return {"triangles": [[list(obj.matrix_world @ obj.data.vertices[v].co) for v in t.vertices]
                          for t in obj.data.loop_triangles], "closed": True}


class MeshFracture(unittest.TestCase):
    def setUp(self):
        self.scene = bpy.context.scene
        self.settings = self.scene.gpu_crowd
        self.settings.mesh_collision = False
        self.settings.fracture_units = False
        self.settings.independent_animation = False
        self.settings.ground = self.settings.hits = self.settings.obstacles = None
        self.settings.grid_routing = self.settings.grid_terrain = False
        self.source = bpy.data.collections.new("Source")
        self.scene.collection.children.link(self.source)
        self.unit = cube(self.source, "Solid Unit", (0, 0, 0.6), (0.3, 0.3, 0.6))
        self.colliders = bpy.data.collections.new("Colliders")
        self.scene.collection.children.link(self.colliders)
        self.payload = {
            "points": [[0, 0], [8, 0]], "agents": [{"position": [0, 0], "lateral": 0}],
            "frames": 100, "dt": 1 / 24, "speed": 2, "acceleration": 10,
            "radius": 0.15, "separation": 0, "cyclic": False, "body_height": 1.8,
        }

    def run_engine(self, payload):
        return addon._engine_json(addon._engine_path(self.settings), payload)

    def test_mesh_sweep_vertical_clearance_and_initial_inside(self):
        wall = cube(self.colliders, "Wall", (2, 0, 1), (0.1, 2, 1))
        self.payload["mesh_hits"] = [[mesh_payload(wall)]] * self.payload["frames"]
        output = self.run_engine(self.payload)
        self.assertEqual(output["frames"][-1][0][4], 1)
        self.assertLess(output["frames"][-1][0][0], 1.9)
        wall.location.z = 4
        self.payload["mesh_hits"] = [[mesh_payload(wall)]] * self.payload["frames"]
        output = self.run_engine(self.payload)
        self.assertEqual(output["frames"][-1][0][4], 0)
        self.assertGreater(output["frames"][-1][0][0], 6, output["frames"][::20])
        wall.location = (0, 0, 1)
        self.payload["mesh_hits"] = [[mesh_payload(wall)]] * self.payload["frames"]
        output = self.run_engine(self.payload)
        self.assertEqual(output["frames"][0][0][4], 1)
        fast = deepcopy(self.payload)
        fast["agents"][0]["position"] = [-2, 0]
        fast["speed"], fast["acceleration"], fast["dt"], fast["frames"] = 10, 100, 1, 2
        fast["mesh_hits"] = fast["mesh_hits"][:2]
        self.assertEqual(self.run_engine(fast)["frames"][1][0][4], 1)

    def test_empty_space_within_mesh_bounding_box_and_grid_detour(self):
        mesh = bpy.data.meshes.new("Triangle")
        mesh.from_pydata([(1, 1, 0), (5, 1, 0), (1, 5, 0)], [], [(0, 1, 2)])
        triangle = bpy.data.objects.new("Triangle", mesh)
        self.colliders.objects.link(triangle)
        geometry = mesh_payload(triangle)
        geometry["closed"] = False
        self.payload["agents"][0]["position"] = [4, 4]
        self.payload["points"] = [[4, 4], [6, 4]]
        self.payload["mesh_hits"] = [[geometry]] * 100
        output = self.run_engine(self.payload)
        self.assertEqual(output["frames"][-1][0][4], 0)
        wall = cube(self.colliders, "Detour", (2, 0, 1), (0.2, 1, 1))
        self.payload.update(points=[[0, 0], [8, 0]], agents=[{"position": [0, 0], "lateral": 0}],
                            mesh_hits=[], mesh_obstacles=[[mesh_payload(wall)]] * 200,
                            frames=200, grid_routing=True, grid_cell=0.25, grid_margin=3, grid_limit=100000)
        output = self.run_engine(self.payload)
        self.assertGreater(output["frames"][-1][0][0], 6)
        self.assertTrue(all((max(1.8 - p[0], 0, p[0] - 2.2) ** 2
                             + max(-1 - p[1], 0, p[1] - 1) ** 2) ** 0.5 >= 0.149
                            for frame in output["frames"] for p in frame))

    def test_closed_mesh_hole_and_evaluated_animation_sampling(self):
        bpy.ops.mesh.primitive_torus_add(major_segments=16, minor_segments=8,
                                        location=(0, 0, 0.8), major_radius=2, minor_radius=0.3)
        torus = bpy.context.object
        self.payload.update(points=[[0, 0], [0, 1]],
                            mesh_hits=[[mesh_payload(torus)]] * self.payload["frames"])
        self.assertEqual(self.run_engine(self.payload)["frames"][-1][0][4], 0)
        wall = cube(self.colliders, "Animated Collider", (2, 0, 1), (0.1, 1, 1))
        wall.keyframe_insert(data_path="location", frame=1)
        wall.location.z = 5
        wall.rotation_euler.z = 0.6
        wall.keyframe_insert(data_path="location", frame=10)
        wall.keyframe_insert(data_path="rotation_euler", frame=10)
        self.settings.start_frame, self.settings.end_frame = 1, 10
        self.settings.obstacles = self.colliders
        self.scene.frame_set(3, subframe=0.25)
        original = [tuple(v.co) for v in wall.data.vertices]
        obstacles, hits = addon._mesh_collision_frames(bpy.context, self.settings)
        self.assertEqual(len(obstacles), 10)
        self.assertEqual(hits, [])
        self.assertTrue(all(frame[0]["closed"] for frame in obstacles))
        self.assertAlmostEqual(min(v[2] for t in obstacles[0][0]["triangles"] for v in t), 0)
        self.assertAlmostEqual(min(v[2] for t in obstacles[-1][0]["triangles"] for v in t), 4)
        self.assertEqual([tuple(v.co) for v in wall.data.vertices], original)
        self.assertEqual(self.scene.frame_current, 3)
        self.assertAlmostEqual(self.scene.frame_subframe, 0.25)

    def test_mesh_grid_maze_and_opening_animated_wall(self):
        walls = [cube(self.colliders, "Maze", center, scale) for center, scale in (
            ((1.25, 0, 1), (0.25, 2, 1)),
            ((0, 1.75, 1), (1.5, 0.25, 1)),
            ((0, -1.75, 1), (1.5, 0.25, 1)),
        )]
        self.payload.update(points=[[0, 0], [6, 0]], frames=480, grid_routing=True,
                            grid_cell=0.25, grid_margin=4, grid_limit=100000,
                            mesh_obstacles=[[mesh_payload(w) for w in walls]] * 480)
        output = self.run_engine(self.payload)
        self.assertLess(min(frame[0][0] for frame in output["frames"]), -1.5, output["frames"][::60])
        self.assertGreater(output["frames"][-1][0][0], 4)
        wall = cube(self.colliders, "Opening", (1.15, 0, 1), (0.15, 20, 1))
        self.payload.update(frames=180, mesh_obstacles=[[mesh_payload(wall)]] * 50 + [[]] * 130)
        output = self.run_engine(self.payload)
        self.assertLess(output["frames"][49][0][0], 0.8)
        self.assertGreater(output["frames"][-1][0][0], 2)

    def configure_fracture(self):
        curve = bpy.data.curves.new("Path", "CURVE")
        curve.dimensions = "3D"
        spline = curve.splines.new("POLY")
        spline.points.add(1)
        spline.points[0].co = (0, 0, 0, 1)
        spline.points[1].co = (8, 0, 0, 1)
        path = bpy.data.objects.new("Path", curve)
        self.scene.collection.objects.link(path)
        settings = self.settings
        settings.source, settings.path = self.source, path
        settings.count = settings.columns = 1
        settings.start_frame, settings.end_frame = 1, 80
        settings.speed, settings.acceleration = 2, 10
        settings.blast_object = bpy.data.objects.new("Blast", None)
        self.scene.collection.objects.link(settings.blast_object)
        settings.blast_frame, settings.blast_radius = 10, 10
        settings.blast_strength, settings.blast_falloff = 1, 0
        settings.fracture_units, settings.fracture_count = True, 4
        return settings

    def test_fracture_preview_bake_reload_and_cleanup(self):
        settings = self.configure_fracture()
        original = [tuple(v.co) for v in self.unit.data.vertices]
        before = set(bpy.data.collections)
        addon._bake(bpy.context, settings)
        baked = next(c for c in bpy.data.collections if c not in before)
        baked_name = baked.name
        baked_pieces = sorted((o for o in baked.objects if o.type == "MESH"), key=lambda o: o.name)
        self.assertEqual(len(baked_pieces), 4)
        before_meshes = set(bpy.data.meshes)
        addon._build_preview(bpy.context, settings)
        preview_pieces = sorted((o for o in settings.preview_collection.objects if o.type == "MESH"),
                                key=lambda o: o.name)
        root = next(o for o in baked.objects if o.type == "EMPTY")
        for frame in (1, 9, 10, 25, 80, 1):
            self.scene.frame_set(frame)
            bpy.context.view_layer.update()
            self.assertEqual(root.hide_render, frame >= 10)
            for a, b in zip(baked_pieces, preview_pieces):
                self.assertEqual(a.hide_render, frame < 10)
                self.assertEqual(a.hide_render, b.hide_render)
                if frame >= 10:
                    self.assertTrue(all(abs(a.matrix_world[r][c] - b.matrix_world[r][c]) < 1e-4
                                        for r in range(4) for c in range(4)),
                                    (frame, a.name, list(a.matrix_world), list(b.matrix_world)))
        addon._clear_preview(self.scene)
        self.assertEqual(set(bpy.data.meshes), before_meshes)
        self.assertEqual([tuple(v.co) for v in self.unit.data.vertices], original)
        settings.blast_object = None
        with tempfile.TemporaryDirectory(prefix="crowd_fracture_") as folder:
            blend = os.path.join(folder, "fracture.blend")
            bpy.ops.wm.save_as_mainfile(filepath=blend)
            bpy.ops.wm.open_mainfile(filepath=blend)
            self.scene = bpy.context.scene
            self.settings = self.scene.gpu_crowd
            self.scene.frame_set(25)
            pieces = [o for o in bpy.data.collections[baked_name].objects if o.type == "MESH"]
            self.assertEqual(len(pieces), 4)
            self.assertTrue(all(not o.hide_render for o in pieces))
            self.scene.frame_set(1)
            self.assertTrue(all(o.hide_render for o in pieces))

    def test_independent_action_fracture_matches_preview_and_rewinds(self):
        settings = self.configure_fracture()
        settings.independent_animation = True
        settings.idle_speed, settings.run_speed = 0, 100
        self.unit.location.x = 0
        self.unit.keyframe_insert(data_path="location", index=0, frame=1)
        self.unit.location.x = 0.4
        self.unit.keyframe_insert(data_path="location", index=0, frame=13)
        before = set(bpy.data.collections)
        addon._bake(bpy.context, settings)
        baked = next(c for c in bpy.data.collections if c not in before)
        addon._build_preview(bpy.context, settings)
        debris = addon._PREVIEWS[self.scene.as_pointer()]["debris"][0]
        preview_pieces = [obj for obj, _matrices in debris[2]]
        baked_pieces = sorted((obj for obj in baked.objects if " Piece " in obj.name), key=lambda obj: obj.name)
        self.assertEqual(len(baked_pieces), 4)
        for frame in (10, 25, 80, 1, 10):
            self.scene.frame_set(frame)
            bpy.context.view_layer.update()
            self.assertTrue(all(item.hide_render for item in debris[0]) if frame >= 10
                            else any(not item.hide_render for item in debris[0]))
            if frame >= 10:
                for a, b in zip(baked_pieces, preview_pieces):
                    self.assertTrue(all(abs(a.matrix_world[r][c] - b.matrix_world[r][c]) < 1e-4
                                        for r in range(4) for c in range(4)))
        addon._clear_preview(self.scene)
        settings.independent_animation = False
        settings.blast_object = None

    def test_mesh_collision_with_ground_uses_terrain_elevation(self):
        settings = self.configure_fracture()
        settings.blast_object = None
        settings.fracture_units = False
        settings.mesh_collision = True
        ground_mesh = bpy.data.meshes.new("Ground")
        ground_mesh.from_pydata([(-20, -20, 2), (20, -20, 2), (20, 20, 2), (-20, 20, 2)],
                               [], [(0, 1, 2, 3)])
        ground = bpy.data.objects.new("Ground", ground_mesh)
        self.scene.collection.objects.link(ground)
        settings.ground = ground
        with self.assertRaisesRegex(ValueError, "Terrain Routing"):
            addon._prepare_simulation(bpy.context, settings)
        settings.grid_routing = settings.grid_terrain = True
        settings.grid_cell, settings.grid_margin = 0.25, 4
        overhead = cube(self.colliders, "Overhead", (2, 0, 5), (0.1, 1, 0.5))
        settings.obstacles = self.colliders
        payload, _, data, heights, _, _, _ = addon._prepare_simulation(bpy.context, settings)
        self.assertEqual(payload["obstacles"], [])
        self.assertEqual(payload["agents"][0]["ground"], 2)
        self.assertGreater(data["frames"][-1][0][0], 5)
        self.assertAlmostEqual(heights[-1][0], 2)
        overhead.location.z = 3
        bpy.context.view_layer.update()
        _, _, data, _, _, _, _ = addon._prepare_simulation(bpy.context, settings)
        self.assertTrue(all((max(1.9 - p[0], 0, p[0] - 2.1) ** 2
                             + max(-1 - p[1], 0, p[1] - 1) ** 2) ** 0.5 >= settings.radius - 1e-3
                            for frame in data["frames"] for p in frame))
        settings.mesh_collision = settings.grid_routing = settings.grid_terrain = False
        settings.ground = settings.obstacles = None

    def test_fracture_event_only_new_blast_deaths_and_invalid_mesh_input(self):
        blast = {"frame": 2, "position": [0, 0], "radius": 10, "strength": 1,
                 "speed": 3, "upward": 3, "falloff": 0, "fracture": True}
        self.payload["explosions"] = [blast, dict(blast, frame=20)]
        self.assertEqual(self.run_engine(self.payload)["fractures"], [[2, 0]])
        self.payload["hits"] = [[[-1, -1, 1, 1]]] * self.payload["frames"]
        self.assertEqual(self.run_engine(self.payload)["fractures"], [None])
        self.payload["hits"] = []
        self.payload["explosions"][0]["frame"] = 0
        self.assertEqual(self.run_engine(self.payload)["fractures"], [[0, 0]])
        self.payload["mesh_hits"] = [[{"triangles": [], "closed": True}]] * self.payload["frames"]
        with self.assertRaisesRegex(RuntimeError, "nonempty"):
            self.run_engine(self.payload)


result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(MeshFracture))
if not result.wasSuccessful():
    raise SystemExit(1)
