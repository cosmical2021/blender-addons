bl_info = {
    "name": "Rust GPU Crowd",
    "author": "Copilot",
    "version": (0, 15, 1),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar > GPU Crowd",
    "description": "Bake Rust GPU crowds and explodable ground debris",
    "category": "Animation",
}

import json
import math
import os
import subprocess
import tempfile
import uuid
import random
import hashlib
from array import array

import bpy
import bmesh
from bpy.app.handlers import persistent
from bpy.props import BoolProperty, CollectionProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty, StringProperty
from bpy_extras import view3d_utils
from mathutils import Euler, Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import interpolate_bezier
from . import fracture
from . import rigid
from . import ground


_PREVIEWS = {}
_MESH_GEOMETRY_LIMIT = 1_000_000


def _curve_poll(_self, obj):
    return obj.type == "CURVE"


def _mesh_poll(_self, obj):
    return obj.type == "MESH"


def _create_painted_path(scene, points, cyclic):
    curve = bpy.data.curves.new("GPU Crowd Painted Path", "CURVE")
    try:
        curve.dimensions = "3D"
        spline = curve.splines.new("POLY")
        spline.points.add(len(points) - 1)
        for control, point in zip(spline.points, points):
            control.co = (*point, 1.0)
        spline.use_cyclic_u = cyclic
        obj = bpy.data.objects.new("GPU Crowd Painted Path", curve)
        try:
            scene.collection.objects.link(obj)
        except Exception:
            bpy.data.objects.remove(obj, do_unlink=True)
            raise
        return obj
    except Exception:
        bpy.data.curves.remove(curve)
        raise


def _path_group(settings, index):
    if index == -1:
        return settings
    if index < 0 or index >= len(settings.groups):
        raise ValueError("Crowd group does not exist")
    return settings.groups[index]


def _commit_painted_paths(scene, group, strokes, cyclic, multiple):
    if not strokes or (not multiple and len(strokes) != 1):
        raise ValueError("Paint at least one path")
    for points in strokes:
        if len(points) < (3 if cyclic else 2) or len(points) > 128:
            raise ValueError("Paint 2-128 points per path (at least 3 for a loop)")
        pairs = list(zip(points, points[1:]))
        if cyclic:
            pairs.append((points[-1], points[0]))
        if any((a.xy - b.xy).length < 0.0001 for a, b in pairs):
            raise ValueError("Painted path segments must have distinct XY positions")
    additions = len(strokes) - int(group.path is None) if multiple else 0
    if len(group.extra_paths) + additions > 31:
        raise ValueError("A group can contain at most 31 additional paths")
    previous_path = group.path
    previous_count = len(group.extra_paths)
    created = []
    try:
        for points in strokes:
            obj = _create_painted_path(scene, points, cyclic)
            created.append(obj)
            if not multiple or group.path is None:
                group.path = obj
            else:
                group.extra_paths.add().object = obj
    except Exception:
        group.path = previous_path
        while len(group.extra_paths) > previous_count:
            group.extra_paths.remove(len(group.extra_paths) - 1)
        for obj in created:
            curve = obj.data
            bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.curves.remove(curve)
        raise
    return created


def _path_points(obj):
    splines = obj.data.splines
    if len(splines) != 1:
        raise ValueError("The path must contain exactly one Poly or Bezier spline")
    spline = splines[0]
    points = []
    if spline.type == "POLY":
        points = [obj.matrix_world @ Vector(p.co[:3]) for p in spline.points]
    elif spline.type == "BEZIER":
        controls = spline.bezier_points
        count = len(controls)
        segments = count if spline.use_cyclic_u else count - 1
        steps = max(1, obj.data.resolution_u)
        for i in range(segments):
            a, b = controls[i], controls[(i + 1) % count]
            samples = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co, steps + 1)
            points.extend(obj.matrix_world @ point for point in samples[:-1])
        if not spline.use_cyclic_u and count:
            points.append(obj.matrix_world @ controls[-1].co)
    else:
        raise ValueError("Only Poly and Bezier paths are supported")
    if len(points) < 2 or len(points) > 128:
        raise ValueError("The sampled path must contain 2 to 128 points; reduce curve resolution if needed")
    pairs = list(zip(points, points[1:]))
    if spline.use_cyclic_u:
        pairs.append((points[-1], points[0]))
    if any((a.xy - b.xy).length < 0.0001 for a, b in pairs):
        raise ValueError("Path segments must have distinct XY positions")
    return points, spline.use_cyclic_u


def _engine_path(settings):
    if settings.engine:
        return bpy.path.abspath(settings.engine)
    here = os.path.dirname(os.path.abspath(__file__))
    name = "crowd-gpu-engine.exe" if os.name == "nt" else "crowd-gpu-engine"
    packaged = os.path.join(here, name)
    if os.path.isfile(packaged):
        return packaged
    return os.path.join(os.path.dirname(here), "target", "release", name)


def _ground_surface(obj, depsgraph):
    if obj is None:
        return None
    evaluated = obj.evaluated_get(depsgraph)
    bvh = BVHTree.FromObject(evaluated, depsgraph)
    matrix = evaluated.matrix_world.copy()
    inverse = matrix.inverted()
    normal_matrix = inverse.transposed().to_3x3()
    orientation = -1.0 if matrix.to_3x3().determinant() < 0 else 1.0
    highest = max((matrix @ Vector(corner)).z for corner in evaluated.bound_box) + 10.0
    lowest = min((matrix @ Vector(corner)).z for corner in evaluated.bound_box) - 10.0

    def sample(x, y):
        start = inverse @ Vector((x, y, highest))
        end = inverse @ Vector((x, y, lowest))
        delta = end - start
        hit, normal, _face, _distance = bvh.ray_cast(start, delta.normalized(), delta.length)
        if hit is None:
            return None
        return matrix @ hit, (normal_matrix @ normal).normalized() * orientation

    return sample


def _ground_sampler(obj, depsgraph):
    surface = _ground_surface(obj, depsgraph)
    if surface is None:
        return None

    def sample(x, y):
        result = surface(x, y)
        if result is None:
            raise ValueError("A simulated unit left the Ground mesh; enlarge the ground or change the path")
        return result[0].z

    return sample


def _formation_slots(settings):
    count, spacing = settings.count, settings.spacing
    if settings.formation == "CUSTOM":
        obj = settings.formation_mesh
        if obj is None or not obj.data.vertices:
            raise ValueError("Mesh Vertices formation requires a nonempty Formation Mesh")
        shape = [(vertex.co.x * obj.scale.x * spacing, vertex.co.y * obj.scale.y * spacing)
                 for vertex in obj.data.vertices]
        depth = max(y for _, y in shape) - min(y for _, y in shape) + spacing
        return [(shape[i % len(shape)][0], shape[i % len(shape)][1] - (i // len(shape)) * depth)
                for i in range(count)]
    if settings.formation == "RING":
        radius = max(spacing, count * spacing / (2 * math.pi))
        return [(math.cos(i * math.tau / count) * radius,
                 math.sin(i * math.tau / count) * radius - radius) for i in range(count)]
    if settings.formation == "WEDGE":
        return [(0 if i == 0 else ((i + 1) // 2) * spacing * (-1 if i % 2 else 1),
                 -((i + 1) // 2) * spacing) for i in range(count)]
    columns = 1 if settings.formation == "LINE" else min(settings.columns, count)
    return [((i % columns - (columns - 1) / 2.0) * spacing, -(i // columns) * spacing)
            for i in range(count)]


def _input(settings, scene, depsgraph):
    if settings.source is None:
        raise ValueError("Choose a Unit Collection")
    if settings.path is None:
        raise ValueError("Choose a Path curve")
    if settings.end_frame < settings.start_frame:
        raise ValueError("End Frame must be at least Start Frame")
    groups = [settings] + list(settings.groups)
    if len(groups) > 32:
        raise ValueError("A crowd can contain at most 32 groups")
    total = sum(group.count for group in groups)
    frames = settings.end_frame - settings.start_frame + 1
    if total > 2000 or frames > 2000 or frames * total > 1_000_000:
        raise ValueError("Limit: 2000 total agents, 2000 frames and 1,000,000 agent-frames")
    agents = []
    info = []
    routes = []
    switch_groups = []
    for group_index, group in enumerate(groups):
        if group.source is None or group.path is None:
            raise ValueError(f"Group {group_index + 1} needs a Unit Collection and a Path")
        points, cyclic = _path_points(group.path)
        start = points[0]
        direction = (points[1].xy - start.xy).normalized()
        right = Vector((direction.y, -direction.x))
        heading = math.atan2(direction.y, direction.x) - math.pi / 2.0
        route_index = len(routes)
        routes.append({"points": [[p.x, p.y] for p in points], "cyclic": cyclic})
        switch_index = None
        if group.switch_paths:
            if not settings.grid_routing:
                raise ValueError("Nearby Path Switching requires Grid Routing")
            candidates = [route_index]
            seen = {group.path}
            for entry in group.extra_paths:
                if entry.object is None:
                    raise ValueError(f"Group {group_index + 1} has an empty extra path")
                if entry.object in seen:
                    continue
                seen.add(entry.object)
                extra_points, extra_cyclic = _path_points(entry.object)
                candidates.append(len(routes))
                routes.append({"points": [[p.x, p.y] for p in extra_points], "cyclic": extra_cyclic})
            if len(candidates) < 2:
                raise ValueError(f"Group {group_index + 1} needs at least two distinct paths for switching")
            switch_index = len(switch_groups)
            switch_groups.append({
                "routes": candidates, "nearest_paths": group.nearest_paths, "radius": group.path_radius,
                "interval_frames": max(1, round(group.switch_interval * scene.render.fps / scene.render.fps_base)),
            })
        for lateral, depth in _formation_slots(group):
            p = start.xy + right * lateral + direction * depth
            agent = {"position": [p.x, p.y], "lateral": lateral, "route": route_index, "ground": start.z}
            if switch_index is not None:
                agent["switch_group"] = switch_index
            agents.append(agent)
            info.append((group.source, start.z, heading))
    if len(routes) > 128 or sum(len(route["points"]) for route in routes) > 1024:
        raise ValueError("All groups are limited to 128 paths and 1024 sampled points")
    def field(obj, radius, strength, power):
        if obj is None:
            return None
        position = obj.evaluated_get(depsgraph).matrix_world.translation
        return {"position": [position.x, position.y], "radius": radius,
                "strength": strength, "power": power}
    return {
        "points": routes[0]["points"],
        "routes": routes[1:],
        "switch_groups": switch_groups,
        "agents": agents,
        "frames": frames,
        "dt": scene.render.fps_base / scene.render.fps,
        "speed": settings.speed,
        "acceleration": settings.acceleration,
        "radius": settings.radius,
        "separation": settings.separation,
        "cohesion": settings.cohesion,
        "alignment": settings.alignment,
        "neighbor_radius": settings.neighbor_radius,
        "grid_routing": settings.grid_routing,
        "grid_cell": settings.grid_cell,
        "grid_margin": settings.grid_margin,
        "grid_limit": settings.grid_limit,
        "slope_cost": settings.slope_cost,
        "slope_slow": settings.slope_slow,
        "attractor": field(settings.attractor, settings.attract_radius,
                           settings.attract_strength, settings.attract_power),
        "repeller": field(settings.repeller, settings.repel_radius,
                          settings.repel_strength, settings.repel_power),
        "cyclic": routes[0]["cyclic"],
    }, info


def _volume_frames(context, settings):
    groups = []
    for label, collection in (("Obstacle", settings.obstacles), ("Hit", settings.hits)):
        meshes = [] if collection is None else [obj for obj in collection.all_objects if obj.type == "MESH"]
        if collection is not None and not meshes:
            raise ValueError(f"The {label.lower()} collection contains no mesh objects")
        if len(meshes) > 128:
            raise ValueError(f"The {label.lower()} collection is limited to 128 mesh objects")
        groups.append(meshes)
    blasts = []
    if settings.blast_object is not None:
        blasts.append((settings.blast_object, settings.blast_frame, settings.blast_radius,
                       settings.blast_strength, settings.blast_speed, settings.blast_upward,
                       settings.blast_falloff, settings.fracture_units, settings.fracture_count,
                       settings.fracture_scatter, settings.fracture_spin, settings.repeat_fracture,
                       settings.explode_ground, settings.fracture_ground))
    for blast in settings.blasts:
        if blast.center is None:
            raise ValueError("Each additional explosion needs an Explosion Center")
        blasts.append((blast.center, blast.frame, blast.radius, blast.strength,
                       blast.speed, blast.upward, blast.falloff, blast.fracture_units,
                       blast.fracture_count, blast.fracture_scatter, blast.fracture_spin, blast.repeat_fracture,
                       blast.explode_ground, blast.fracture_ground))
    if len(blasts) > 128:
        raise ValueError("A crowd can contain at most 128 explosions")
    if any(not settings.start_frame <= blast[1] <= settings.end_frame for blast in blasts):
        raise ValueError("Explosion frames must be inside the bake range")
    independent = settings.independent_animation
    states = list(settings.custom_states) if independent else []
    if len(states) > 32:
        raise ValueError("At most 32 custom animation states are supported")
    state_sources = []
    for state in states:
        sources = list(state.trigger_collection.all_objects) if state.trigger_collection else []
        if state.trigger_object is not None and state.trigger_object not in sources:
            sources.append(state.trigger_object)
        if len(sources) > 128:
            raise ValueError("A state trigger collection is limited to 128 objects")
        state_sources.append(sources)
    if sum(map(len, state_sources)) * (settings.end_frame - settings.start_frame + 1) > 1_000_000:
        raise ValueError("State triggers are limited to 1,000,000 object-frames")
    if (not any(groups) and settings.look_target is None and not blasts
            and settings.scatter is None and not independent):
        return [], [], [], [], [], []
    scene = context.scene
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    frames = ([], [])
    targets = []
    explosions = []
    scatter = []
    state_frames = []
    try:
        for frame in range(settings.start_frame, settings.end_frame + 1):
            scene.frame_set(frame)
            depsgraph = context.evaluated_depsgraph_get()
            if independent:
                override = settings.state_override
                if override > len(states):
                    raise ValueError("Animation Override Slot is outside the custom state list")
                triggers = []
                for index, (state, sources) in enumerate(zip(states, state_sources)):
                    for source in sources:
                        position = source.evaluated_get(depsgraph).matrix_world.translation
                        triggers.append((index, position.x, position.y, position.z,
                                         state.trigger_distance, state.priority))
                state_frames.append((override, triggers))
            if settings.look_target is not None:
                target = settings.look_target.evaluated_get(depsgraph).matrix_world.translation
                targets.append((target.x, target.y))
            if settings.scatter is not None:
                evaluated = settings.scatter.evaluated_get(depsgraph)
                corners = [evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box]
                scatter.append([min(p.x for p in corners), min(p.y for p in corners),
                                max(p.x for p in corners), max(p.y for p in corners)])
            for (obj, blast_frame, radius, strength, speed, upward, falloff,
                 fracture_units, piece_count, piece_scatter, piece_spin, repeat_fracture,
                 explode_ground, fracture_ground) in blasts:
                if frame == blast_frame:
                    center = obj.evaluated_get(depsgraph).matrix_world.translation
                    explosions.append({
                        "frame": frame - settings.start_frame, "position": [center.x, center.y],
                        "radius": radius, "strength": strength, "speed": speed,
                        "upward": upward, "falloff": falloff,
                        "fracture": fracture_units, "piece_count": piece_count,
                        "piece_scatter": piece_scatter, "piece_spin": piece_spin,
                        "repeat_fracture": repeat_fracture,
                        "explode_ground": explode_ground, "fracture_ground": fracture_ground,
                    })
            for meshes, snapshots in zip(groups, frames):
                if not meshes:
                    continue
                boxes = []
                for obj in meshes:
                    evaluated = obj.evaluated_get(depsgraph)
                    corners = [evaluated.matrix_world @ Vector(corner) for corner in evaluated.bound_box]
                    boxes.append([min(p.x for p in corners), min(p.y for p in corners),
                                  max(p.x for p in corners), max(p.y for p in corners)])
                snapshots.append(boxes)
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    return frames[0], frames[1], targets, explosions, scatter, state_frames


def _mesh_collision_frames(context, settings):
    groups = [settings.obstacles, settings.hits]
    output = ([], [])
    scene = context.scene
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    cache = {}
    try:
        for frame in range(settings.start_frame, settings.end_frame + 1):
            scene.frame_set(frame)
            depsgraph = context.evaluated_depsgraph_get()
            for collection, snapshots in zip(groups, output):
                if collection is None:
                    continue
                meshes = []
                triangle_count = 0
                vertex_count = 0
                for obj in collection.all_objects:
                    if obj.instance_type == "COLLECTION":
                        raise ValueError("Mesh collisions do not support nested collection instances; make them real")
                    if obj.type != "MESH":
                        continue
                    evaluated = obj.evaluated_get(depsgraph)
                    mesh = evaluated.to_mesh()
                    try:
                        mesh.calc_loop_triangles()
                        vertex_count += len(mesh.vertices)
                        triangle_count += len(mesh.loop_triangles)
                        if vertex_count > _MESH_GEOMETRY_LIMIT or triangle_count > _MESH_GEOMETRY_LIMIT:
                            raise ValueError(
                                f"Mesh collisions allow at most 1,000,000 vertices and 1,000,000 triangles "
                                f"per collection per frame; '{collection.name}' at frame {frame} has "
                                f"{vertex_count:,} vertices and {triangle_count:,} triangles")
                        if not mesh.loop_triangles:
                            raise ValueError(f"Collision mesh {obj.name} has no triangles")
                        coordinates = array("f", [0.0]) * (len(mesh.vertices) * 3)
                        topology = array("i", [0]) * (len(mesh.loop_triangles) * 3)
                        edges = array("i", [0]) * (len(mesh.edges) * 2)
                        mesh.vertices.foreach_get("co", coordinates)
                        mesh.loop_triangles.foreach_get("vertices", topology)
                        mesh.edges.foreach_get("vertices", edges)
                        signature = (
                            tuple(tuple(row) for row in evaluated.matrix_world),
                            hashlib.sha256(coordinates).digest(), hashlib.sha256(topology).digest(),
                            hashlib.sha256(edges).digest())
                        earlier = cache.get(obj)
                        if earlier is not None and earlier[0] == signature:
                            meshes.append(earlier[1])
                            continue
                        bm = bmesh.new()
                        try:
                            bm.from_mesh(mesh)
                            closed = bool(bm.faces) and all(edge.is_manifold for edge in bm.edges)
                            if closed:
                                bmesh.ops.recalc_face_normals(bm, faces=list(bm.faces))
                                bm.to_mesh(mesh)
                        finally:
                            bm.free()
                        mesh.calc_loop_triangles()
                        vertices = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
                        triangles = [[list(vertices[index]) for index in triangle.vertices]
                                     for triangle in mesh.loop_triangles]
                        snapshot = {"triangles": triangles, "closed": closed, "vertex_count": len(mesh.vertices),
                                    "object": obj.name_full,
                                    "topology": [list(triangle.vertices) for triangle in mesh.loop_triangles]}
                        cache[obj] = signature, snapshot
                        meshes.append(snapshot)
                    finally:
                        evaluated.to_mesh_clear()
                if not meshes or len(meshes) > 128:
                    raise ValueError("Mesh collisions require 1-128 mesh objects per collection")
                snapshots.append(meshes)
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    return output


def _engine_json(engine, payload, mode=None):
    if not os.path.isfile(engine):
        raise ValueError("Rust engine not found. Build it or set Engine Executable in the panel")
    payload = payload.copy()
    for key in ("mesh_obstacles", "mesh_hits", "colliders"):
        snapshots = payload.get(key)
        if not snapshots:
            continue
        first = snapshots[0]
        if all(len(frame) == len(first) and all(
                mesh["triangles"] is original["triangles"]
                and mesh.get("previous") is original.get("previous")
                and mesh.get("collection", 0) == original.get("collection", 0)
                and mesh.get("closed", False) == original.get("closed", False)
                and mesh.get("vertex_count", 0) == original.get("vertex_count", 0)
                for mesh, original in zip(frame, first)) for frame in snapshots):
            snapshots = [first]
        payload[key] = [[{key: value for key, value in mesh.items() if key not in ("topology", "object")}
                         for mesh in frame] for frame in snapshots]
    with tempfile.TemporaryDirectory(prefix="rust_crowd_") as folder:
        input_path = os.path.join(folder, "input.json")
        output_path = os.path.join(folder, "output.json")
        with open(input_path, "w", encoding="utf-8") as file:
            json.dump(payload, file, allow_nan=False)
        command = [engine]
        if mode is not None:
            command.append(mode)
        result = subprocess.run(
            command + [input_path, output_path], capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=600, check=False,
        )
        if result.returncode:
            raise RuntimeError("GPU engine failed: " + (result.stderr.strip() or f"exit code {result.returncode}"))
        with open(output_path, encoding="utf-8") as file:
            data = json.load(file)
    if not isinstance(data, dict):
        raise RuntimeError("GPU engine returned invalid output")
    return data


def _simulate(engine, payload):
    data = _engine_json(engine, payload)
    frames = data.get("frames")
    if (not isinstance(frames, list) or len(frames) != payload["frames"]
            or any(not isinstance(frame, list) or len(frame) != len(payload["agents"]) for frame in frames)
            or any(not isinstance(a, list) or len(a) != 6
                   or any(not isinstance(v, (int, float)) or not math.isfinite(v) for v in a)
                   or a[4] not in (0, 1) or a[5] < 0
                   for frame in frames for a in frame)):
        raise RuntimeError("GPU engine returned invalid frame data")
    return data


def _terrain_grid(engine, payload, settings, depsgraph):
    if not settings.grid_routing or settings.ground is None:
        raise ValueError("Terrain Routing requires Grid Routing and a Ground mesh")
    spec = _engine_json(engine, payload, "--grid-spec")
    origin, cell, width, height = (spec.get(name) for name in ("origin", "cell", "width", "height"))
    if (not isinstance(origin, list) or len(origin) != 2
            or any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in origin)
            or not isinstance(cell, (int, float)) or not math.isfinite(cell) or cell <= 0
            or not isinstance(width, int) or not isinstance(height, int)
            or width < 1 or height < 1 or width * height > settings.grid_limit):
        raise RuntimeError("GPU engine returned an invalid navigation grid")
    surface = _ground_surface(settings.ground, depsgraph)
    weights = []
    heights = []
    for y in range(height):
        world_y = origin[1] + (y + 0.5) * cell
        for x in range(width):
            sample = surface(origin[0] + (x + 0.5) * cell, world_y)
            if sample is None:
                weights.append(-1.0)
                heights.append(0.0)
                continue
            angle = math.acos(max(-1.0, min(1.0, sample[1].z)))
            weights.append(-1.0 if angle > settings.max_slope
                           else (angle / settings.max_slope) ** settings.slope_power)
            heights.append(sample[0].z)
    return {"origin": origin, "cell": cell, "width": width, "height": height,
            "weights": weights, "heights": heights, "max_gradient": math.tan(settings.max_slope)}


def _object_curves(obj):
    if obj.animation_data is None or obj.animation_data.action is None:
        return []
    action = obj.animation_data.action
    if hasattr(action, "fcurves"):
        return action.fcurves
    strip = action.layers[0].strips[0]
    return strip.channelbag(obj.animation_data.action_slot).fcurves


def _set_interpolation(obj, interpolation):
    for curve in _object_curves(obj):
        for key in curve.keyframe_points:
            key.interpolation = interpolation


def _prepare_simulation(context, settings):
    scene = context.scene
    if settings.ground_only:
        frames = settings.end_frame - settings.start_frame + 1
        if not 1 <= frames <= 2000:
            raise ValueError("Ground debris requires 1-2000 frames with End Frame at least Start Frame")
        _obstacles, _hits, _targets, explosions, _scatter, _states = _volume_frames(context, settings)
        if not any(blast.get("explode_ground") for blast in explosions):
            raise ValueError("Ground Debris Only requires an explosion with Explode Ground Pieces enabled")
        payload = {"frames": frames, "dt": scene.render.fps_base / scene.render.fps,
                   "agents": [], "explosions": explosions}
        return payload, [], {"frames": [[] for _ in range(frames)], "fractures": []}, None, None, [], []
    if settings.independent_animation and settings.run_speed <= settings.idle_speed:
        raise ValueError("Run Above Speed must exceed Idle Below Speed")
    payload, agent_info = _input(settings, scene, context.evaluated_depsgraph_get())
    (payload["obstacles"], payload["hits"], targets, payload["explosions"],
     payload["scatter"], state_frames) = _volume_frames(context, settings)
    payload["gravity"] = settings.gravity
    payload["scatter_probability"] = settings.scatter_probability / 100.0
    payload["seed"] = settings.seed
    if settings.mesh_collision:
        if settings.ground is not None and not settings.grid_terrain:
            raise ValueError("Mesh collisions with Ground require Grid Routing and Terrain Routing")
        payload["mesh_obstacles"], payload["mesh_hits"] = _mesh_collision_frames(context, settings)
        payload["obstacles"] = []
        payload["hits"] = []
        payload["body_height"] = settings.body_height
        if settings.ground is not None:
            ground = _ground_sampler(settings.ground, context.evaluated_depsgraph_get())
            for agent in payload["agents"]:
                agent["ground"] = ground(*agent["position"])
    engine = _engine_path(settings)
    if settings.grid_terrain:
        payload["terrain"] = _terrain_grid(engine, payload, settings, context.evaluated_depsgraph_get())
    data = _simulate(engine, payload)
    requested_pieces = sum(payload["explosions"][event[1]]["piece_count"]
                           for event in data.get("fractures", []) if event is not None)
    if requested_pieces > settings.rigid_piece_limit or requested_pieces * payload["frames"] > 4_000_000:
        raise ValueError("Fracture exceeds Rigid Piece Limit or 4,000,000 body-frames")
    surface = _ground_surface(settings.ground, context.evaluated_depsgraph_get())
    heights = None
    normals = None
    if surface:
        heights = []
        normals = [] if settings.terrain_align else None
        for frame_index, frame in enumerate(data["frames"]):
            frame_heights = []
            frame_normals = []
            for agent_index, agent in enumerate(frame):
                event = data.get("fractures", [None] * len(agent_info))[agent_index]
                ground_agent = (data["frames"][max(0, event[0] - 1)][agent_index]
                                if event is not None and frame_index >= event[0] else agent)
                sample = surface(ground_agent[0], ground_agent[1])
                if sample is None:
                    raise ValueError("A simulated unit left the Ground mesh; enlarge the ground or change the path")
                frame_heights.append(sample[0].z)
                if normals is not None:
                    frame_normals.append(sample[1])
            heights.append(frame_heights)
            if normals is not None:
                normals.append(frame_normals)
    return payload, agent_info, data, heights, normals, targets, state_frames


def _create_agent(collection, objects, private_data, index, base_source, settings, preview_id=None):
    obj = bpy.data.objects.new(f"GPU Crowd {index + 1:04d}", None)
    objects.append(obj)
    collection.objects.link(obj)
    if preview_id is not None:
        obj["gpu_crowd_preview_id"] = preview_id
    if settings.independent_animation:
        visuals = {}
        for state, source in (
                ("WALK", base_source), ("IDLE", settings.idle_source or base_source),
                ("RUN", settings.run_source or base_source), ("DEAD", settings.dead_source or base_source)):
            action = getattr(settings, state.lower() + "_action")
            target = getattr(settings, state.lower() + "_target")
            slot = getattr(settings, state.lower() + "_slot")
            visuals[state] = _private_visual(
                collection, objects, private_data, obj, source, action, target, settings, preview_id,
                loop=state != "DEAD", slot_identifier=slot)
        for state_index, state in enumerate(settings.custom_states):
            visuals[f"CUSTOM:{state_index}"] = _private_visual(
                collection, objects, private_data, obj, state.collection or base_source,
                state.action, state.action_target, settings, preview_id,
                rate=state.rate, loop=state.loop, slot_identifier=state.action_slot)
        obj.scale = (settings.scale,) * 3
        obj.rotation_mode = "XYZ"
        return obj, visuals
    visual_sources = (base_source, settings.idle_source, settings.run_source, settings.dead_source)
    visuals = {}
    if any(visual_sources[1:]):
        for source in visual_sources:
            if source is not None and source not in visuals:
                visual = bpy.data.objects.new(f"GPU Crowd {index + 1:04d} {source.name}", None)
                objects.append(visual)
                collection.objects.link(visual)
                if preview_id is not None:
                    visual["gpu_crowd_preview_id"] = preview_id
                visual.parent = obj
                visual.instance_type = "COLLECTION"
                visual.instance_collection = source
                visuals[source] = visual
    else:
        obj.instance_type = "COLLECTION"
        obj.instance_collection = base_source
    obj.scale = (settings.scale,) * 3
    obj.rotation_mode = "XYZ"
    return obj, visuals


def _action_slot(action, target, identifier):
    slots = [slot for slot in action.slots if slot.target_id_type == "OBJECT"]
    if identifier:
        slots = [slot for slot in slots if slot.identifier == identifier]
    elif len(slots) > 1:
        slots = [slot for slot in slots if slot.name_display == target.name]
    if len(slots) != 1:
        raise ValueError(f"Action '{action.name}' needs one matching OBJECT slot for '{target.name}'")
    slot = slots[0]
    _validate_action(action, slot, target)
    return slot


def _validate_action(action, slot, target):
    curves = [curve for layer in action.layers for strip in layer.strips
              if (bag := strip.channelbag(slot)) is not None for curve in bag.fcurves]
    if not curves:
        raise ValueError(f"Action '{action.name}' has no channels for '{target.name}'")
    for curve in curves:
        if curve.data_path in {"hide_render", "hide_viewport"}:
            raise ValueError(f"Action '{action.name}' must not animate object visibility")
        try:
            value = target.path_resolve(curve.data_path)
        except (ValueError, AttributeError) as error:
            raise ValueError(f"Action '{action.name}' has an invalid channel on '{target.name}'") from error
        if hasattr(value, "__len__") and curve.array_index >= len(value):
            raise ValueError(f"Action '{action.name}' has an invalid channel index on '{target.name}'")
    return curves


def _private_visual(collection, objects, private_data, parent, source, override, target, settings, preview_id,
                    rate=1.0, loop=True, slot_identifier=""):
    originals = list(source.all_objects)
    if not originals:
        raise ValueError(f"Animation collection '{source.name}' has no objects")
    if override is not None:
        if target is None:
            rigs = [item for item in originals if item.type == "ARMATURE"]
            target = rigs[0] if len(rigs) == 1 else originals[0] if len(originals) == 1 else None
        if target not in originals:
            raise ValueError(f"Choose an Action Target inside '{source.name}'")
        override_slot = _action_slot(override, target, slot_identifier)
    else:
        override_slot = None
    for original in originals:
        if original.parent is not None and original.parent not in originals:
            raise ValueError(f"Include the parent of '{original.name}' in its animation collection")
        if original.instance_type == "COLLECTION" and original.instance_collection is not None:
            raise ValueError("Independent animation does not support nested collection instances")
        animation = original.animation_data
        if animation and (animation.nla_tracks or animation.drivers):
            raise ValueError(f"'{original.name}': bake NLA and drivers to an active Action first")
        data_animation = getattr(original.data, "animation_data", None)
        if data_animation and (data_animation.action or data_animation.nla_tracks or data_animation.drivers):
            raise ValueError(f"'{original.name}': animated object data is not supported by independent animation")
        if original.type == "MESH" and original.data.shape_keys:
            animation = original.data.shape_keys.animation_data
            if animation and (animation.nla_tracks or animation.drivers):
                raise ValueError(f"'{original.name}': bake shape-key NLA and drivers to an active Action first")

    def link(item):
        objects.append(item)
        collection.objects.link(item)
        if preview_id is not None:
            item["gpu_crowd_preview_id"] = preview_id
        return item

    root = link(bpy.data.objects.new(f"{parent.name} {source.name}", None))
    root.parent = parent
    root.location = -source.instance_offset
    copies = {original: link(original.copy()) for original in originals}
    for original, copy in copies.items():
        if original.type == "MESH" and original.data.shape_keys:
            animation = original.data.shape_keys.animation_data
            if animation and animation.action:
                data = original.data.copy()
                data.use_fake_user = False
                private_data.append(data)
                if preview_id is not None:
                    data["gpu_crowd_preview_id"] = preview_id
                copy.data = data
    clocks = []

    def clock(original, copy, action, slot):
        copy.animation_data_clear()
        if action is None:
            return
        if slot is None:
            raise ValueError(f"'{original.name}': its Action needs an assigned slot")
        curves = _validate_action(action, slot, original)
        if action.use_frame_range:
            start, end = action.frame_range
        else:
            ranges = [curve.range() for curve in curves]
            start = min(value[0] for value in ranges)
            end = max(value[1] for value in ranges)
        if end <= start:
            end = start + 1.0
        animation = copy.animation_data_create()
        track = animation.nla_tracks.new()
        track.name = "Crowd Action"
        strip = track.strips.new("Crowd Action", settings.start_frame, action)
        strip.action_slot = slot
        strip.action_frame_start = min(start, strip.action_frame_start)
        strip.action_frame_end = end
        strip.action_frame_start = start
        strip.frame_end = max(settings.end_frame + 1, settings.start_frame + 1)
        strip.use_animated_time = True
        strip.use_animated_time_cyclic = loop
        strip.extrapolation = "HOLD"
        clocks.append((copy, strip))

    for original, copy in copies.items():
        copy.parent = copies.get(original.parent, root)
        if original.parent is None:
            copy.matrix_parent_inverse = Matrix.Identity(4)
        owners = list(copy.modifiers) + list(copy.constraints)
        if copy.pose:
            owners.extend(constraint for bone in copy.pose.bones for constraint in bone.constraints)
        for owner in owners:
            for prop in owner.bl_rna.properties:
                if prop.type == "POINTER" and not prop.is_readonly:
                    value = getattr(owner, prop.identifier)
                    if isinstance(value, bpy.types.ID) and value in copies:
                        setattr(owner, prop.identifier, copies[value])
        animation = original.animation_data
        action = override if original == target and override else animation.action if animation else None
        slot = override_slot if original == target and override else animation.action_slot if animation else None
        clock(original, copy, action, slot)
        if copy.data != original.data and original.type == "MESH":
            source_keys = original.data.shape_keys
            key_animation = source_keys.animation_data
            clock(source_keys, copy.data.shape_keys, key_animation.action, key_animation.action_slot)
    return [root, *copies.values()], clocks, rate, loop


def _animation_phase(settings, index):
    value = (((index + 1) * 747796405 + settings.seed * 2891336453) & 0xFFFFFFFF) / 4294967296.0
    return value * settings.animation_phase


def _remove_private_data(data_blocks):
    for data in data_blocks:
        if data.users == 0:
            bpy.data.meshes.remove(data)


def _private_state(visuals, state, elapsed, phase, frame=None, changed=True):
    for name, (items, clocks, rate, loop) in visuals.items():
        active = name == state
        if changed or frame is None:
            for item in items:
                item.hide_viewport = item.hide_render = not active
                if frame is not None:
                    item.keyframe_insert(data_path="hide_viewport", frame=frame)
                    item.keyframe_insert(data_path="hide_render", frame=frame)
        if not active:
            continue
        for owner, strip in clocks:
            start, end = strip.action_frame_start, strip.action_frame_end
            length = end - start
            if not loop:
                offset = min(length, elapsed * rate)
            elif length > 0:
                offset = elapsed * rate + phase * length
            else:
                offset = 0.0
            strip.strip_time = start + offset
            if frame is not None:
                strip.keyframe_insert(data_path="strip_time", frame=frame)
            else:
                owner.update_tag(refresh={"TIME"})


def _agent_poses(settings, payload, data, heights, normals, targets, state_frames, index, agent_info):
    base_source, plane_z, initial_heading = agent_info
    heading = initial_heading
    travel_heading = initial_heading
    death_frame = None
    previous_rotation = None
    previous_state = None
    state_start = 0
    for frame_index, frame in enumerate(data["frames"]):
        x, y, vx, vy, dead, height = frame[index]
        if vx * vx + vy * vy > 1e-8:
            angle = math.atan2(vy, vx) - math.pi / 2.0
            travel_heading += (angle - travel_heading + math.pi) % (2.0 * math.pi) - math.pi
        if not dead:
            desired_heading = travel_heading
            if targets:
                dx, dy = targets[frame_index][0] - x, targets[frame_index][1] - y
                distance = math.hypot(dx, dy)
                if 1e-8 < distance < settings.look_distance:
                    angle = math.atan2(dy, dx) - math.pi / 2.0
                    difference = (angle - travel_heading + math.pi) % (2.0 * math.pi) - math.pi
                    weight = settings.look_strength * (1.0 - distance / settings.look_distance) ** settings.look_falloff
                    desired_heading += difference * weight
                difference = (desired_heading - heading + math.pi) % (2.0 * math.pi) - math.pi
                turn = settings.look_turn_speed * payload["dt"]
                heading += max(-turn, min(turn, difference))
            else:
                heading = travel_heading
        if dead and death_frame is None:
            death_frame = frame_index
        pitch = 0.0
        if death_frame is not None and settings.dead_source is None and not (
                settings.independent_animation and settings.dead_action):
            fraction = 1.0 if settings.fall_frames == 0 else min(
                1.0, (frame_index - death_frame) / settings.fall_frames)
            pitch = fraction * math.pi / 2.0
        hop = 0.0
        if not dead and vx * vx + vy * vy > 1e-8:
            phase = (frame_index * payload["dt"] * settings.hop_rate + index * 0.61803398875) % 1.0
            hop = math.sin(math.pi * phase) * settings.hop_height
        speed = math.hypot(vx, vy)
        if dead:
            state = "DEAD"
            current_visual = settings.dead_source or base_source
        elif speed < settings.idle_speed:
            state = "IDLE"
            current_visual = settings.idle_source or base_source
        elif speed >= settings.run_speed:
            state = "RUN"
            current_visual = settings.run_source or base_source
        else:
            state = "WALK"
            current_visual = base_source
        if not dead and state_frames:
            override, triggers = state_frames[frame_index]
            chosen = override - 1 if override else None
            if chosen is None:
                z = heights[frame_index][index] if heights else plane_z
                candidates = []
                for trigger_index, tx, ty, tz, trigger_distance, priority in triggers:
                    distance = math.sqrt((tx - x) ** 2 + (ty - y) ** 2 + (tz - z) ** 2)
                    if distance <= trigger_distance:
                        candidates.append((-priority, distance, trigger_index))
                if candidates:
                    chosen = min(candidates)[2]
            if chosen is not None:
                state = f"CUSTOM:{chosen}"
                current_visual = settings.custom_states[chosen].collection or base_source
        if state != previous_state:
            state_start = frame_index
            previous_state = state
        location = (x, y, (heights[frame_index][index] if heights else plane_z) + hop + height)
        rotation = Euler((pitch, 0.0, heading), "XYZ")
        if normals is not None:
            normal = normals[frame_index][index]
            if normal.z < 0:
                normal = -normal
            up = Vector((0.0, 0.0, 1.0)).lerp(normal, settings.terrain_align).normalized()
            forward = Vector((-math.sin(heading), math.cos(heading), 0.0))
            forward -= up * forward.dot(up)
            if forward.length_squared < 1e-12:
                forward = Vector((math.cos(heading), math.sin(heading), 0.0)).cross(up)
            forward.normalize()
            right = forward.cross(up).normalized()
            basis = Matrix((right, forward, up)).transposed().to_quaternion()
            rotation = (basis @ Euler((pitch, 0.0, 0.0), "XYZ").to_quaternion()).to_euler("XYZ")
            if previous_rotation is not None:
                rotation.make_compatible(previous_rotation)
            previous_rotation = rotation.copy()
        yield location, rotation, current_visual, state, frame_index - state_start


def _create_fracture(context, settings, payload, data, heights, index, info,
                     root, visuals, poses, collection, objects, private_data, token=None):
    event = data.get("fractures", [None] * len(payload["agents"]))[index]
    if event is None:
        return None
    death, blast_index = event
    blast = payload["explosions"][blast_index]
    sample = max(0, death - 1)
    location, rotation, source, state, elapsed = poses[sample]
    context.scene.frame_set(settings.start_frame + sample)
    root.location, root.rotation_euler = location, rotation
    temporary = None
    if settings.independent_animation:
        if death == 0:
            state = "WALK"
        _private_state(visuals, state, elapsed, _animation_phase(settings, index))
        temporary = bpy.data.collections.new("GPU Crowd Fracture Snapshot")
        for item in visuals[state][0]:
            temporary.objects.link(item)
        source = temporary
        instance_world = Matrix.Identity(4)
    else:
        if death == 0:
            source = info[0]
        instance_world = Matrix.LocRotScale(Vector(location), rotation.to_quaternion(),
                                          Vector((settings.scale,) * 3))
    context.view_layer.update()
    try:
        pieces = fracture.fracture_collection(
            source, context.evaluated_depsgraph_get(), blast["piece_count"], settings.seed + index)
    finally:
        if temporary is not None:
            bpy.data.collections.remove(temporary)
    private_data.extend(piece.mesh for piece in pieces)
    count = data.get("_fracture_piece_count", 0) + len(pieces)
    if count > settings.rigid_piece_limit or count * payload["frames"] > 4_000_000:
        raise ValueError("Fracture exceeds Rigid Piece Limit or 4,000,000 body-frames")
    data["_fracture_piece_count"] = count
    x, y, vx, vy, _dead, _height = data["frames"][sample][index]
    velocity = Vector((vx, vy, 0)) if death else Vector((0, 0, 0))
    distance = math.hypot(x - blast["position"][0], y - blast["position"][1])
    scale = blast["strength"] * max(0, 1 - distance / blast["radius"]) ** blast["falloff"]
    output = []
    for piece_index, piece in enumerate(pieces):
        obj = bpy.data.objects.new(f"GPU Crowd {index + 1:04d} Piece {piece_index + 1:02d}", piece.mesh)
        objects.append(obj)
        collection.objects.link(obj)
        obj.rotation_mode = "XYZ"
        if token:
            obj["gpu_crowd_preview_id"] = token
            piece.mesh["gpu_crowd_preview_id"] = token
        initial = instance_world @ piece.matrix
        rng = random.Random(settings.seed + index * 32 + piece_index)
        spread = Vector(tuple(rng.uniform(-1, 1) for _ in range(3))) * blast["piece_scatter"] * scale
        spin = Vector(tuple(rng.uniform(-1, 1) for _ in range(3))) * blast["piece_spin"] * scale
        spec = rigid.prepare_piece(obj, initial, velocity + spread, spin, death,
                                   payload["frames"], settings.rigid_density)
        data.setdefault("_rigid_specs", {})[obj.name] = spec
        matrices = []
        output.append((obj, matrices))
    return death, output


def _bake(context, settings):
    scene = context.scene
    payload, agent_info, data, heights, normals, targets, state_frames = _prepare_simulation(context, settings)
    collection = bpy.data.collections.new("GPU Crowd Bake")
    scene.collection.children.link(collection)
    objects = []
    private_data = []
    all_debris = []
    ground_rest = []
    ground_sources = []
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    try:
        for index, info in enumerate(agent_info):
            first_object = len(objects)
            obj, visuals = _create_agent(collection, objects, private_data, index, info[0], settings)
            intact = objects[first_object:].copy()
            previous_visual = None
            poses = list(_agent_poses(settings, payload, data, heights, normals, targets, state_frames, index, info))
            phase = _animation_phase(settings, index)
            for frame_index, (location, rotation, current_visual, state, elapsed) in enumerate(poses):
                obj.location = location
                obj.rotation_euler = rotation
                frame_number = settings.start_frame + frame_index
                if settings.independent_animation:
                    _private_state(visuals, state, elapsed, phase, frame_number, state != previous_visual)
                    previous_visual = state
                elif visuals:
                    if current_visual != previous_visual:
                        for source, visual in visuals.items():
                            visual.hide_viewport = visual.hide_render = source != current_visual
                            visual.keyframe_insert(data_path="hide_viewport", frame=frame_number)
                            visual.keyframe_insert(data_path="hide_render", frame=frame_number)
                        previous_visual = current_visual
                obj.keyframe_insert(data_path="location", frame=frame_number, group="GPU Crowd")
                obj.keyframe_insert(data_path="rotation_euler", frame=frame_number, group="GPU Crowd")
            _set_interpolation(obj, "LINEAR")
            if settings.independent_animation:
                for items, clocks, _rate, _loop in visuals.values():
                    for item in items:
                        _set_interpolation(item, "CONSTANT")
                    for _owner, strip in clocks:
                        for curve in strip.fcurves:
                            for point in curve.keyframe_points:
                                point.interpolation = "LINEAR"
            else:
                for visual in visuals.values():
                    _set_interpolation(visual, "CONSTANT")
            debris = _create_fracture(context, settings, payload, data, heights, index, info,
                                      obj, visuals, poses, collection, objects, private_data)
            if debris:
                death, pieces = debris
                all_debris.append((intact, death, pieces))
                scene.frame_set(settings.start_frame + max(0, death - 1))
                for item in intact:
                    if death:
                        item.keyframe_insert(data_path="hide_viewport", frame=settings.start_frame + death - 1)
                        item.keyframe_insert(data_path="hide_render", frame=settings.start_frame + death - 1)
                    for frame_index in range(death, payload["frames"]):
                        item.hide_viewport = item.hide_render = True
                        item.keyframe_insert(data_path="hide_viewport", frame=settings.start_frame + frame_index)
                        item.keyframe_insert(data_path="hide_render", frame=settings.start_frame + frame_index)
                    for curve in _object_curves(item):
                        if curve.data_path in {"hide_viewport", "hide_render"}:
                            for point in curve.keyframe_points:
                                point.interpolation = "CONSTANT"
        ground_debris, ground_rest, ground_sources = ground.create(
            context, settings, payload, data, collection, objects, private_data)
        all_debris.extend(ground_debris)
        rigid.simulate(context, settings, payload, data, all_debris, objects, private_data,
                       _engine_path(settings), _engine_json, _mesh_collision_frames)
        for obj, matrices, end in ground_rest:
            for frame_index, matrix in enumerate(matrices):
                obj.matrix_world = matrix
                obj.hide_viewport = obj.hide_render = frame_index >= end
                for property_name in ("location", "rotation_euler", "scale", "hide_viewport", "hide_render"):
                    obj.keyframe_insert(data_path=property_name, frame=settings.start_frame + frame_index)
            _set_interpolation(obj, "LINEAR")
            for curve in _object_curves(obj):
                if curve.data_path in {"hide_viewport", "hide_render"}:
                    for point in curve.keyframe_points:
                        point.interpolation = "CONSTANT"
        for _intact, _death, pieces in all_debris:
            for piece, matrices in pieces:
                previous_rotation = None
                for frame_index, matrix in enumerate(matrices):
                    frame_number = settings.start_frame + frame_index
                    piece.matrix_world = matrix
                    if previous_rotation is not None:
                        piece.rotation_euler.make_compatible(previous_rotation)
                    previous_rotation = piece.rotation_euler.copy()
                    piece.hide_viewport = piece.hide_render = not (
                        piece["gpu_rigid_start"] <= frame_index < piece["gpu_rigid_end"])
                    for property_name in ("location", "rotation_euler", "scale", "hide_viewport", "hide_render"):
                        piece.keyframe_insert(data_path=property_name, frame=frame_number)
                _set_interpolation(piece, "LINEAR")
                for curve in _object_curves(piece):
                    if curve.data_path in {"hide_viewport", "hide_render"}:
                        for point in curve.keyframe_points:
                            point.interpolation = "CONSTANT"
    except Exception:
        for obj in objects:
            bpy.data.objects.remove(obj, do_unlink=True)
        _remove_private_data(private_data)
        bpy.data.collections.remove(collection)
        raise
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    if ground_sources:
        ground.hide_sources(context, collection, ground_sources, preview=False)
    return data.get("_rigid_adapter", data.get("adapter", "GPU"))


def _validate_preview_collection(scene, collection):
    token = collection.get("gpu_crowd_preview_id")
    if not token:
        raise ValueError("Preview collection is not owned by this add-on")
    if collection.children or any(obj.get("gpu_crowd_preview_id") != token for obj in collection.objects):
        raise ValueError("Move non-preview objects and child collections out of the preview before clearing it")
    if any(len(obj.users_collection) != 1 for obj in collection.objects):
        raise ValueError("Unlink preview objects from other collections before clearing them")
    if any(collection in parent.children[:] for parent in bpy.data.collections):
        raise ValueError("Unlink the preview collection from other collections before clearing it")
    if any(other != scene and collection in other.collection.children[:] for other in bpy.data.scenes):
        raise ValueError("Unlink the preview collection from other scenes before clearing it")


def _clear_preview(scene):
    collection = scene.gpu_crowd.preview_collection
    if collection is None:
        _PREVIEWS.pop(scene.as_pointer(), None)
        ground.restore_sources(scene)
        return
    _validate_preview_collection(scene, collection)
    token = collection.get("gpu_crowd_preview_id")
    ground.restore_sources(scene, collection.get("gpu_ground_owner"))
    private_data = {obj.data for obj in collection.objects
                    if obj.type == "MESH" and obj.data.get("gpu_crowd_preview_id") == token}
    _PREVIEWS.pop(scene.as_pointer(), None)
    scene.gpu_crowd.preview_collection = None
    for obj in list(collection.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    _remove_private_data(private_data)
    bpy.data.collections.remove(collection)


@persistent
def _update_preview(scene, _depsgraph=None):
    runtime = _PREVIEWS.get(scene.as_pointer())
    if runtime is None:
        return
    try:
        if scene.gpu_crowd.preview_collection != runtime["collection"]:
            _PREVIEWS.pop(scene.as_pointer(), None)
            return
        frame_index = max(0, min(runtime["frame_count"] - 1, scene.frame_current - runtime["start"]))
        for obj, visuals, poses, phase in runtime["agents"]:
            location, rotation, current_visual, state, elapsed = poses[frame_index]
            obj.location = location
            obj.rotation_euler = rotation
            if phase is not None:
                _private_state(visuals, state, elapsed, phase)
            else:
                for source, visual in visuals.items():
                    visual.hide_viewport = visual.hide_render = source != current_visual
        for obj, matrices, end in runtime.get("ground", []):
            obj.matrix_world = matrices[frame_index]
            obj.hide_viewport = obj.hide_render = frame_index >= end
        for intact, death, pieces in runtime["debris"]:
            for item in intact:
                if frame_index >= death:
                    item.hide_viewport = item.hide_render = True
                elif item not in runtime["state_objects"]:
                    item.hide_viewport = item.hide_render = False
            for piece, matrices in pieces:
                piece.matrix_world = matrices[frame_index]
                piece.hide_viewport = piece.hide_render = not (
                    piece["gpu_rigid_start"] <= frame_index < piece["gpu_rigid_end"])
    except ReferenceError:
        _PREVIEWS.pop(scene.as_pointer(), None)
        print("Rust GPU Crowd: preview data was removed; rebuild preview")


@persistent
def _reset_preview_runtime(_unused):
    _PREVIEWS.clear()
    for scene in bpy.data.scenes:
        ground.restore_sources(scene)


def _build_preview(context, settings):
    scene = context.scene
    if settings.preview_collection is not None:
        _validate_preview_collection(scene, settings.preview_collection)
    payload, agent_info, data, heights, normals, targets, state_frames = _prepare_simulation(context, settings)
    token = uuid.uuid4().hex
    collection = bpy.data.collections.new("GPU Crowd Preview")
    collection["gpu_crowd_preview_id"] = token
    collection.hide_render = True
    scene.collection.children.link(collection)
    objects = []
    private_data = []
    agents = []
    debris = []
    ground_rest = []
    ground_sources = []
    state_objects = set()
    old_frame, old_subframe = scene.frame_current, scene.frame_subframe
    try:
        for index, info in enumerate(agent_info):
            first_object = len(objects)
            obj, visuals = _create_agent(collection, objects, private_data, index, info[0], settings, token)
            intact = objects[first_object:].copy()
            poses = list(_agent_poses(settings, payload, data, heights, normals, targets, state_frames, index, info))
            phase = _animation_phase(settings, index) if settings.independent_animation else None
            agents.append((obj, visuals, poses, phase))
            if settings.independent_animation:
                state_objects.update(item for items, _clocks, _rate, _loop in visuals.values() for item in items)
            else:
                state_objects.update(visuals.values())
            result = _create_fracture(context, settings, payload, data, heights, index, info,
                                      obj, visuals, poses, collection, objects, private_data, token)
            if result:
                debris.append((intact, *result))
        ground_debris, ground_rest, ground_sources = ground.create(
            context, settings, payload, data, collection, objects, private_data, token)
        debris.extend(ground_debris)
        rigid.simulate(context, settings, payload, data, debris, objects, private_data,
                       _engine_path(settings), _engine_json, _mesh_collision_frames)
        _clear_preview(scene)
    except Exception:
        for obj in objects:
            bpy.data.objects.remove(obj, do_unlink=True)
        _remove_private_data(private_data)
        bpy.data.collections.remove(collection)
        raise
    finally:
        scene.frame_set(old_frame, subframe=old_subframe)
    settings.preview_collection = collection
    _PREVIEWS[scene.as_pointer()] = {
        "collection": collection, "agents": agents, "start": settings.start_frame,
        "frame_count": payload["frames"],
        "debris": debris, "state_objects": state_objects,
        "ground": ground_rest,
    }
    if ground_sources:
        ground.hide_sources(context, collection, ground_sources, preview=True)
    _update_preview(scene)
    return data.get("_rigid_adapter", data.get("adapter", "GPU"))


class GPUCROWD_Blast(bpy.types.PropertyGroup):
    center: PointerProperty(name="Explosion Center", type=bpy.types.Object)
    frame: IntProperty(name="Detonation Frame", default=25, min=0)
    radius: FloatProperty(name="Blast Radius", default=3.0, min=0.01, subtype="DISTANCE")
    strength: FloatProperty(name="Blast Strength", default=1.0, min=0.0)
    speed: FloatProperty(name="Shockwave Speed", default=3.0, min=0.0)
    upward: FloatProperty(name="Upward Throw", default=3.0, min=0.0)
    falloff: FloatProperty(name="Blast Falloff", default=1.0, min=0.0)
    fracture_units: BoolProperty(name="Fracture Units", default=False)
    fracture_count: IntProperty(name="Piece Count", default=8, min=1, max=32)
    fracture_scatter: FloatProperty(name="Piece Scatter Speed", default=2.0, min=0.0)
    fracture_spin: FloatProperty(name="Piece Spin", default=3.0, min=0.0)
    repeat_fracture: BoolProperty(name="Fracture Existing Pieces", default=False)
    explode_ground: BoolProperty(name="Explode Ground Pieces", default=False)
    fracture_ground: BoolProperty(name="Further Fracture Ground", default=False)


class GPUCROWD_Path(bpy.types.PropertyGroup):
    object: PointerProperty(name="Path", type=bpy.types.Object, poll=_curve_poll)


class GPUCROWD_Group(bpy.types.PropertyGroup):
    source: PointerProperty(name="Unit Collection", type=bpy.types.Collection)
    path: PointerProperty(name="Path", type=bpy.types.Object, poll=_curve_poll)
    extra_paths: CollectionProperty(type=GPUCROWD_Path)
    switch_paths: BoolProperty(name="Switch Between Nearby Paths", default=False)
    nearest_paths: IntProperty(name="Nearest Candidates", default=3, min=1, max=32)
    path_radius: FloatProperty(name="Path Search Radius", default=5.0, min=0.01, subtype="DISTANCE")
    switch_interval: FloatProperty(name="Switch Interval (seconds)", default=5.0, min=0.01, max=3600.0)
    count: IntProperty(name="Count", default=20, min=1, max=2000)
    formation: EnumProperty(name="Initial Formation", items=[
        ("GRID", "Grid", ""), ("WEDGE", "Wedge", ""), ("RING", "Ring", ""),
        ("LINE", "Single File", ""), ("CUSTOM", "Mesh Vertices", ""),
    ], default="GRID")
    formation_mesh: PointerProperty(name="Formation Mesh", type=bpy.types.Object, poll=_mesh_poll)
    columns: IntProperty(name="Columns", default=5, min=1, max=2000)
    spacing: FloatProperty(name="Spacing", default=0.8, min=0.01, subtype="DISTANCE")


class GPUCROWD_AnimationState(bpy.types.PropertyGroup):
    label: StringProperty(name="Name", default="Custom")
    collection: PointerProperty(name="Replacement Collection", type=bpy.types.Collection)
    action: PointerProperty(name="Action Override", type=bpy.types.Action)
    action_target: PointerProperty(name="Action Target", type=bpy.types.Object)
    action_slot: StringProperty(name="Action Slot Identifier")
    trigger_object: PointerProperty(name="Trigger Object", type=bpy.types.Object)
    trigger_collection: PointerProperty(name="Trigger Collection", type=bpy.types.Collection)
    trigger_distance: FloatProperty(name="Trigger Distance", default=3.0, min=0.01, subtype="DISTANCE")
    priority: IntProperty(name="Trigger Priority", default=0)
    rate: FloatProperty(name="Playback Rate", default=1.0, min=0.01, max=100.0)
    loop: BoolProperty(name="Loop", default=True)


class GPUCROWD_Settings(bpy.types.PropertyGroup):
    ground_only: BoolProperty(name="Ground Debris Only", default=False,
                              description="Simulate ground explosions without a crowd or path")
    ground_debris: PointerProperty(name="Ground Debris Collection", type=bpy.types.Collection,
                                  description="Boolean-cut sections or loose mesh parts to launch with explosions")
    source: PointerProperty(name="Unit Collection", type=bpy.types.Collection)
    idle_source: PointerProperty(name="Idle Collection (optional)", type=bpy.types.Collection)
    run_source: PointerProperty(name="Run Collection (optional)", type=bpy.types.Collection)
    dead_source: PointerProperty(name="Dead Collection (optional)", type=bpy.types.Collection)
    independent_animation: BoolProperty(name="Independent Actions", default=False)
    animation_phase: FloatProperty(name="Loop Phase Variation", default=0.25, min=0.0, max=1.0)
    walk_action: PointerProperty(name="Walk Action", type=bpy.types.Action)
    walk_target: PointerProperty(name="Walk Action Target", type=bpy.types.Object)
    walk_slot: StringProperty(name="Walk Slot Identifier")
    idle_action: PointerProperty(name="Idle Action", type=bpy.types.Action)
    idle_target: PointerProperty(name="Idle Action Target", type=bpy.types.Object)
    idle_slot: StringProperty(name="Idle Slot Identifier")
    run_action: PointerProperty(name="Run Action", type=bpy.types.Action)
    run_target: PointerProperty(name="Run Action Target", type=bpy.types.Object)
    run_slot: StringProperty(name="Run Slot Identifier")
    dead_action: PointerProperty(name="Dead Action", type=bpy.types.Action)
    dead_target: PointerProperty(name="Dead Action Target", type=bpy.types.Object)
    dead_slot: StringProperty(name="Dead Slot Identifier")
    custom_states: CollectionProperty(type=GPUCROWD_AnimationState)
    state_override: IntProperty(name="Override Slot", default=0, min=0, max=32)
    idle_speed: FloatProperty(name="Idle Below Speed", default=0.05, min=0.0)
    run_speed: FloatProperty(name="Run Above Speed", default=2.5, min=0.01)
    path: PointerProperty(name="Path", type=bpy.types.Object, poll=_curve_poll)
    extra_paths: CollectionProperty(type=GPUCROWD_Path)
    switch_paths: BoolProperty(name="Switch Between Nearby Paths", default=False)
    nearest_paths: IntProperty(name="Nearest Candidates", default=3, min=1, max=32)
    path_radius: FloatProperty(name="Path Search Radius", default=5.0, min=0.01, subtype="DISTANCE")
    switch_interval: FloatProperty(name="Switch Interval (seconds)", default=5.0, min=0.01, max=3600.0)
    ground: PointerProperty(name="Ground (optional)", type=bpy.types.Object, poll=_mesh_poll)
    terrain_align: FloatProperty(name="Slope Alignment", default=0.0, min=0.0, max=1.0)
    obstacles: PointerProperty(name="Obstacles (optional)", type=bpy.types.Collection)
    mesh_collision: BoolProperty(name="Mesh-Accurate Collisions", default=False)
    body_height: FloatProperty(name="Collision Body Height", default=1.8, min=0.01, subtype="DISTANCE")
    grid_routing: BoolProperty(name="Grid Routing", default=False)
    grid_cell: FloatProperty(name="Grid Cell", default=0.4, min=0.05, subtype="DISTANCE")
    grid_margin: FloatProperty(name="Grid Margin", default=4.0, min=0.1, subtype="DISTANCE")
    grid_limit: IntProperty(name="Grid Cell Limit", default=150000, min=100, max=500000)
    grid_terrain: BoolProperty(name="Terrain Routing", default=False)
    max_slope: FloatProperty(name="Max Slope", default=math.radians(45), min=math.radians(1),
                             max=math.radians(85), subtype="ANGLE")
    slope_cost: FloatProperty(name="Slope Weight", default=4.0, min=0.0, max=100.0)
    slope_power: FloatProperty(name="Slope Power", default=1.5, min=0.1, max=10.0)
    slope_slow: FloatProperty(name="Slope Slowdown", default=0.8, min=0.0, max=0.99)
    hits: PointerProperty(name="Hit Collection (optional)", type=bpy.types.Collection)
    fall_frames: IntProperty(name="Fall Frames", default=12, min=0, max=2000)
    blast_object: PointerProperty(name="Explosion Center", type=bpy.types.Object)
    blast_frame: IntProperty(name="Detonation Frame", default=25, min=0)
    blast_radius: FloatProperty(name="Blast Radius", default=3.0, min=0.01, subtype="DISTANCE")
    blast_strength: FloatProperty(name="Blast Strength", default=1.0, min=0.0)
    blast_speed: FloatProperty(name="Shockwave Speed", default=3.0, min=0.0)
    blast_upward: FloatProperty(name="Upward Throw", default=3.0, min=0.0)
    blast_falloff: FloatProperty(name="Blast Falloff", default=1.0, min=0.0)
    fracture_units: BoolProperty(name="Fracture Units", default=False)
    fracture_count: IntProperty(name="Piece Count", default=8, min=1, max=32)
    fracture_scatter: FloatProperty(name="Piece Scatter Speed", default=2.0, min=0.0)
    fracture_spin: FloatProperty(name="Piece Spin", default=3.0, min=0.0)
    repeat_fracture: BoolProperty(name="Fracture Existing Pieces", default=False)
    explode_ground: BoolProperty(name="Explode Ground Pieces", default=False)
    fracture_ground: BoolProperty(name="Further Fracture Ground", default=False)
    rigid_substeps: IntProperty(name="Rigid Substeps", default=4, min=1, max=16)
    rigid_iterations: IntProperty(name="Contact Iterations", default=4, min=1, max=16)
    rigid_restitution: FloatProperty(name="Piece Bounce", default=0.3, min=0.0, max=0.9)
    rigid_friction: FloatProperty(name="Piece Friction", default=0.5, min=0.0, max=1.0)
    rigid_density: FloatProperty(name="Piece Density", default=1.0, min=0.001)
    rigid_floor: FloatProperty(name="Rigid Floor Z", default=0.0, subtype="DISTANCE")
    rigid_piece_limit: IntProperty(name="Rigid Piece Limit", default=16384, min=32, max=16384)
    rigid_fracture_depth: IntProperty(name="Maximum Fracture Depth", default=3, min=1, max=4)
    gravity: FloatProperty(name="Gravity", default=9.81, min=0.01)
    paint_spacing: FloatProperty(name="Brush Spacing", default=0.35, min=0.01, subtype="DISTANCE")
    paint_closed: BoolProperty(name="Paint Closed Path", default=False)
    paint_multiple: BoolProperty(name="Paint Multiple Paths", default=False)
    paint_projection: EnumProperty(name="Projection", items=[
        ("AUTO", "Ground / Cursor Plane", "Use Ground when selected, otherwise the cursor plane"),
        ("SURFACE", "Selected Surface", "Project onto the selected mesh"),
        ("PLANE", "Cursor Plane", "Project onto the 3D cursor's horizontal plane"),
    ], default="AUTO")
    paint_surface: PointerProperty(name="Projection Surface", type=bpy.types.Object, poll=_mesh_poll)
    engine: StringProperty(name="Engine Executable", subtype="FILE_PATH")
    preview_collection: PointerProperty(type=bpy.types.Collection, options={"HIDDEN"})
    groups: CollectionProperty(type=GPUCROWD_Group)
    blasts: CollectionProperty(type=GPUCROWD_Blast)
    count: IntProperty(name="Count", default=20, min=1, max=2000)
    formation: EnumProperty(name="Initial Formation", items=[
        ("GRID", "Grid", ""), ("WEDGE", "Wedge", ""), ("RING", "Ring", ""),
        ("LINE", "Single File", ""), ("CUSTOM", "Mesh Vertices", ""),
    ], default="GRID")
    formation_mesh: PointerProperty(name="Formation Mesh", type=bpy.types.Object, poll=_mesh_poll)
    columns: IntProperty(name="Columns", default=5, min=1, max=2000)
    spacing: FloatProperty(name="Spacing", default=0.8, min=0.01, subtype="DISTANCE")
    scale: FloatProperty(name="Instance Scale", default=1.0, min=0.001)
    radius: FloatProperty(name="Body Radius", default=0.3, min=0.01, subtype="DISTANCE")
    speed: FloatProperty(name="Speed", default=1.5, min=0.01)
    acceleration: FloatProperty(name="Acceleration", default=3.0, min=0.01)
    separation: FloatProperty(name="Separation", default=2.0, min=0.0)
    cohesion: FloatProperty(name="Cohesion", default=0.0, min=0.0)
    alignment: FloatProperty(name="Alignment", default=0.0, min=0.0)
    neighbor_radius: FloatProperty(name="Neighbor Distance", default=2.0, min=0.01, subtype="DISTANCE")
    attractor: PointerProperty(name="Attraction Object", type=bpy.types.Object)
    attract_radius: FloatProperty(name="Attract Distance", default=5.0, min=0.01, subtype="DISTANCE")
    attract_strength: FloatProperty(name="Attract Strength", default=1.0, min=0.0)
    attract_power: FloatProperty(name="Attract Falloff", default=2.0, min=0.1)
    repeller: PointerProperty(name="Repel Object", type=bpy.types.Object)
    repel_radius: FloatProperty(name="Repel Distance", default=3.0, min=0.01, subtype="DISTANCE")
    repel_strength: FloatProperty(name="Repel Strength", default=3.0, min=0.0)
    repel_power: FloatProperty(name="Repel Falloff", default=2.0, min=0.1)
    look_target: PointerProperty(name="Look At Object", type=bpy.types.Object)
    look_distance: FloatProperty(name="Look Distance", default=5.0, min=0.01, subtype="DISTANCE")
    look_strength: FloatProperty(name="Look Strength", default=1.0, min=0.0, max=1.0)
    look_falloff: FloatProperty(name="Look Falloff", default=1.0, min=0.1)
    look_turn_speed: FloatProperty(name="Look Turn Speed", default=6.0, min=0.01)
    scatter: PointerProperty(name="Scatter Mesh", type=bpy.types.Object, poll=_mesh_poll)
    scatter_probability: FloatProperty(name="Affected Units", default=50.0, min=0.0, max=100.0, subtype="PERCENTAGE")
    seed: IntProperty(name="Random Seed", default=7, min=0)
    hop_height: FloatProperty(name="Jump Height", default=0.0, min=0.0, subtype="DISTANCE")
    hop_rate: FloatProperty(name="Jumps per Second", default=1.8, min=0.0)
    start_frame: IntProperty(name="Start Frame", default=1, min=0)
    end_frame: IntProperty(name="End Frame", default=100, min=0)


class GPUCROWD_OT_bake(bpy.types.Operator):
    bl_idname = "gpu_crowd.bake"
    bl_label = "Simulate and Bake"
    bl_description = "Run the Rust GPU engine and create a new baked crowd collection"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            adapter = _bake(context, context.scene.gpu_crowd)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"GPU crowd baked using {adapter}")
        return {"FINISHED"}


class GPUCROWD_OT_preview(bpy.types.Operator):
    bl_idname = "gpu_crowd.preview"
    bl_label = "Build Preview"
    bl_description = "Calculate a temporary timeline preview; rebuild after editing settings"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            adapter = _build_preview(context, context.scene.gpu_crowd)
        except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, f"GPU preview built using {adapter}")
        return {"FINISHED"}


class GPUCROWD_OT_clear_preview(bpy.types.Operator):
    bl_idname = "gpu_crowd.clear_preview"
    bl_label = "Clear Preview"
    bl_description = "Remove this scene's temporary preview, without touching baked crowds"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            _clear_preview(context.scene)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class GPUCROWD_OT_restore_ground_sources(bpy.types.Operator):
    bl_idname = "gpu_crowd.restore_ground_sources"
    bl_label = "Restore Sources of Deleted Ground Bakes"
    bl_description = "Restore original ground visibility after deleting generated bake collections"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        try:
            ground.restore_sources(context.scene)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.report({"INFO"}, "Deleted ground outputs released their sources; live previews and bakes keep theirs hidden")
        return {"FINISHED"}


class GPUCROWD_OT_add_group(bpy.types.Operator):
    bl_idname = "gpu_crowd.add_group"
    bl_label = "Add Group"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        if len(context.scene.gpu_crowd.groups) >= 31:
            self.report({"ERROR"}, "A crowd can contain at most 32 groups")
            return {"CANCELLED"}
        context.scene.gpu_crowd.groups.add()
        return {"FINISHED"}


class GPUCROWD_OT_paint_path(bpy.types.Operator):
    bl_idname = "gpu_crowd.paint_path"
    bl_label = "Paint Main Path"
    bl_description = "Draw in the viewport; Enter accepts, Esc cancels"
    bl_options = {"REGISTER", "UNDO", "BLOCKING"}
    group_index: IntProperty(default=-1)

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D"

    def invoke(self, context, _event):
        settings = context.scene.gpu_crowd
        try:
            _path_group(settings, self.group_index)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        if settings.paint_projection == "SURFACE" and settings.paint_surface is None:
            self.report({"ERROR"}, "Choose a Projection Surface before painting")
            return {"CANCELLED"}
        self._area = context.area
        self._region = next(region for region in context.area.regions if region.type == "WINDOW")
        self._region_3d = context.space_data.region_3d
        self._points = []
        self._strokes = []
        self._drawing = False
        self._full = False
        self._multiple = settings.paint_multiple
        self._closed = settings.paint_closed
        self._surface = (settings.paint_surface if settings.paint_projection == "SURFACE"
                         else settings.ground if settings.paint_projection == "AUTO" else None)
        self._handler = bpy.types.SpaceView3D.draw_handler_add(self._draw, (), "WINDOW", "POST_VIEW")
        context.window_manager.modal_handler_add(self)
        self.report({"INFO"}, "Drag to paint; Enter accepts, Backspace removes a stroke, Esc cancels")
        return {"RUNNING_MODAL"}

    def _draw(self):
        if bpy.context.area != self._area:
            return
        import gpu
        from gpu_extras.batch import batch_for_shader

        shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        shader.bind()
        shader.uniform_float("color", (1.0, 0.6, 0.05, 1.0))
        for stroke in self._strokes + [self._points]:
            if len(stroke) >= 2:
                points = stroke + ([stroke[0]] if self._closed and len(stroke) > 2 else [])
                batch_for_shader(shader, "LINE_STRIP", {"pos": points}).draw(shader)

    def _sample(self, context, event):
        coord = (event.mouse_x - self._region.x, event.mouse_y - self._region.y)
        if not (0 <= coord[0] < self._region.width and 0 <= coord[1] < self._region.height):
            return
        origin = view3d_utils.region_2d_to_origin_3d(self._region, self._region_3d, coord)
        direction = view3d_utils.region_2d_to_vector_3d(self._region, self._region_3d, coord)
        if self._surface is None:
            if abs(direction.z) < 1e-8:
                return
            distance = (context.scene.cursor.location.z - origin.z) / direction.z
            if distance < 0:
                return
            point = origin + direction * distance
        else:
            evaluated = self._surface.evaluated_get(context.evaluated_depsgraph_get())
            inverse = evaluated.matrix_world.inverted()
            local_origin = inverse @ origin
            local_direction = (inverse.to_3x3() @ direction).normalized()
            hit, position, _normal, _face = evaluated.ray_cast(local_origin, local_direction)
            if not hit:
                return
            point = evaluated.matrix_world @ position
        if self._points and ((point - self._points[-1]).length < context.scene.gpu_crowd.paint_spacing
                             or (point.xy - self._points[-1].xy).length < 0.0001):
            return
        if len(self._points) == 128:
            if not self._full:
                self.report({"WARNING"}, "Path is limited to 128 points")
                self._full = True
            return
        self._points.append(point)
        self._area.tag_redraw()

    def _finish(self):
        if self._handler is not None:
            bpy.types.SpaceView3D.draw_handler_remove(self._handler, "WINDOW")
            self._handler = None
            self._area.tag_redraw()

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            self._finish()
            return {"CANCELLED"}
        if event.type == "BACK_SPACE" and event.value == "PRESS":
            if self._points:
                self._points = []
            elif self._strokes:
                self._strokes.pop()
            self._full = False
            self._area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type in {"RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            try:
                group = _path_group(context.scene.gpu_crowd, self.group_index)
                strokes = self._strokes + ([self._points] if self._points else [])
                _commit_painted_paths(context.scene, group, strokes, self._closed, self._multiple)
            except ValueError as error:
                self.report({"WARNING"}, str(error))
                return {"RUNNING_MODAL"}
            except RuntimeError as error:
                self._finish()
                self.report({"ERROR"}, str(error))
                return {"CANCELLED"}
            self._finish()
            return {"FINISHED"}
        if event.type == "LEFTMOUSE":
            self._drawing = event.value == "PRESS"
            if self._drawing:
                self._sample(context, event)
            elif event.value == "RELEASE" and self._multiple and self._points:
                if len(self._points) >= (3 if self._closed else 2):
                    self._strokes.append(self._points)
                else:
                    self.report({"WARNING"}, "Stroke too short")
                self._points = []
                self._full = False
                self._area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "MOUSEMOVE" and self._drawing:
            self._sample(context, event)
            return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"}

    def cancel(self, _context):
        self._finish()


class GPUCROWD_OT_remove_group(bpy.types.Operator):
    bl_idname = "gpu_crowd.remove_group"
    bl_label = "Remove Group"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty()

    def execute(self, context):
        groups = context.scene.gpu_crowd.groups
        if self.index < 0 or self.index >= len(groups):
            self.report({"ERROR"}, "Group does not exist")
            return {"CANCELLED"}
        groups.remove(self.index)
        return {"FINISHED"}


class GPUCROWD_OT_add_path(bpy.types.Operator):
    bl_idname = "gpu_crowd.add_path"
    bl_label = "Add Path"
    bl_options = {"REGISTER", "UNDO"}

    group_index: IntProperty(default=-1)

    def execute(self, context):
        try:
            group = _path_group(context.scene.gpu_crowd, self.group_index)
            if len(group.extra_paths) >= 31:
                raise ValueError("A group can contain at most 31 additional paths")
            group.extra_paths.add()
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class GPUCROWD_OT_remove_path(bpy.types.Operator):
    bl_idname = "gpu_crowd.remove_path"
    bl_label = "Remove Path Reference"
    bl_options = {"REGISTER", "UNDO"}

    group_index: IntProperty(default=-1)
    index: IntProperty()

    def execute(self, context):
        try:
            group = _path_group(context.scene.gpu_crowd, self.group_index)
            if self.index < 0 or self.index >= len(group.extra_paths):
                raise ValueError("Path reference does not exist")
            group.extra_paths.remove(self.index)
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class GPUCROWD_OT_use_path(bpy.types.Operator):
    bl_idname = "gpu_crowd.use_path"
    bl_label = "Use as Main Path"
    bl_options = {"REGISTER", "UNDO"}

    group_index: IntProperty(default=-1)
    index: IntProperty()

    def execute(self, context):
        try:
            group = _path_group(context.scene.gpu_crowd, self.group_index)
            if self.index < 0 or self.index >= len(group.extra_paths):
                raise ValueError("Path reference does not exist")
            path = group.extra_paths[self.index].object
            if path is None:
                raise ValueError("Choose a path before assigning it")
            group.path = path
        except ValueError as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        return {"FINISHED"}


class GPUCROWD_OT_add_state(bpy.types.Operator):
    bl_idname = "gpu_crowd.add_state"
    bl_label = "Add Custom State"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        states = context.scene.gpu_crowd.custom_states
        if len(states) >= 32:
            self.report({"ERROR"}, "At most 32 custom animation states are supported")
            return {"CANCELLED"}
        states.add()
        return {"FINISHED"}


class GPUCROWD_OT_remove_state(bpy.types.Operator):
    bl_idname = "gpu_crowd.remove_state"
    bl_label = "Remove Custom State"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty()

    def execute(self, context):
        states = context.scene.gpu_crowd.custom_states
        if self.index < 0 or self.index >= len(states):
            self.report({"ERROR"}, "Animation state does not exist")
            return {"CANCELLED"}
        states.remove(self.index)
        return {"FINISHED"}


class GPUCROWD_OT_add_blast(bpy.types.Operator):
    bl_idname = "gpu_crowd.add_blast"
    bl_label = "Add Explosion"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        if len(context.scene.gpu_crowd.blasts) >= 127:
            self.report({"ERROR"}, "A crowd can contain at most 128 explosions")
            return {"CANCELLED"}
        context.scene.gpu_crowd.blasts.add()
        return {"FINISHED"}


class GPUCROWD_OT_remove_blast(bpy.types.Operator):
    bl_idname = "gpu_crowd.remove_blast"
    bl_label = "Remove Explosion"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty()

    def execute(self, context):
        blasts = context.scene.gpu_crowd.blasts
        if self.index < 0 or self.index >= len(blasts):
            self.report({"ERROR"}, "Explosion does not exist")
            return {"CANCELLED"}
        blasts.remove(self.index)
        return {"FINISHED"}


class GPUCROWD_PT_panel(bpy.types.Panel):
    bl_label = "Rust GPU Crowd"
    bl_idname = "GPUCROWD_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "GPU Crowd"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.gpu_crowd

        def fields(container, obj, names):
            for name in names:
                container.prop(obj, name)

        def extra_paths(container, group, group_index):
            for index, entry in enumerate(group.extra_paths):
                row = container.row(align=True)
                row.prop(entry, "object", text="Extra Path")
                operator = row.operator("gpu_crowd.use_path", text="", icon="IMPORT")
                operator.group_index, operator.index = group_index, index
                operator = row.operator("gpu_crowd.remove_path", text="", icon="X")
                operator.group_index, operator.index = group_index, index
            container.operator("gpu_crowd.add_path", icon="ADD").group_index = group_index
            container.prop(group, "switch_paths")
            if group.switch_paths:
                fields(container, group, ("nearest_paths", "path_radius", "switch_interval"))

        layout.prop(settings, "ground_only")
        box = layout.box()
        box.label(text="Main Group")
        box.enabled = not settings.ground_only
        fields(box, settings, ("source", "path", "count", "formation"))
        row = box.row(align=True)
        row.operator("gpu_crowd.paint_path", icon="GREASEPENCIL").group_index = -1
        row.prop(settings, "paint_closed", text="Closed")
        fields(box, settings, ("paint_multiple", "paint_spacing", "paint_projection"))
        if settings.paint_projection == "SURFACE":
            box.prop(settings, "paint_surface")
        extra_paths(box, settings, -1)
        if settings.formation == "CUSTOM":
            box.prop(settings, "formation_mesh")
        if settings.formation == "GRID":
            box.prop(settings, "columns")
        fields(box, settings, ("spacing", "scale"))
        for index, group in enumerate(settings.groups):
            box = layout.box()
            row = box.row()
            row.label(text=f"Group {index + 2}")
            row.operator("gpu_crowd.remove_group", text="", icon="X").index = index
            fields(box, group, ("source", "path", "count", "formation"))
            box.operator("gpu_crowd.paint_path", icon="GREASEPENCIL").group_index = index
            extra_paths(box, group, index)
            if group.formation == "CUSTOM":
                box.prop(group, "formation_mesh")
            if group.formation == "GRID":
                box.prop(group, "columns")
            box.prop(group, "spacing")
        layout.operator("gpu_crowd.add_group", icon="ADD")
        box = layout.box()
        box.label(text="Movement and Flocking")
        fields(box, settings, ("radius", "speed", "acceleration", "separation", "cohesion",
                               "alignment", "neighbor_radius", "hop_height", "hop_rate"))
        box = layout.box()
        box.label(text="Scene and Hits")
        fields(box, settings, ("ground", "obstacles", "hits"))
        box.prop(settings, "mesh_collision")
        if settings.mesh_collision:
            box.prop(settings, "body_height")
        if settings.ground is not None:
            box.prop(settings, "terrain_align")
        box.prop(settings, "grid_routing")
        if settings.grid_routing:
            fields(box, settings, ("grid_cell", "grid_margin", "grid_limit"))
            box.prop(settings, "grid_terrain")
            if settings.grid_terrain:
                fields(box, settings, ("max_slope", "slope_cost", "slope_power", "slope_slow"))
        if settings.hits:
            box.prop(settings, "fall_frames")
        box = layout.box()
        box.label(text="Animation States (shared)")
        fields(box, settings, ("idle_source", "run_source", "dead_source"))
        if settings.idle_source or settings.independent_animation:
            box.prop(settings, "idle_speed")
        if settings.run_source or settings.independent_animation:
            box.prop(settings, "run_speed")
        box.prop(settings, "independent_animation")
        if settings.independent_animation:
            box.prop(settings, "animation_phase")
            for state in ("walk", "idle", "run", "dead"):
                box.prop(settings, state + "_action")
                if getattr(settings, state + "_action"):
                    box.prop(settings, state + "_target")
                    box.prop(settings, state + "_slot")
            box.prop(settings, "state_override")
            for index, state in enumerate(settings.custom_states):
                row = box.row()
                row.label(text=f"Custom State {index + 1}")
                row.operator("gpu_crowd.remove_state", text="", icon="X").index = index
                fields(box, state, ("label", "collection", "action"))
                if state.action:
                    box.prop(state, "action_target")
                    box.prop(state, "action_slot")
                fields(box, state, ("rate", "loop", "trigger_object", "trigger_collection"))
                if state.trigger_object or state.trigger_collection:
                    fields(box, state, ("trigger_distance", "priority"))
            box.operator("gpu_crowd.add_state", icon="ADD")
        box = layout.box()
        box.label(text="Steering Fields and Look At")
        for prefix, names in (
            ("attractor", ("attract_radius", "attract_strength", "attract_power")),
            ("repeller", ("repel_radius", "repel_strength", "repel_power")),
            ("look_target", ("look_distance", "look_strength", "look_falloff", "look_turn_speed")),
        ):
            box.prop(settings, prefix)
            if getattr(settings, prefix):
                fields(box, settings, names)
        box.prop(settings, "scatter")
        if settings.scatter:
            fields(box, settings, ("scatter_probability", "seed"))
        box = layout.box()
        box.label(text="Explodable Ground")
        box.prop(settings, "ground_debris")
        if settings.ground_debris:
            box.label(text="Boolean-cut sections / disconnected mesh parts")
            box.operator("gpu_crowd.restore_ground_sources", icon="HIDE_OFF")
        box = layout.box()
        box.label(text="Explosion")
        box.prop(settings, "blast_object")
        if settings.blast_object:
            fields(box, settings, ("blast_frame", "blast_radius", "blast_strength", "blast_speed",
                                   "blast_upward", "blast_falloff"))
            box.prop(settings, "fracture_units")
            box.prop(settings, "explode_ground")
            if settings.explode_ground:
                box.prop(settings, "fracture_ground")
            box.prop(settings, "repeat_fracture")
            if settings.fracture_units or settings.fracture_ground or settings.repeat_fracture:
                box.prop(settings, "fracture_count")
            if settings.fracture_units or settings.explode_ground or settings.repeat_fracture:
                fields(box, settings, ("fracture_scatter", "fracture_spin", "seed"))
        for index, blast in enumerate(settings.blasts):
            box = layout.box()
            row = box.row()
            row.label(text=f"Explosion {index + 2}")
            row.operator("gpu_crowd.remove_blast", text="", icon="X").index = index
            fields(box, blast, ("center", "frame", "radius", "strength", "speed", "upward", "falloff"))
            box.prop(blast, "fracture_units")
            box.prop(blast, "explode_ground")
            if blast.explode_ground:
                box.prop(blast, "fracture_ground")
            box.prop(blast, "repeat_fracture")
            if blast.fracture_units or blast.fracture_ground or blast.repeat_fracture:
                box.prop(blast, "fracture_count")
            if blast.fracture_units or blast.explode_ground or blast.repeat_fracture:
                fields(box, blast, ("fracture_scatter", "fracture_spin"))
        layout.operator("gpu_crowd.add_blast", icon="ADD")
        if settings.blast_object or settings.blasts:
            layout.prop(settings, "gravity")
            box = layout.box()
            box.label(text="Rust GPU Rigid Pieces")
            fields(box, settings, ("rigid_substeps", "rigid_iterations", "rigid_restitution",
                                   "rigid_friction", "rigid_density", "rigid_piece_limit",
                                   "rigid_fracture_depth"))
            if not settings.ground:
                box.prop(settings, "rigid_floor")
            if not settings.hits:
                layout.prop(settings, "fall_frames")
        box = layout.box()
        box.label(text="Bake")
        fields(box, settings, ("start_frame", "end_frame", "engine"))
        row = layout.row(align=True)
        row.operator("gpu_crowd.preview", icon="PLAY")
        if settings.preview_collection:
            row.operator("gpu_crowd.clear_preview", text="", icon="X")
            if context.scene.as_pointer() not in _PREVIEWS:
                layout.label(text="Preview unavailable: rebuild or clear", icon="INFO")
        layout.operator("gpu_crowd.bake", icon="PHYSICS")


_CLASSES = (GPUCROWD_Blast, GPUCROWD_Path, GPUCROWD_Group, GPUCROWD_AnimationState,
            GPUCROWD_Settings, GPUCROWD_OT_bake,
            GPUCROWD_OT_preview, GPUCROWD_OT_clear_preview, GPUCROWD_OT_restore_ground_sources,
            GPUCROWD_OT_paint_path, GPUCROWD_OT_add_group,
            GPUCROWD_OT_remove_group, GPUCROWD_OT_add_path, GPUCROWD_OT_remove_path, GPUCROWD_OT_use_path,
            GPUCROWD_OT_add_state, GPUCROWD_OT_remove_state,
            GPUCROWD_OT_add_blast, GPUCROWD_OT_remove_blast, GPUCROWD_PT_panel)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.gpu_crowd = PointerProperty(type=GPUCROWD_Settings)
    bpy.app.handlers.frame_change_post.append(_update_preview)
    bpy.app.handlers.load_post.append(_reset_preview_runtime)
    bpy.app.handlers.undo_post.append(_reset_preview_runtime)
    bpy.app.handlers.redo_post.append(_reset_preview_runtime)


def unregister():
    bpy.app.handlers.frame_change_post.remove(_update_preview)
    bpy.app.handlers.load_post.remove(_reset_preview_runtime)
    bpy.app.handlers.undo_post.remove(_reset_preview_runtime)
    bpy.app.handlers.redo_post.remove(_reset_preview_runtime)
    _PREVIEWS.clear()
    del bpy.types.Scene.gpu_crowd
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
