"""Exact million-element capacity and accelerated contact; run with Blender."""

import os
import sys
import unittest

import bpy
import numpy as np


ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import crowd_gpu_addon as addon

addon.register()


class MeshCapacity(unittest.TestCase):
    def setUp(self):
        self.settings = bpy.context.scene.gpu_crowd
        self.settings.start_frame, self.settings.end_frame = 1, 2
        self.settings.hits = self.settings.obstacles = self.settings.ground = None
        self.collection = bpy.data.collections.new("Capacity Colliders")
        bpy.context.scene.collection.children.link(self.collection)
        self.settings.hits = self.collection
        self.objects = []

    def tearDown(self):
        self.settings.hits = self.settings.obstacles = self.settings.ground = None
        for obj in self.objects:
            mesh = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.meshes.remove(mesh)
        bpy.data.collections.remove(self.collection)

    def mesh(self, vertices, triangles):
        mesh = bpy.data.meshes.new("Capacity Mesh")
        mesh.vertices.add(len(vertices))
        mesh.vertices.foreach_set("co", vertices.ravel())
        mesh.loops.add(triangles.size)
        mesh.loops.foreach_set("vertex_index", triangles.ravel())
        mesh.polygons.add(len(triangles))
        mesh.polygons.foreach_set("loop_start", np.arange(len(triangles), dtype=np.int32) * 3)
        mesh.polygons.foreach_set("loop_total", np.full(len(triangles), 3, dtype=np.int32))
        mesh.update(calc_edges=True)
        obj = bpy.data.objects.new("Capacity Collider", mesh)
        self.objects.append(obj)
        self.collection.objects.link(obj)
        bpy.context.view_layer.update()
        return obj

    def run_engine(self, payload, mode=None):
        return addon._engine_json(addon._engine_path(self.settings), payload, mode)

    @staticmethod
    def payload():
        return {
            "points": [[-1, 0], [3, 0]], "agents": [{"position": [-1, 0], "lateral": 0}],
            "frames": 3, "dt": 1, "speed": 3, "acceleration": 100,
            "radius": 0.1, "separation": 0, "body_height": 1.8, "cyclic": False,
        }

    def test_exact_million_geometry_sweep_rigid_contact_and_separate_collections(self):
        vertices = np.zeros((1_000_000, 3), dtype=np.float32)
        vertices[:, 0] = 1
        rows, cols = np.divmod(np.arange(501_501), 1001)
        vertices[:501_501, 1] = cols / 500 - 1
        vertices[:501_501, 2] = rows / 250
        rows, cols = np.divmod(np.arange(500_000, dtype=np.int32), 1000)
        a = rows * 1001 + cols
        triangles = np.empty((1_000_000, 3), dtype=np.int32)
        triangles[::2] = np.column_stack((a, a + 1, a + 1002))
        triangles[1::2] = np.column_stack((a, a + 1002, a + 1001))
        obj = self.mesh(vertices, triangles)
        _obstacles, snapshots = addon._mesh_collision_frames(bpy.context, self.settings)
        geometry = snapshots[0][0]
        self.assertEqual(geometry["vertex_count"], 1_000_000)
        self.assertEqual(len(geometry["triangles"]), 1_000_000)
        self.assertIs(snapshots[1][0], geometry)
        payload = self.payload()
        payload["mesh_hits"] = snapshots[:1]
        output = self.run_engine(payload)
        self.assertEqual(output["frames"][1][0][4], 1)
        self.assertEqual(output["frames"][2][0][:2], output["frames"][1][0][:2])
        payload.update(
            points=[[0, 3], [0, 6]], agents=[{"position": [0, 3], "lateral": 0}],
            mesh_obstacles=snapshots[:1])
        output = self.run_engine(payload)
        self.assertEqual(output["frames"][-1][0][4], 0)
        self.assertGreater(output["frames"][-1][0][1], 3.5)
        body = {
            "position": [0.99, 0, 1], "rotation": [0, 0, 0, 1],
            "velocity": [0, 0, 0], "angular_velocity": [0, 0, 0],
            "half_extents": [0.02, 0.02, 0.02], "mass": 1,
        }
        rigid = {
            "frames": 2, "dt": 1 / 24, "gravity": 0, "substeps": 1, "iterations": 4,
            "bodies": [body], "colliders": [[dict(geometry, collection=0), {
                "triangles": [[[10, 0, 0], [10, 1, 0], [10, 0, 1]]],
                "collection": 1, "vertex_count": 3,
            }]],
        }
        output = self.run_engine(rigid, "--rigid")
        self.assertLess(output["frames"][-1][0][0], 0.985)
        rigid["colliders"][0][1]["collection"] = 0
        with self.assertRaisesRegex(RuntimeError, "1,000,000"):
            self.run_engine(rigid, "--rigid")
        obj.data.vertices.add(1)
        obj.data.update()
        bpy.context.view_layer.update()
        with self.assertRaisesRegex(ValueError, "1,000,001 vertices"):
            addon._mesh_collision_frames(bpy.context, self.settings)
        print("Exact 1,000,000 vertices/triangles: Blender sampling, GPU sweep, 2M combined crowd triangles,"
              " rigid contact, and over-limit rejection passed", flush=True)

    def test_large_closed_mesh_containment_hole_and_sweep(self):
        bpy.ops.mesh.primitive_torus_add(
            major_segments=128, minor_segments=64, major_radius=2, minor_radius=0.3, location=(0, 0, 0.8))
        obj = bpy.context.object
        self.objects.append(obj)
        self.collection.objects.link(obj)
        bpy.context.view_layer.update()
        _obstacles, snapshots = addon._mesh_collision_frames(bpy.context, self.settings)
        payload = self.payload()
        payload.update(points=[[0, 0], [0, 1]], agents=[{"position": [0, 0], "lateral": 0}],
                       speed=0.5, mesh_hits=snapshots[:1])
        output = self.run_engine(payload)
        self.assertEqual(output["frames"][-1][0][4], 0)
        payload.update(points=[[2, 0], [3, 0]], agents=[{"position": [2, 0], "lateral": 0}])
        self.assertEqual(self.run_engine(payload)["frames"][0][0][4], 1)
        payload.update(points=[[0, 0], [3, 0]], agents=[{"position": [0, 0], "lateral": 0}], speed=3)
        self.assertEqual(self.run_engine(payload)["frames"][1][0][4], 1)
        geometry = snapshots[0][0]
        payload.update(points=[[2, 0], [2.1, 0]], agents=[{"position": [2, 0], "ground": 0.8, "lateral": 0}],
                       speed=0.001, body_height=0.05, frames=2,
                       mesh_hits=[[dict(geometry, closed=False)], [geometry]])
        output = self.run_engine(payload)
        self.assertEqual(output["frames"][0][0][4], 0)
        self.assertEqual(output["frames"][1][0][4], 1)

    def test_triangle_limit_counts_collection_total_before_fracture(self):
        vertices = np.array([[1, -1, 0], [1, 1, 0], [1, 0, 2]], dtype=np.float32)
        self.mesh(vertices, np.tile(np.array([[0, 1, 2]], dtype=np.int32), (1_000_001, 1)))
        with self.assertRaisesRegex(ValueError, "1,000,001 triangles"):
            addon._mesh_collision_frames(bpy.context, self.settings)


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(MeshCapacity)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    addon.unregister()
    if not result.wasSuccessful():
        raise SystemExit(1)
