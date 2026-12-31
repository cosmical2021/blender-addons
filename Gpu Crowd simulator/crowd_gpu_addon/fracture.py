"""Deterministic, independently owned fracture meshes and ballistic poses.

``fracture_collection(collection, depsgraph, piece_count, seed)`` returns
``FracturePiece(mesh, matrix)`` records.  Matrices are relative to the origin
of a collection instance (including its instance_offset); mesh vertices are
relative to each piece's own origin.  The caller owns every returned mesh and
must remove it when finished.  Link objects using ``instance_world @ matrix``.

``piece_count`` is a target total. Every source mesh yields at least one piece,
and objects whose object or mesh names end exactly in ``-x`` remain whole.
The legacy object-name suffix ``-(X)`` also keeps meshes whole. Consequently,
the result may contain more pieces than requested, or fewer if all meshes are
whole. More than 32 source meshes is an error. Meshes, armatures, and
collection-instance/ordinary empties are supported. Closed manifold solids
are capped; other nonzero-area meshes produce uncapped surface fragments.

``ballistic_pose`` returns a world matrix for one piece at elapsed seconds.
The impulse is a world-space initial velocity, scatter is random velocity
magnitude, spin is radians/second, gravity is positive acceleration, and
floor_z is a world-space horizontal floor.  After first floor contact the
entire pose freezes. Use the same seed and arguments at every sample.
``ballistic_poses`` takes an iterable of elapsed times instead of one elapsed
time and returns matrices in input order, finding the contact only once.
Both functions raise RuntimeError if collision search cannot converge.
"""

import math
import random
from collections import namedtuple

import bmesh
import bpy
from mathutils import Matrix, Vector


FracturePiece = namedtuple("FracturePiece", "mesh matrix")
_EPS = 1.0e-7
_MAX_COLLISION_STEPS = 20000


def _sources(collection, depsgraph, prefix, stack):
    if collection in stack:
        raise ValueError("Recursive collection instances are not supported")
    stack = stack + (collection,)
    offset = Matrix.Translation(-collection.instance_offset)
    for obj in sorted(collection.all_objects, key=lambda item: item.name_full):
        evaluated = obj.evaluated_get(depsgraph)
        matrix = prefix @ offset @ evaluated.matrix_world
        if obj.type == "MESH":
            yield obj, evaluated, matrix
        elif obj.type == "ARMATURE":
            continue
        elif obj.type == "EMPTY":
            if obj.instance_type == "COLLECTION":
                if obj.instance_collection is None:
                    raise ValueError(f"Collection instance '{obj.name}' has no collection")
                yield from _sources(obj.instance_collection, depsgraph, matrix, stack)
            elif obj.instance_type != "NONE":
                raise ValueError(f"Unsupported instance type on '{obj.name}'")
        else:
            raise ValueError(f"Unsupported object '{obj.name}' of type {obj.type}")


def _solid(bm):
    if not bm.faces or not all(edge.is_manifold for edge in bm.edges):
        return False
    volume = bm.calc_volume(signed=True)
    return math.isfinite(volume) and abs(volume) > 0


def _area(bm):
    return sum(face.calc_area() for face in bm.faces)


def _has_area(bm):
    area = _area(bm)
    return math.isfinite(area) and area > 0


def _bounds(bm, surface_only=False):
    vertices = [v for v in bm.verts if not surface_only or v.link_faces]
    return (Vector(tuple(min(v.co[i] for v in vertices) for i in range(3))),
            Vector(tuple(max(v.co[i] for v in vertices) for i in range(3))))


def _cut(bm, point, normal, clear_inner, closed):
    result = bm.copy()
    low, high = _bounds(bm, surface_only=not closed)
    scale = max(high - low)
    for vertex in result.verts:
        vertex.co = (vertex.co - point) / scale
    geom = list(result.verts) + list(result.edges) + list(result.faces)
    cut = bmesh.ops.bisect_plane(
        result, geom=geom, dist=1.0e-7, plane_co=(0, 0, 0), plane_no=normal,
        clear_inner=clear_inner, clear_outer=not clear_inner,
    )
    if closed:
        edges = [element for element in cut["geom_cut"]
                 if isinstance(element, bmesh.types.BMEdge) and element.is_valid
                 and element.is_boundary]
        if edges:
            outward = -normal if clear_inner else normal
            caps = bmesh.ops.triangle_fill(result, edges=edges, normal=outward, use_beauty=True)
            for face in caps["geom"]:
                if isinstance(face, bmesh.types.BMFace):
                    face.normal_update()
                    if face.normal.dot(outward) < 0:
                        face.normal_flip()
    for vertex in result.verts:
        vertex.co = vertex.co * scale + point
    if not _has_area(result) or (closed and not _solid(result)):
        result.free()
        return None
    return result


def fracture_collection(source, depsgraph, piece_count, seed):
    """Create owned mesh pieces in collection-instance local coordinates."""
    if not isinstance(source, bpy.types.Collection) or depsgraph is None:
        raise ValueError("A source collection and evaluated depsgraph are required")
    if isinstance(piece_count, bool) or not isinstance(piece_count, int) or not 1 <= piece_count <= 32:
        raise ValueError("piece_count must be an integer from 1 to 32")
    sources = list(_sources(source, depsgraph, Matrix.Identity(4), ()))
    if not sources:
        raise ValueError("Source collection contains no mesh objects")
    if len(sources) > 32:
        raise ValueError("Source collection is limited to 32 mesh objects")

    rng = random.Random(seed)
    # Each entry owns its BMesh and points at a temporary evaluated mesh.
    entries = []
    temporary = []
    output = []
    try:
        for obj, evaluated, matrix in sources:
            mesh = bpy.data.meshes.new_from_object(
                evaluated, preserve_all_data_layers=True, depsgraph=depsgraph,
            )
            if mesh is None:
                raise ValueError(f"Cannot evaluate mesh '{obj.name}'")
            temporary.append(mesh)
            # Object-linked material overrides are not necessarily in mesh.materials.
            for index, slot in enumerate(evaluated.material_slots):
                if index < len(mesh.materials):
                    mesh.materials[index] = slot.material
                else:
                    mesh.materials.append(slot.material)
            bm = bmesh.new()
            bm.from_mesh(mesh)
            if not _has_area(bm):
                bm.free()
                raise ValueError(f"Mesh '{obj.name}' is empty or has zero-area geometry")
            closed = all(edge.is_manifold for edge in bm.edges)
            if closed and not _solid(bm):
                bm.free()
                raise ValueError(f"Closed mesh '{obj.name}' has zero or invalid volume")
            whole = obj.name.endswith(("-x", "-(X)")) or obj.data.name.endswith("-x")
            entries.append([bm, mesh, matrix, whole, closed])

        while len(entries) < piece_count:
            candidates = [((abs(entry[0].calc_volume(signed=True)) if entry[4] else _area(entry[0])), index)
                          for index, entry in enumerate(entries) if not entry[3]]
            if not candidates:
                break
            _, index = max(candidates)
            bm, mesh, matrix, whole, closed = entries[index]
            low, high = _bounds(bm, surface_only=not closed)
            split = None
            for _ in range(40):
                normal = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), rng.uniform(-1, 1)))
                if normal.length < _EPS:
                    continue
                normal.normalize()
                point = (low + high) * 0.5
                point += Vector(tuple(rng.uniform(-0.15, 0.15) * (high[i] - low[i])
                                      for i in range(3)))
                first = _cut(bm, point, normal, True, closed)
                second = _cut(bm, point, normal, False, closed)
                if first is not None and second is not None:
                    if not closed:
                        split = first, second
                        break
                    original_volume = abs(bm.calc_volume(signed=True))
                    split_volume = sum(abs(part.calc_volume(signed=True)) for part in (first, second))
                    if abs(split_volume - original_volume) <= original_volume * 1.0e-4:
                        split = first, second
                        break
                if first is not None:
                    first.free()
                if second is not None:
                    second.free()
            if split is None:
                raise ValueError(
                    f"Could not produce the requested number of nonempty pieces for '{mesh.name}' "
                    f"({len(entries)} of {piece_count}); check mesh topology or reduce Piece Count")
            bm.free()
            entries[index:index + 1] = [[part, mesh, matrix, whole, closed] for part in split]

        for bm, template, matrix, whole, _ in entries:
            low, high = _bounds(bm)
            center = (low + high) * 0.5
            bmesh.ops.translate(bm, verts=list(bm.verts), vec=-center)
            mesh = template.copy()
            mesh["gpu_fracture_whole"] = whole
            output.append(FracturePiece(mesh, matrix @ Matrix.Translation(center)))
            bm.to_mesh(mesh)
            mesh.update()
        return output
    except Exception:
        for piece in output:
            bpy.data.meshes.remove(piece.mesh)
        raise
    finally:
        for bm, _, _, _, _ in entries:
            if bm.is_valid:
                bm.free()
        for mesh in temporary:
            bpy.data.meshes.remove(mesh)


def ballistic_pose(mesh, initial_matrix, elapsed, impulse, scatter, spin, gravity, floor_z, seed):
    """Return a deterministic world-space matrix, freezing on first floor contact."""
    return ballistic_poses(mesh, initial_matrix, [elapsed], impulse, scatter, spin, gravity, floor_z, seed)[0]


def ballistic_poses(mesh, initial_matrix, times, impulse, scatter, spin, gravity, floor_z, seed):
    """Return world matrices for times in input order with a shared collision search."""
    times = [float(time) for time in times]
    scatter, spin, gravity, floor_z = map(float, (scatter, spin, gravity, floor_z))
    velocity = Vector(impulse)
    if (len(velocity) != 3 or not all(math.isfinite(x) for x in velocity)
            or not all(math.isfinite(x) and x >= 0 for x in times)
            or not all(math.isfinite(x) for x in (scatter, spin, gravity, floor_z))
            or scatter < 0 or spin < 0 or gravity <= 0):
        raise ValueError("Invalid ballistic parameters")
    if not mesh.vertices:
        raise ValueError("Ballistic mesh has no vertices")
    matrix = Matrix(initial_matrix)
    if len(matrix) != 4 or any(len(row) != 4 for row in matrix) or not all(
            math.isfinite(x) for row in matrix for x in row):
        raise ValueError("initial_matrix must be a finite 4x4 matrix")
    if not times:
        return []
    rng = random.Random(seed)
    velocity += Vector(tuple(rng.uniform(-scatter, scatter) for _ in range(3)))
    axis = Vector(tuple(rng.uniform(-1, 1) for _ in range(3)))
    if axis.length < _EPS:
        axis = Vector((0, 0, 1))
    axis.normalize()
    linear = matrix.to_3x3()
    vertices = [linear @ vertex.co for vertex in mesh.vertices]
    radius = max(vertex.length for vertex in vertices)
    origin = matrix.translation.copy()
    penetration = floor_z - (origin.z + min(v.z for v in vertices))
    origin.z += max(0.0, penetration)

    def pose_at(time):
        rotation = Matrix.Rotation(spin * time, 4, axis)
        position = origin + velocity * time + Vector((0, 0, -0.5 * gravity * time * time))
        rotation3 = rotation.to_3x3()
        lowest = min((rotation3 @ vertex).z for vertex in vertices)
        return position, rotation, position.z + lowest - floor_z

    # Conservative advancement bounds how quickly any vertex can approach
    # the floor, avoiding missed collisions even while a piece rotates.
    time = 0.0
    elapsed = max(times)
    if abs(penetration) <= 1.0e-6 and elapsed > 0:
        contact_velocities = [velocity.z + (axis * spin).cross(vertex).z for vertex in vertices
                              if origin.z + vertex.z - floor_z <= 1.0e-6]
        if contact_velocities and min(contact_velocities) > 1.0e-6:
            time = min(elapsed, 1.0e-5)
    contact_time = None
    contact_matrix = None
    for _ in range(_MAX_COLLISION_STEPS):
        position, rotation, clearance = pose_at(time)
        if not math.isfinite(clearance):
            raise RuntimeError("Ballistic collision search produced non-finite values")
        if clearance <= 1.0e-6:
            position.z -= clearance
            contact_time = time
            contact_matrix = Matrix.Translation(position) @ rotation @ linear.to_4x4()
            break
        if time >= elapsed:
            break
        speed = abs(velocity.z - gravity * time) + spin * radius
        denominator = math.hypot(speed, math.sqrt(2.0 * gravity * clearance)) + speed
        step = 2.0 * clearance / denominator
        next_time = min(elapsed, time + step * 0.9)
        if not math.isfinite(next_time) or next_time <= time:
            raise RuntimeError("Ballistic collision search cannot advance")
        time = next_time
    else:
        raise RuntimeError("Ballistic collision search exceeded its iteration limit")

    matrices = []
    for sample in times:
        if contact_time is not None and sample >= contact_time:
            matrices.append(contact_matrix.copy())
        else:
            position, rotation, _ = pose_at(sample)
            matrices.append(Matrix.Translation(position) @ rotation @ linear.to_4x4())
    return matrices
