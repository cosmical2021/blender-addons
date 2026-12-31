"""Run with Blender --background --factory-startup --python-exit-code 1 --python this_file."""

import importlib.util
import os
import unittest

import bmesh
import bpy
from mathutils import Matrix, Vector


ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec = importlib.util.spec_from_file_location("crowd_fracture", os.path.join(ROOT, "crowd_gpu_addon", "fracture.py"))
fracture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(fracture)


def cube(name, collection):
    mesh = bpy.data.meshes.new(name)
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=2)
    bm.to_mesh(mesh)
    bm.free()
    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    return obj


def collection(name):
    result = bpy.data.collections.new(name)
    bpy.context.scene.collection.children.link(result)
    return result


def volume(mesh):
    bm = bmesh.new()
    bm.from_mesh(mesh)
    result = abs(bm.calc_volume(signed=True))
    closed = all(edge.is_manifold for edge in bm.edges)
    bm.free()
    return result, closed


def coordinates(mesh):
    return [tuple(round(value, 6) for value in vertex.co) for vertex in mesh.vertices]


def matrix_close(first, second, tolerance=1e-5):
    return all(abs(first[row][col] - second[row][col]) < tolerance
               for row in range(4) for col in range(4))


class FractureIntegration(unittest.TestCase):
    def setUp(self):
        self.owned = []
        self.source = collection("Source")

    def tearDown(self):
        for mesh in self.owned:
            if mesh.name in bpy.data.meshes:
                bpy.data.meshes.remove(mesh)

    def fracture(self, source, count, seed=7):
        bpy.context.view_layer.update()
        pieces = fracture.fracture_collection(source, bpy.context.evaluated_depsgraph_get(), count, seed)
        self.owned.extend(piece.mesh for piece in pieces)
        return pieces

    def test_closed_caps_volume_determinism_and_originals(self):
        obj = cube("Solid", self.source)
        material = bpy.data.materials.new("Material")
        obj.data.materials.append(material)
        original_vertices = coordinates(obj.data)
        original_polygons = [tuple(face.vertices) for face in obj.data.polygons]
        original_matrix = obj.matrix_world.copy()
        override = bpy.data.materials.new("Object override")
        obj.material_slots[0].link = "OBJECT"
        obj.material_slots[0].material = override
        pieces = self.fracture(self.source, 8)
        repeat = self.fracture(self.source, 8)
        different = self.fracture(self.source, 8, 8)
        self.assertEqual(len(pieces), 8)
        self.assertAlmostEqual(sum(volume(piece.mesh)[0] for piece in pieces), 8.0, places=4)
        self.assertTrue(all(volume(piece.mesh)[1] for piece in pieces))
        self.assertTrue(all(piece.mesh.materials[0] == override for piece in pieces))
        self.assertEqual([coordinates(p.mesh) for p in pieces], [coordinates(p.mesh) for p in repeat])
        self.assertTrue(all(matrix_close(a.matrix, b.matrix) for a, b in zip(pieces, repeat)))
        self.assertNotEqual([coordinates(p.mesh) for p in pieces], [coordinates(p.mesh) for p in different])
        self.assertEqual(coordinates(obj.data), original_vertices)
        self.assertEqual([tuple(face.vertices) for face in obj.data.polygons], original_polygons)
        self.assertTrue(matrix_close(obj.matrix_world, original_matrix))
        self.assertEqual(obj.data.materials[0], material)

    def test_open_surface_preserves_uv_materials_and_wire(self):
        mesh = bpy.data.meshes.new("Open")
        mesh.from_pydata([(-1, -1, 0), (0, -1, 0), (1, -1, 0),
                          (-1, 1, 0), (0, 1, 0), (1, 1, 0), (2, 1, 0)],
                         [(5, 6)], [(0, 1, 4, 3), (1, 2, 5, 4)])
        mesh.update()
        obj = bpy.data.objects.new("Open", mesh)
        self.source.objects.link(obj)
        material = bpy.data.materials.new("Surface material")
        mesh.materials.append(material)
        material2 = bpy.data.materials.new("Second surface material")
        mesh.materials.append(material2)
        mesh.polygons[1].material_index = 1
        uv = mesh.uv_layers.new(name="UVMap")
        for loop in mesh.loops:
            vertex = mesh.vertices[loop.vertex_index].co
            uv.data[loop.index].uv = ((vertex.x + 1) / 2, (vertex.y + 1) / 2)
        before_vertices = coordinates(mesh)
        before_edges = [tuple(edge.vertices) for edge in mesh.edges]
        before_uv = [tuple(loop.uv) for loop in uv.data]
        pieces = self.fracture(self.source, 4)
        self.assertEqual(len(pieces), 4)
        self.assertTrue(all(not volume(piece.mesh)[1] for piece in pieces))
        self.assertAlmostEqual(sum(poly.area for piece in pieces for poly in piece.mesh.polygons),
                               4.0, places=4)
        wire_length = 0.0
        for piece in pieces:
            self.assertEqual(piece.mesh.materials[0], material)
            self.assertEqual(piece.mesh.materials[1], material2)
            for poly in piece.mesh.polygons:
                center = sum((piece.matrix @ piece.mesh.vertices[index].co for index in poly.vertices),
                             Vector()) / len(poly.vertices)
                self.assertEqual(poly.material_index, 0 if center.x < 0 else 1)
                for loop_index in poly.loop_indices:
                    loop = piece.mesh.loops[loop_index]
                    point = piece.matrix @ piece.mesh.vertices[loop.vertex_index].co
                    actual = piece.mesh.uv_layers["UVMap"].data[loop_index].uv
                    self.assertAlmostEqual(actual.x, (point.x + 1) / 2, places=5)
                    self.assertAlmostEqual(actual.y, (point.y + 1) / 2, places=5)
            for edge in piece.mesh.edges:
                a, b = [piece.matrix @ piece.mesh.vertices[index].co for index in edge.vertices]
                if min(a.x, b.x) >= 1 - 1e-5 and abs(a.y - 1) < 1e-5 and abs(b.y - 1) < 1e-5:
                    wire_length += (a - b).length
        self.assertAlmostEqual(wire_length, 1.0, places=5)
        self.assertEqual(coordinates(mesh), before_vertices)
        self.assertEqual([tuple(edge.vertices) for edge in mesh.edges], before_edges)
        self.assertEqual([tuple(loop.uv) for loop in uv.data], before_uv)

        obj.name = "Open-(X)"
        whole = self.fracture(self.source, 4)
        self.assertEqual(len(whole), 1)
        self.assertEqual(len(whole[0].mesh.polygons), 2)
        self.assertEqual(len(whole[0].mesh.edges), len(before_edges))

    def test_hollow_solid_preserves_cavity_and_tiny_solids_do_not_duplicate(self):
        obj = cube("Hollow", self.source)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        inner = bmesh.ops.create_cube(bm, size=1)
        inner_faces = {face for vertex in inner["verts"] for face in vertex.link_faces}
        bmesh.ops.reverse_faces(bm, faces=list(inner_faces))
        bm.to_mesh(obj.data)
        bm.free()
        original = coordinates(obj.data)
        pieces = self.fracture(self.source, 8)
        self.assertEqual(len(pieces), 8)
        self.assertTrue(all(volume(piece.mesh)[1] for piece in pieces))
        self.assertAlmostEqual(sum(volume(piece.mesh)[0] for piece in pieces), 7.0, places=4)
        self.assertEqual(coordinates(obj.data), original)
        self.source.objects.unlink(obj)
        tiny = cube("Tiny", self.source)
        for vertex in tiny.data.vertices:
            vertex.co *= 1e-8
        pieces = self.fracture(self.source, 8)
        self.assertEqual(len(pieces), 8)
        self.assertTrue(all(volume(piece.mesh)[1] for piece in pieces))
        self.assertAlmostEqual(sum(volume(piece.mesh)[0] for piece in pieces) / 8e-24, 1.0, places=4)

    def test_animation_at_current_frame(self):
        obj = cube("Animated", self.source)
        obj.location = (0, 0, 0)
        obj.keyframe_insert(data_path="location", frame=1)
        obj.location = (6, 0, 0)
        obj.keyframe_insert(data_path="location", frame=5)
        bpy.context.scene.frame_set(1)
        first = self.fracture(self.source, 1)[0]
        bpy.context.scene.frame_set(5)
        second = self.fracture(self.source, 1)[0]
        self.assertAlmostEqual(first.matrix.translation.x, 0)
        self.assertAlmostEqual(second.matrix.translation.x, 6)

    def test_no_fracture_suffix_on_object_or_mesh_name(self):
        for object_name, mesh_name, whole in (
                ("Protected Object-x", "Protected Object Data", True),
                ("Protected Mesh Object", "Protected Mesh Data-x", True),
                ("Suffix-x-middle", "Suffix Data-x-middle", False),
                ("Duplicate-x.001", "Duplicate Data", False)):
            with self.subTest(object_name=object_name, mesh_name=mesh_name):
                source = collection(object_name + " Source")
                obj = cube(object_name, source)
                obj.data.name = mesh_name
                original = coordinates(obj.data)
                pieces = self.fracture(source, 4)
                self.assertEqual(len(pieces), 1 if whole else 4)
                self.assertTrue(all(bool(piece.mesh["gpu_fracture_whole"]) == whole
                                    for piece in pieces))
                self.assertAlmostEqual(sum(volume(piece.mesh)[0] for piece in pieces), 8, places=4)
                if whole:
                    self.assertEqual(len(pieces[0].mesh.polygons), 6)
                self.assertEqual(coordinates(obj.data), original)

    def test_armature_deformation_is_evaluated(self):
        armature = bpy.data.armatures.new("RigData")
        rig = bpy.data.objects.new("Rig", armature)
        self.source.objects.link(rig)
        bpy.context.view_layer.objects.active = rig
        rig.select_set(True)
        bpy.ops.object.mode_set(mode="EDIT")
        bone = armature.edit_bones.new("Bone")
        bone.head = (0, 0, 0)
        bone.tail = (0, 0, 1)
        bpy.ops.object.mode_set(mode="OBJECT")
        obj = cube("Skinned", self.source)
        obj.parent = rig
        group = obj.vertex_groups.new(name="Bone")
        group.add(list(range(len(obj.data.vertices))), 1.0, "REPLACE")
        modifier = obj.modifiers.new("Armature", "ARMATURE")
        modifier.object = rig
        rig.pose.bones["Bone"].location.x = 2
        before = coordinates(obj.data)
        result = self.fracture(self.source, 1)[0]
        self.assertEqual(coordinates(obj.data), before)
        source_points = [tuple(round(c, 5) for c in vertex.co) for vertex in obj.data.vertices]
        points = [tuple(round(c, 5) for c in result.matrix @ vertex.co) for vertex in result.mesh.vertices]
        self.assertNotEqual(sorted(points), sorted(source_points))
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        evaluated_mesh = evaluated.to_mesh()
        try:
            expected = [tuple(round(c, 5) for c in evaluated.matrix_world @ vertex.co)
                        for vertex in evaluated_mesh.vertices]
            self.assertEqual(sorted(points), sorted(expected))
        finally:
            evaluated.to_mesh_clear()
        rig.select_set(False)

    def test_hierarchy_nested_instances_whole_and_evaluated_geometry(self):
        self.source.instance_offset = (1, 2, 0)
        parent = bpy.data.objects.new("Parent", None)
        self.source.objects.link(parent)
        parent.location = (4, 0, 0)
        obj = cube("Fracture", self.source)
        obj.parent = parent
        obj.location = (0, 3, 0)
        obj.rotation_euler.z = 0.4
        obj.scale = (2, 1, 0.5)
        modifier = obj.modifiers.new("Evaluated", "DISPLACE")
        modifier.strength = 0.4
        original = coordinates(obj.data)
        nested = collection("Nested")
        nested.instance_offset = (0.5, 0, 0)
        whole = cube("Part-(X)", nested)
        whole.location = (0, 2, 1)
        instance = bpy.data.objects.new("Nested instance", None)
        self.source.objects.link(instance)
        instance.instance_type = "COLLECTION"
        instance.instance_collection = nested
        instance.location = (1, 5, 0)
        instance.rotation_euler.z = 0.7
        pieces = self.fracture(self.source, 3)
        self.assertEqual(len(pieces), 3)
        whole_pieces = [p for p in pieces if len(p.mesh.polygons) == 6 and
                        abs(volume(p.mesh)[0] - 8.0) < 1e-5]
        self.assertEqual(len(whole_pieces), 1)
        expected = (Matrix.Translation(-self.source.instance_offset) @ instance.matrix_world
                    @ Matrix.Translation(-nested.instance_offset) @ whole.matrix_world)
        self.assertTrue(matrix_close(whole_pieces[0].matrix, expected))
        self.assertEqual(coordinates(obj.data), original)
        self.assertGreater(sum(volume(p.mesh)[0] for p in pieces) - 8, 8.0)
        actual_points = [p.matrix @ v.co for p in pieces for v in p.mesh.vertices]
        source_matrix = Matrix.Translation(-self.source.instance_offset) @ obj.matrix_world
        evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        evaluated_mesh = evaluated.to_mesh()
        try:
            for vertex in evaluated_mesh.vertices:
                point = source_matrix @ vertex.co
                self.assertLess(min((point - candidate).length for candidate in actual_points), 1e-4)
        finally:
            evaluated.to_mesh_clear()

    def test_invalid_inputs_and_ownership_cleanup(self):
        with self.assertRaises(ValueError):
            self.fracture(self.source, 1)
        obj = cube("Whole-(X)", self.source)
        duplicate = cube("Whole-(X)", self.source)
        self.assertTrue(duplicate.name.endswith(".001"))
        self.assertEqual(len(self.fracture(self.source, 1)), 2)
        whole_pieces = self.fracture(self.source, 2)
        self.assertEqual(len(whole_pieces), 2)
        split = self.fracture(self.source, 3)
        self.assertEqual(len(split), 3)
        self.assertEqual(sum(abs(volume(piece.mesh)[0] - 8) < 1e-5 for piece in split), 1)
        only_whole = collection("Only whole")
        cube("A-(X)", only_whole)
        cube("B-(X)", only_whole)
        self.assertEqual(len(self.fracture(only_whole, 10)), 2)
        for count in (0, 33, True):
            with self.assertRaises(ValueError):
                self.fracture(self.source, count)
        obj.name = "Broken"
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.delete(bm, geom=[next(iter(bm.faces))], context="FACES")
        bm.to_mesh(obj.data)
        bm.free()
        self.assertEqual(len(self.fracture(self.source, 3)), 3)
        for name, vertices, faces in (
                ("Empty", [], []),
                ("Zero area", [(0, 0, 0), (1, 0, 0), (2, 0, 0)], [(0, 1, 2)])):
            invalid = collection(name)
            mesh = bpy.data.meshes.new(name)
            mesh.from_pydata(vertices, [], faces)
            invalid.objects.link(bpy.data.objects.new(name, mesh))
            before = set(bpy.data.meshes)
            with self.assertRaisesRegex(ValueError, "empty or has zero-area"):
                self.fracture(invalid, 1)
            self.assertEqual(set(bpy.data.meshes), before)
        too_many = collection("Too many")
        for index in range(33):
            cube(f"Cube{index}", too_many)
        with self.assertRaisesRegex(ValueError, "32 mesh"):
            self.fracture(too_many, 1)
        unsupported = collection("Unsupported")
        light = bpy.data.objects.new("Light", bpy.data.lights.new("Light", "POINT"))
        unsupported.objects.link(light)
        with self.assertRaisesRegex(ValueError, "Unsupported object"):
            self.fracture(unsupported, 1)

    def test_ballistic_floor_freeze_and_determinism(self):
        obj = cube("Ballistic", self.source)
        mesh = obj.data
        initial = Matrix.Translation((3, -1, 5)) @ Matrix.Diagonal((1, 0.6, 0.4, 1))
        args = (mesh, initial)
        kwargs = dict(impulse=(2, -1, 4), scatter=0.7, spin=2.3, gravity=9.81, floor_z=0, seed=10)
        self.assertTrue(matrix_close(fracture.ballistic_pose(*args, 0, **kwargs), initial))
        moving = fracture.ballistic_pose(*args, 0.3, **kwargs)
        self.assertGreater(moving.translation.z, initial.translation.z)
        self.assertTrue(matrix_close(moving, fracture.ballistic_pose(*args, 0.3, **kwargs)))
        self.assertFalse(matrix_close(moving, fracture.ballistic_pose(*args, 0.3, **dict(kwargs, seed=11))))
        landed = fracture.ballistic_pose(*args, 10, **kwargs)
        self.assertTrue(matrix_close(landed, fracture.ballistic_pose(*args, 100, **kwargs)))
        self.assertAlmostEqual(min((landed @ vertex.co).z for vertex in mesh.vertices), 0, places=5)
        for time in (0, 0.5, 1, 1.5, 2, 3, 10):
            pose = fracture.ballistic_pose(*args, time, **kwargs)
            self.assertGreaterEqual(min((pose @ vertex.co).z for vertex in mesh.vertices), -1e-5)
        with self.assertRaises(ValueError):
            fracture.ballistic_pose(*args, 1, **dict(kwargs, gravity=0))
        takeoff = fracture.ballistic_pose(mesh, Matrix.Translation((0, 0, 1)), 0.2,
                                          impulse=(0, 0, 5), scatter=0, spin=0,
                                          gravity=9.81, floor_z=0, seed=1)
        self.assertGreater(takeoff.translation.z, 1.5)
        below = Matrix.Translation((0, 0, -2))
        lifted = fracture.ballistic_pose(mesh, below, 1, **kwargs)
        self.assertAlmostEqual(min((lifted @ vertex.co).z for vertex in mesh.vertices), 0, places=5)

    def test_ballistic_batched_high_spin_and_initial_floor(self):
        mesh = cube("Fast spin", self.source).data
        initial = Matrix.Translation((0, 0, 4))
        kwargs = dict(impulse=(0, 0, -3), scatter=0, spin=500, gravity=9.81, floor_z=0, seed=3)
        times = [10, 0.1, 0, 0.5, 5]
        poses = fracture.ballistic_poses(mesh, initial, times, **kwargs)
        for time, pose in zip(times, poses):
            self.assertTrue(matrix_close(pose, fracture.ballistic_pose(mesh, initial, time, **kwargs)))
            self.assertGreaterEqual(min((pose @ vertex.co).z for vertex in mesh.vertices), -1e-5)
        self.assertTrue(matrix_close(poses[0], poses[4]))
        for downward in (0, -3):
            floor = Matrix.Translation((0, 0, 1))
            still = fracture.ballistic_poses(mesh, floor, [0, 0.5, 10],
                                              impulse=(0, 0, downward), scatter=0, spin=0,
                                              gravity=9.81, floor_z=0, seed=2)
            self.assertTrue(all(matrix_close(pose, floor) for pose in still))
        limit = fracture._MAX_COLLISION_STEPS
        try:
            fracture._MAX_COLLISION_STEPS = 1
            with self.assertRaisesRegex(RuntimeError, "iteration limit"):
                fracture.ballistic_pose(mesh, initial, 10, **kwargs)
        finally:
            fracture._MAX_COLLISION_STEPS = limit
        with self.assertRaisesRegex(RuntimeError, "cannot advance|non-finite"):
            fracture.ballistic_pose(mesh, initial, 10, **dict(kwargs, spin=1e308))


if __name__ == "__main__":
    result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(FractureIntegration))
    if not result.wasSuccessful():
        raise SystemExit(1)
