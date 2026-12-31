"""Non-destructive ground sections that become GPU rigid debris at a blast."""

import hashlib
import json
import math
import random
import uuid
from array import array

import bmesh
import bpy
from mathutils import Matrix, Vector

from . import fracture, rigid


_VISIBILITY = "gpu_ground_source_visibility"
_OWNER = "gpu_ground_owner"


def hide_sources(context, collection, sources, preview):
    token = collection.get(_OWNER) or uuid.uuid4().hex
    collection[_OWNER] = token
    layer = context.view_layer.name
    scene = context.scene.name
    for obj in sources:
        state = json.loads(obj[_VISIBILITY]) if _VISIBILITY in obj else {
            "render": obj.hide_render, "layers": [], "owners": []}
        if not any(entry[:2] == [scene, layer] for entry in state["layers"]):
            state["layers"].append([scene, layer, obj.hide_get(view_layer=context.view_layer)])
        state["owners"].append([token, scene, layer, not preview])
        obj[_VISIBILITY] = json.dumps(state)
        obj.hide_set(True, view_layer=context.view_layer)
        if not preview:
            obj.hide_render = True


def restore_sources(scene, owner=None):
    live = {collection.get(_OWNER) for collection in bpy.data.collections}
    for obj in bpy.data.objects:
        if _VISIBILITY not in obj:
            continue
        state = json.loads(obj[_VISIBILITY])
        state["owners"] = [entry for entry in state["owners"] if entry[0] in live and entry[0] != owner]
        obj.hide_render = True if any(entry[3] for entry in state["owners"]) else state["render"]
        for scene_name, layer_name, hidden in state["layers"]:
            owner_scene = bpy.data.scenes.get(scene_name)
            layer = owner_scene.view_layers.get(layer_name) if owner_scene else None
            if layer is not None and layer.objects.get(obj.name) == obj:
                obj.hide_set(hidden or any(entry[1:3] == [scene_name, layer_name]
                                          for entry in state["owners"]), view_layer=layer)
        if state["owners"]:
            obj[_VISIBILITY] = json.dumps(state)
        else:
            del obj[_VISIBILITY]


def _signature(evaluated):
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        coordinates = array("f", [0.0]) * (len(mesh.vertices) * 3)
        triangles = array("i", [0]) * (len(mesh.loop_triangles) * 3)
        mesh.vertices.foreach_get("co", coordinates)
        mesh.loop_triangles.foreach_get("vertices", triangles)
        return (hashlib.sha256(coordinates).digest(), hashlib.sha256(triangles).digest(),
                len(mesh.vertices), len(mesh.loop_triangles))
    finally:
        evaluated.to_mesh_clear()


def _loose_parts(piece, limit):
    if piece.mesh.get("gpu_fracture_whole"):
        return [piece]
    bm = bmesh.new()
    output = []
    try:
        bm.from_mesh(piece.mesh)
        unseen = set(bm.faces)
        groups = []
        for face in bm.faces:
            if face not in unseen:
                continue
            unseen.remove(face)
            pending = [face]
            group = []
            while pending:
                current = pending.pop()
                group.append(current.index)
                for edge in current.edges:
                    for neighbor in edge.link_faces:
                        if neighbor in unseen:
                            unseen.remove(neighbor)
                            pending.append(neighbor)
            groups.append(sorted(group))
            if len(groups) > limit:
                raise ValueError("Ground sections exceed Rigid Piece Limit")
        if len(groups) == 1:
            return [piece]
        for faces in groups:
            indices = sorted({index for face in faces for index in piece.mesh.polygons[face].vertices})
            mapping = {index: local for local, index in enumerate(indices)}
            coordinates = [piece.mesh.vertices[index].co.copy() for index in indices]
            center = (Vector(tuple(min(v[a] for v in coordinates) for a in range(3)))
                      + Vector(tuple(max(v[a] for v in coordinates) for a in range(3)))) * 0.5
            mesh = bpy.data.meshes.new("GPU Ground Section")
            output.append(fracture.FracturePiece(mesh, piece.matrix @ Matrix.Translation(center)))
            mesh.from_pydata([v - center for v in coordinates], [], [
                [mapping[index] for index in piece.mesh.polygons[face].vertices] for face in faces])
            for material in piece.mesh.materials:
                mesh.materials.append(material)
            for polygon, face in zip(mesh.polygons, faces):
                source = piece.mesh.polygons[face]
                polygon.material_index, polygon.use_smooth = source.material_index, source.use_smooth
            loops = [index for face in faces for index in piece.mesh.polygons[face].loop_indices]
            for source in piece.mesh.uv_layers:
                target = mesh.uv_layers.new(name=source.name)
                target.data.foreach_set("uv", array("f", (
                    value for index in loops for value in source.data[index].uv)))
                target.active_render = source.active_render
            if mesh.uv_layers:
                mesh.uv_layers.active_index = piece.mesh.uv_layers.active_index
            for source in piece.mesh.color_attributes:
                target = mesh.color_attributes.new(name=source.name, type=source.data_type, domain=source.domain)
                samples = indices if source.domain == "POINT" else loops
                target.data.foreach_set("color", array("f", (
                    value for index in samples for value in source.data[index].color)))
            if mesh.color_attributes:
                mesh.color_attributes.active_color_index = piece.mesh.color_attributes.active_color_index
                mesh.color_attributes.render_color_index = piece.mesh.color_attributes.render_color_index
            mesh.update()
        return output
    except Exception:
        for result in output:
            bpy.data.meshes.remove(result.mesh)
        raise
    finally:
        bm.free()


def _sample_sources(context, settings, sources):
    matrices = {obj: [] for obj in sources}
    signatures = {}
    for frame in range(settings.start_frame, settings.end_frame + 1):
        context.scene.frame_set(frame)
        depsgraph = context.evaluated_depsgraph_get()
        vertices = triangles = 0
        for obj in sources:
            evaluated = obj.evaluated_get(depsgraph)
            if (not all(math.isfinite(value) for row in evaluated.matrix_world for value in row)
                    or evaluated.matrix_world.to_3x3().determinant() == 0):
                raise ValueError(f"Ground debris '{obj.name}' requires a finite, invertible object transform")
            signature = _signature(evaluated)
            vertices += signature[2]
            triangles += signature[3]
            if vertices > 1_000_000 or triangles > 1_000_000:
                raise ValueError("Ground Debris Collection allows at most 1,000,000 evaluated vertices and triangles")
            if obj in signatures and signatures[obj] != signature:
                raise ValueError(
                    f"Ground debris '{obj.name}' has animated deformation or topology; apply/freeze the Boolean "
                    "before simulation (animated object transforms are supported)")
            signatures[obj] = signature
            matrices[obj].append(evaluated.matrix_world.copy())
    return matrices


def _collider_frames(rest, frames):
    output = []
    earlier = None
    cached = None
    geometry = []
    for obj, _matrices, _end in rest:
        obj.data.calc_loop_triangles()
        geometry.append(([vertex.co.copy() for vertex in obj.data.vertices],
                         [tuple(triangle.vertices) for triangle in obj.data.loop_triangles]))
    for frame in range(frames):
        active = [i for i, (_obj, _matrices, end) in enumerate(rest) if frame < end]
        signature = tuple((i, tuple(tuple(row) for row in rest[i][1][frame]),
                           tuple(tuple(row) for row in rest[i][1][max(0, frame - 1)])) for i in active)
        if signature == earlier:
            output.append(cached)
            continue
        triangles, previous = [], []
        vertex_count = 0
        for index in active:
            vertices, topology = geometry[index]
            vertex_count += len(vertices)
            matrices = rest[index][1]
            points = [list(matrices[frame] @ vertex) for vertex in vertices]
            old = points if matrices[frame] == matrices[max(0, frame - 1)] else [
                list(matrices[max(0, frame - 1)] @ vertex) for vertex in vertices]
            triangles.extend([[points[i] for i in triangle] for triangle in topology])
            previous.extend([[old[i] for i in triangle] for triangle in topology])
        if vertex_count > 1_000_000 or len(triangles) > 1_000_000:
            raise ValueError("Ground section colliders exceed 1,000,000 vertices or triangles")
        cached = [{"triangles": triangles, "previous": previous, "vertex_count": vertex_count,
                   "collection": 3}] if triangles else []
        output.append(cached)
        earlier = signature
    return output


def create(context, settings, payload, data, collection, objects, private_data, token=None):
    blasts = sorted(enumerate(payload["explosions"]), key=lambda item: item[1]["frame"])
    if not any(blast.get("explode_ground") for _index, blast in blasts):
        return [], [], []
    if settings.ground_debris is None:
        raise ValueError("Explode Ground Pieces requires a Ground Debris Collection")
    sources = sorted(settings.ground_debris.all_objects, key=lambda obj: obj.name_full)
    if any(obj.instance_type == "COLLECTION" for obj in sources):
        raise ValueError("Make nested Ground Debris Collection instances real before simulation")
    sources = [obj for obj in sources if obj.type == "MESH"]
    if not sources:
        raise ValueError("Ground Debris Collection contains no mesh objects")
    if any(obj.library is not None for obj in sources):
        raise ValueError("Ground debris source objects must be local and editable")
    sampled = _sample_sources(context, settings, sources)
    rest, debris = [], []
    context.scene.frame_set(settings.start_frame)
    temporary = bpy.data.collections.new("GPU Ground Section Source")
    context.scene.collection.children.link(temporary)
    try:
        for source in sources:
            temporary.objects.link(source)
            try:
                pieces = fracture.fracture_collection(
                    temporary, context.evaluated_depsgraph_get(), 1, settings.seed)
            finally:
                temporary.objects.unlink(source)
            private_data.extend(piece.mesh for piece in pieces)
            sections = _loose_parts(pieces[0], settings.rigid_piece_limit)
            private_data.extend(piece.mesh for piece in sections if piece.mesh != pieces[0].mesh)
            if sections[0].mesh != pieces[0].mesh:
                private_data.remove(pieces[0].mesh)
                bpy.data.meshes.remove(pieces[0].mesh)
            for section in sections:
                section_index = len(rest)
                if (section_index >= settings.rigid_piece_limit
                        or (section_index + 1) * payload["frames"] > 4_000_000):
                    raise ValueError("Ground sections exceed Rigid Piece Limit or 4,000,000 object-frames")
                local = sampled[source][0].inverted() @ section.matrix
                matrices = [matrix @ local for matrix in sampled[source]]
                selected = next(((index, blast) for index, blast in blasts if blast.get("explode_ground")
                                 and math.hypot(matrices[blast["frame"]].translation.x - blast["position"][0],
                                                matrices[blast["frame"]].translation.y - blast["position"][1])
                                 <= blast["radius"]), None)
                end = payload["frames"] if selected is None else selected[1]["frame"]
                intact = bpy.data.objects.new(f"GPU Ground Section {section_index + 1:04d}", section.mesh)
                objects.append(intact)
                collection.objects.link(intact)
                intact["gpu_ground_section"] = True
                intact["gpu_ground_source"] = source.name_full
                if token:
                    intact["gpu_crowd_preview_id"] = token
                    intact.data["gpu_crowd_preview_id"] = token
                rest.append((intact, matrices, end))
                if selected is None:
                    continue
                blast_index, blast = selected
                if not blast.get("fracture_ground") or section.mesh.get("gpu_fracture_whole"):
                    fragments = [fracture.FracturePiece(section.mesh.copy(), Matrix.Identity(4))]
                else:
                    holder = bpy.data.objects.new("GPU Ground Cut", section.mesh)
                    temporary.objects.link(holder)
                    try:
                        context.view_layer.update()
                        fragments = fracture.fracture_collection(
                            temporary, context.evaluated_depsgraph_get(), blast["piece_count"],
                            settings.seed + section_index + blast_index * 16384)
                    finally:
                        bpy.data.objects.remove(holder, do_unlink=True)
                private_data.extend(piece.mesh for piece in fragments)
                count = data.get("_fracture_piece_count", 0) + len(fragments)
                if count > settings.rigid_piece_limit or count * payload["frames"] > 4_000_000:
                    raise ValueError("Ground fracture exceeds Rigid Piece Limit or 4,000,000 body-frames")
                data["_fracture_piece_count"] = count
                initial = matrices[end]
                previous = matrices[max(0, end - 1)]
                delta = initial.to_quaternion() @ previous.to_quaternion().inverted()
                axis, angle = delta.to_axis_angle()
                angular = axis * ((angle - math.tau if angle > math.pi else angle) / payload["dt"])
                distance = math.hypot(initial.translation.x - blast["position"][0],
                                      initial.translation.y - blast["position"][1])
                strength = blast["strength"] * max(0, 1 - distance / blast["radius"]) ** blast["falloff"]
                output = []
                for index, piece in enumerate(fragments):
                    obj = bpy.data.objects.new(f"GPU Ground {section_index + 1:04d} Piece {index + 1:02d}", piece.mesh)
                    objects.append(obj)
                    collection.objects.link(obj)
                    obj.rotation_mode = "XYZ"
                    obj["gpu_ground_dynamic"] = True
                    obj["gpu_ground_source"] = source.name_full
                    if token:
                        obj["gpu_crowd_preview_id"] = token
                        obj.data["gpu_crowd_preview_id"] = token
                    rng = random.Random(settings.seed + section_index * 32 + index + blast_index * 16384)
                    spread = Vector(tuple(rng.uniform(-1, 1) for _ in range(3))) * blast["piece_scatter"] * strength
                    spin = Vector(tuple(rng.uniform(-1, 1) for _ in range(3))) * blast["piece_spin"] * strength
                    matrix = initial @ piece.matrix
                    velocity = (matrix.translation - (previous @ piece.matrix).translation) / payload["dt"]
                    spec = rigid.prepare_piece(
                        obj, matrix, velocity + spread,
                        angular + spin, end, payload["frames"], settings.rigid_density)
                    data.setdefault("_rigid_specs", {})[obj.name] = spec
                    output.append((obj, []))
                debris.append(([intact], end, output))
    finally:
        bpy.data.collections.remove(temporary)
    if not debris:
        raise ValueError("No ground section centers are inside an enabled ground explosion's radius")
    data["_ground_colliders"] = _collider_frames(rest, payload["frames"])
    data["_ground_source_names"] = {obj.name_full for obj in sources}
    return debris, rest, sources
