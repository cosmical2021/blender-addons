"""Batch fractured meshes through the Rust GPU solver, including later cuts."""

import math
from types import SimpleNamespace

import bpy
from mathutils import Matrix, Quaternion, Vector

from . import fracture


def prepare_piece(obj, matrix, velocity, angular_velocity, start, end, density):
    position, rotation, _scale = matrix.decompose()
    residual = rotation.to_matrix().transposed() @ matrix.to_3x3()
    obj.data.transform(residual.to_4x4())
    low = Vector(tuple(min(v.co[axis] for v in obj.data.vertices) for axis in range(3)))
    high = Vector(tuple(max(v.co[axis] for v in obj.data.vertices) for axis in range(3)))
    center = (low + high) * 0.5
    obj.data.transform(Matrix.Translation(-center))
    position += rotation @ center
    half = [max(0.005, (high[axis] - low[axis]) * 0.5) for axis in range(3)]
    obj["gpu_rigid_start"] = start
    obj["gpu_rigid_end"] = end
    return {
        "position": list(position), "rotation": [rotation.x, rotation.y, rotation.z, rotation.w],
        "velocity": list(velocity), "angular_velocity": list(angular_velocity),
        "half_extents": half, "mass": max(0.0001, density * 8 * math.prod(half)),
        "start": start, "end": end,
    }


def _matrix(state):
    return Matrix.Translation(Vector(state[:3])) @ Quaternion(
        (state[6], state[3], state[4], state[5])).to_matrix().to_4x4()


def _colliders(context, settings, sample_meshes, data):
    temporary = bpy.data.collections.new("GPU Rigid Collider Sampling")
    try:
        if settings.ground:
            temporary.objects.link(settings.ground)
        snapshots = [[] for _ in range(settings.end_frame - settings.start_frame + 1)]
        for collection_id, collection in enumerate((settings.obstacles, settings.hits, temporary)):
            if collection is None or not collection.all_objects:
                continue
            sampled, _hits = sample_meshes(context, SimpleNamespace(
                obstacles=collection, hits=None, start_frame=settings.start_frame, end_frame=settings.end_frame))
            for frame, meshes in zip(snapshots, sampled):
                seen = {mesh["object"] for mesh in frame}
                frame.extend(dict(mesh, collection=collection_id) for mesh in meshes if mesh["object"] not in seen)
        for frame, meshes in enumerate(snapshots):
            previous = snapshots[max(0, frame - 1)]
            if len(meshes) != len(previous):
                raise ValueError("Rigid colliders must have stable mesh topology")
            for mesh, earlier in zip(meshes, previous):
                if mesh["topology"] != earlier["topology"]:
                    raise ValueError("Rigid colliders must have stable triangle topology")
                mesh["previous"] = earlier["triangles"]
        excluded = data.get("_ground_source_names", set())
        extra = data.get("_ground_colliders", [[] for _ in snapshots])
        for frame, meshes in enumerate(snapshots):
            snapshots[frame] = [mesh for mesh in meshes if mesh["object"] not in excluded] + extra[frame]
        return snapshots if any(snapshots) else []
    finally:
        bpy.data.collections.remove(temporary)


def simulate(context, settings, payload, data, debris, objects, private_data,
             engine_path, engine_json, sample_meshes):
    if not debris:
        return
    records = [(obj, matrices, group) for group in debris for obj, matrices in group[2]]
    specs = data["_rigid_specs"]
    bodies = [specs[obj.name] for obj, _matrices, _group in records]
    depth = {obj.name: 1 for obj, _matrices, _group in records}
    rigid_input = {
        "frames": payload["frames"], "dt": payload["dt"], "gravity": settings.gravity,
        "substeps": settings.rigid_substeps, "iterations": settings.rigid_iterations,
        "restitution": settings.rigid_restitution, "friction": settings.rigid_friction,
        "floor": None if settings.ground else settings.rigid_floor,
        "bodies": bodies, "colliders": _colliders(context, settings, sample_meshes, data),
        "explosions": payload["explosions"],
    }

    def run():
        if len(bodies) > settings.rigid_piece_limit or len(bodies) * payload["frames"] > 4_000_000:
            raise ValueError("Rigid solver limit exceeded: reduce pieces or frames (4,000,000 body-frames)")
        output = engine_json(engine_path, rigid_input, "--rigid")
        frames = output.get("frames")
        if (not isinstance(frames, list) or len(frames) != payload["frames"]
                or any(len(frame) != len(bodies) for frame in frames)
                or any(len(state) != 13 or not all(math.isfinite(v) for v in state)
                       or not 0.99 <= sum(v * v for v in state[3:7]) <= 1.01
                       for frame in frames for state in frame)):
            raise RuntimeError("Rust rigid solver returned invalid transforms or velocities")
        if not isinstance(output.get("adapter"), str) or not output["adapter"]:
            raise RuntimeError("Rust rigid solver did not report its GPU adapter")
        data["_rigid_adapter"] = output["adapter"]
        return frames

    frames = run()
    for blast_index, blast in sorted(enumerate(payload["explosions"]), key=lambda item: item[1]["frame"]):
        birth = blast["frame"]
        if not blast.get("repeat_fracture") or birth == 0:
            continue
        changed = False
        for body_index in range(len(records)):
            obj, _matrices, group = records[body_index]
            body = bodies[body_index]
            if (not body["start"] < birth < body["end"] or depth[obj.name] >= settings.rigid_fracture_depth
                    or obj.data.get("gpu_fracture_whole")):
                continue
            state = frames[birth - 1][body_index]
            if math.hypot(state[0] - blast["position"][0], state[1] - blast["position"][1]) > blast["radius"]:
                continue
            source = bpy.data.collections.new("GPU Rigid Refracture Source")
            holder = bpy.data.objects.new("GPU Rigid Refracture Mesh", obj.data)
            source.objects.link(holder)
            context.scene.collection.children.link(source)
            try:
                context.view_layer.update()
                pieces = fracture.fracture_collection(source, context.evaluated_depsgraph_get(),
                                                     blast["piece_count"], settings.seed + body_index + blast_index * 16384)
            finally:
                bpy.data.objects.remove(holder, do_unlink=True)
                bpy.data.collections.remove(source)
            private_data.extend(piece.mesh for piece in pieces)
            if len(bodies) + len(pieces) > settings.rigid_piece_limit:
                raise ValueError("Repeated fracture exceeded Rigid Piece Limit; reduce cuts or fracture depth")
            body["end"] = birth
            obj["gpu_rigid_end"] = birth
            parent_matrix = _matrix(state)
            parent_velocity = Vector(state[7:10])
            parent_angular = Vector(state[10:13])
            collection = obj.users_collection[0]
            child_specs = []
            for piece_index, piece in enumerate(pieces):
                child = bpy.data.objects.new(f"{obj.name} Cut {birth}.{piece_index + 1}", piece.mesh)
                objects.append(child)
                collection.objects.link(child)
                child.rotation_mode = "XYZ"
                if obj.get("gpu_ground_dynamic"):
                    child["gpu_ground_dynamic"] = True
                    child["gpu_ground_source"] = obj["gpu_ground_source"]
                token = obj.get("gpu_crowd_preview_id")
                if token:
                    child["gpu_crowd_preview_id"] = token
                    child.data["gpu_crowd_preview_id"] = token
                initial = parent_matrix @ piece.matrix
                offset = initial.translation - parent_matrix.translation
                spec = prepare_piece(child, initial, parent_velocity + parent_angular.cross(offset),
                                     parent_angular, birth, payload["frames"], settings.rigid_density)
                specs[child.name] = spec
                bodies.append(spec)
                child_specs.append(spec)
                matrices = []
                records.append((child, matrices, group))
                group[2].append((child, matrices))
                depth[child.name] = depth[obj.name] + 1
            total_mass = sum(spec["mass"] for spec in child_specs)
            for spec in child_specs:
                spec["mass"] *= body["mass"] / total_mass
            changed = True
        if changed:
            frames = run()
    for body_index, (_obj, matrices, _group) in enumerate(records):
        matrices[:] = [_matrix(frame[body_index]) for frame in frames]
