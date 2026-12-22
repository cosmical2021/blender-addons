"""Crowd Trails - collection-based crowds for Blender 5.2.

INSTALL: Preferences > Add-ons > Install from Disk > select this .py, enable.
Open the 3D View sidebar (N) > Crowd. No external Python packages are required.

QUICK START
1. Prepare one collection per unit type. Model feet at the collection instance
   origin, facing local +Y, with +Z up. Set the collection's Instance Offset if
   necessary. Source rigs/materials/children remain inside the instance.
2. Add unit types, choose their collections, counts, radii and height/scale.
   Keep source models out of the shot; do not put generated crowds in a source.
   Default Crowd retains existing setups. Use + in Unit Groups to add named
   groups; each has its own unit types/counts and paths. Select a group before
   adding unit types or painting. The same source collection can be reused.
3. Optionally choose a ground mesh and an obstacle collection. Mesh obstacles
   (including child collections) can be animated. Without ground, navigation
   uses a horizontal plane at the 3D cursor's height.
4. Assign a Vertex Guide instead of a path (see VERTEX GUIDES below), or
   use Paths & Surface Painting > Projection to select Ground / Plane (Auto),
   Selected Surface (choose a mesh), or Cursor Plane. The brush raycasts the
   evaluated mesh from the view; a surface miss never falls back to a plane.
   Projection Surface is independent of Ground Mesh: choose the same mesh as
   Ground if units should also walk on it.
   LMB drag to paint, Enter to finish, Esc/RMB to cancel, MMB/wheel to navigate.
   Enable Paint Multiple Paths for one separate path per drag. Enter appends
   every stroke to the selected group's extra paths; if no main path exists,
   the first becomes the Main / Spawn Path. Esc cancels ALL pending strokes.
   In single-path mode painting replaces only the Main / Spawn Path assignment.
   Existing curve objects and other groups are never deleted or reassigned.
   The + button also accepts existing single open or closed POLY/Bezier curves.
5. Choose a formation, steering, hop, slope, attraction/repulsion and hit
   collection settings. Hit Collections (Animated) > + adds a collection slot;
   assign it and repeat for more collections. Child collections and nested
   collection instances are included. Animate mesh members, their parents,
   or collection instance objects (collections themselves have no transforms).
   A legacy Hit Mesh from older files remains active until cleared.
6. Build / Reset Crowd, then play the timeline from Start Frame.
7. Bake Keyframes for persistent animation and rendering. Preview is an
   interactive frame handler, NOT a render cache. Bake disables preview.

ANIMATION STATES
Select a group and unit type, then open Animation States. Add Standard States
creates Idle, Walk, Run, Jump, Fight, Die, Dead, Look Around, Climb, Fire and
Explosion Die slots. Use + and
choose Custom for any number of uniquely named states. Each slot can replace
the collection, override an Action, or both. Blank collection means the unit's
base collection; blank Action uses source objects' active Actions. Unassigned
automatic states use the base collection. Rebuild after editing state setups.

Actions run on private object/rig hierarchies per unit and state. Sources and
their Actions are not modified; mesh geometry is shared except animated shape
keys, which need private data. This costs more memory than normal instances.
With no state slots, the original lightweight collection-instance mode remains.
Use in-place object/pose Actions, feet at the collection origin, +Y forward.
Choose Source Rig / Object if the target is ambiguous. A single matching Action
slot is automatic; for multi-slot Actions, enter the OBJECT slot identifier
shown below the field. An override affects that object; other objects and shape
keys use their source Actions with independent clocks. Source NLA stacks must
first be baked to active Actions. Drivers and internal rig/modifier references
are copied; external driver/constraint targets remain external and shared.
Nested collection instances and instance offsets are included.

Priority is death, keyframed Override Slot, proximity triggers, then automatic
jump/speed states. Override Slot is a 1-based slot number; 0 restores automatic
selection. Use Constant interpolation for exact override switches. Do not
reorder/remove slots while using an existing override animation. Trigger Object
and Trigger Collection can be combined; their evaluated object origins define
the trigger distance. Higher Trigger Priority wins, then nearest target, then
list order. Triggers release outside their radius. Pause Movement applies to
overridden/triggered states, not automatic locomotion. Obstacle escape still
takes priority over pausing. Fight faces its trigger using the look-at controls;
it is an animation state, not a combat/damage simulation. Look Around and custom
states use overrides/triggers; they do not activate randomly.

Every state can also use a Volume Trigger Collection of closed mesh volumes.
Entering any volume with the unit's body center triggers that state, alongside
any proximity triggers. Child collections and nested collection instances are
included; animated transforms, parents and mesh deformation are evaluated each
simulation frame. Higher Trigger Priority still wins; a volume hit has distance
zero for ties. Keep the trigger collection linked to the scene and do not put
generated units in it.

Idle/Run speed thresholds are per unit type. Jump follows the procedural hop's
airborne phase; set Jump Height to zero to disable automatic Jump selection.
Slots with a replacement collection or Action assigned replace the procedural
Jump transform or Die/Explosion Die/Dead tilt to avoid doubling it; blank slots retain those
procedural transforms. Death replacements retain ground contact
and gravity. Die plays once for its Action duration (or Fall Duration without
an Action), then Dead takes over. If no Dead slot exists, Die holds its last
pose. Hits and triggered/overridden Die/Dead are irreversible until reset.
Include all required rig parents in the source collection.
Loop Phase Variation offsets looping clips per unit; death always starts at
the beginning. Transitions are immediate replacements, not animation blends.
Baking records root motion/state, per-state visibility and independent Action
clocks. Baked animation survives save/reload without the preview handler.

FIRE / SHOOT
Add a Fire / Shoot state to a unit type. Select a closed Fire Volume mesh and
a Fire Collection containing effects such as a light and a flash mesh. Place
effects relative to the unit origin (use the collection's Instance Offset).
The effect is added to the shooter, not substituted for it. Optional Replacement
Collection and Action Override control the shooter's pose. Keep source effects
out of the shot. Use active Actions for object, shape-key and light energy
animation; shared material/node animation still follows the scene timeline.

The unit's body center must be inside the evaluated volume. The assigned mesh
must be linked to the scene; its animation, parenting and deformation are
evaluated each simulation frame. Changing the assigned volume takes effect
during preview; rebuild and rebake to update baked results. Leaving, dying or
losing trigger priority cancels the burst. Override Slot can force firing
without a volume. Each range is inclusive Min / Max; equal values are fixed.
Use one Fire state with a Volume Trigger Collection to fire in any of several
volumes; it can also be combined with the single Fire Volume.
First Delay, Shot Frames, Shot Gap and Burst Rest are in frames. Gaps and rests
count inactive frames after a shot or burst. Bursts repeat while triggered.
Each shot restarts the pose and effects at their first frame, plays at the
sampled speed and holds the final pose if the clip ends early. Pause Movement
applies only during shots. Random Seed makes the timing repeatable per unit.
This state controls animation and visibility only; it does not create hits.

ADVANCED FIRE EFFECT VARIANTS
Optionally assign Fire Effect Variants to a Fire state without changing the
existing Fire Collection. Put each variant in a child collection and set its
inclusive Start / End source frames. Import OpenVDB sequences as Volume objects
with Sequence enabled; the range uses the numbered VDB file frames. Animated
mesh caches and object/shape-key Actions are also supported. Each shot chooses
a seeded random variant, places it at the shooter's current world transform,
and plays it once at the shot's sampled Playback Speed. The effect stays in
world space, finishes even if firing stops, then hides. A new shot replaces
the previous effect for that unit; effects do not overlap. Preview, rewind
and bake use the same shot sequence. Keep external VDB/cache files available
when reopening or rendering; shared material animation uses the scene timeline.
Volume-data Actions/drivers are not supported here; animate the object instead.

DEATH EFFECT VARIANTS
For a unit type, choose a Death Effect Variants parent collection. Put each
variant in its own child collection, including all objects imported from one
Alembic or USD file. Set that child's inclusive Start / End source frames in
the unit panel. Each death chooses one child using Random Seed, creates its
effect at the world-space death position and plays it once, holding the last
frame. Source objects should be positioned relative to the intended effect
origin; the effect remains world-aligned and does not follow the falling body.
Imported mesh/transform caches and object/shape-key Actions have independent
per-death clocks. Cache files remain external and must remain accessible when
reopening or rendering the blend. Bake records the effect and its cache clock;
rebake after changing sources, frame ranges or simulation settings. Shared
material/node animation still follows the scene timeline.

LOOK AT TARGETS
Choose one Look At Object, a Look At Collection, or both. Child collections and
nested instances are included. The closest evaluated object origin inside Look
Distance wins. Weight is Look Strength * (1 - distance / Look Distance) **
Look Falloff Power. Look Turn Speed smooths whole-unit yaw toward the target
and back to its travel heading; it does not redirect navigation or aim head
bones. Dead units do not track targets. Targets, parents and constraints are
evaluated each simulation frame and reproduced by rewind and bake.

EXPLOSIONS
In Explosions, use + to add independent blast areas. Assign a closed sphere
or other watertight mesh to Blast Volume; its evaluated position, scale,
parenting and deformation define the affected area. The mesh is only a guide,
not an explosion visual effect; use wire display and disable its render
visibility if desired. All crowd groups are affected.
Enable Detonate on Frame and choose a frame, keyframe Detonate from off to on,
or press Detonate Now to schedule the selected blast at the current frame.
Alternatively assign a Trigger Object and/or Trigger Collection: any evaluated
object origin inside the blast volume detonates it (including at Start Frame).
Nested collection instances are supported. Each entry fires once per reset;
use multiple entries to schedule repeated blasts, even with the same mesh.
Units whose body centers are inside at detonation die and receive an outward
shockwave impulse plus Upward Throw. Shockwave Strength multiplies both
Shockwave Speed and Upward Throw; 1 preserves their configured values, 0
disables the impulse without preventing death. Falloff Power controls distance
attenuation; zero falloff gives uniform strength. Dead bodies can be thrown again.
Enable Use Explosion Die State on a blast to use each unit type's Explosion Die
animation slot. Add it in Animation States (or Add Standard States), then assign
its Replacement Collection and/or Action Override. It plays once from its
beginning at its Playback Speed, then uses Dead or holds its final pose.
With the toggle off, or no collection/Action assigned to Explosion Die, normal
Die is used. Hit deaths remain normal Die. The choice is captured at death;
later blasts can throw corpses again without restarting their death animation.
Bodies follow ballistic gravity and stop at ground contact using their death
collision geometry. This is procedural animation, not rigid-body simulation:
flying bodies do not collide with obstacles or each other. Death states and
death effects still work. Preview, rewind and Bake Keyframes reproduce blasts;
rebake after edits. Detonate Now resimulates preview from Start Frame, but does
not replace an existing bake: rebuild/rebake to update baked animation.

ZOMBIE PILE-UP (WORLD WAR Z STYLE)
Tick the Zombie Pile-Up panel header to enable it globally; each named group
also has its own Climbing toggle (on by default). When a unit is pushed but
cannot advance, pressure builds (faster with higher Climb Strength). A pressured
unit climbs onto the unit in front, then walks over the units beneath it while
they support it. Each climbed unit adds Layer Height * body height, so blocked
crowds stack into piles up to Max Pile Height. Units fall with gravity when
nothing supports them. Climb Strength also reduces body separation while
pressured and scales Climb Speed; zero strength means no climbing.
With Scale Obstacles, a raised unit can cross any obstacle lower than its body
bottom and can stand on top of it. If the path goal is beyond a full wall,
units press straight toward it, so the pile grows until the leading units go
over. Without Scale Obstacles, piles form but obstacles stay solid. Units at the
base of a pile can remain pinned; the group's guide continues once any unit is
close enough to its target. Climbing units select the Climb state (or Jump if
there is no Climb slot) and lean forward by Climb Lean. Piles are 2.5D stacks
of upright bodies, not rigid-body physics. They are deterministic and baked.

CLOSED / LOOPED PATHS
Enable Paint Closed Paths before painting to connect each stroke's end to
its start. This also works with surface projection and Paint Multiple Paths.
For an existing Main / Spawn Path, enable Closed Loop in the paths panel;
for other curves, use Blender's Toggle Cyclic in Curve Edit Mode.
Build / Reset after changing a path. Closed Poly and Bezier splines repeat
continuously, including their closing segment; open paths still stop at the
end. Formation tails wrap around closed paths instead of extending behind
the start. Nearby-path switching supports mixed open and closed paths.
Units steer through the seam without teleporting. Baking records as many
laps as fit within Start Frame to Bake End; it does not add repeating F-curves.

NEARBY PATH SWITCHING
Enable Switch Between Nearby Paths on each desired group. Units spawn at
that group's Main / Spawn Path formation, choose from the nearest reachable
paths inside Path Search Radius, then reconsider every Switch Interval.
Nearest Candidates limits the random choice to the closest N paths, measured
against entire curve segments in XY (not just endpoints). The current path
can be selected again. If no eligible path is near enough, keep the current
path. Selection is seeded per unit by Random Seed and repeats on rewind/bake.
Units join a newly selected path at its nearest point and follow its forward
direction; they steer there normally, without teleporting or crossing walls.
This mode uses independent forward targets and lateral formation spacing;
the shared formation guide/rows relax. Cohesion/alignment apply only to units
in the same group following the same path; separation still applies globally.
Turn switching off to retain the original single-path group formations.
Routes and their navigation area are snapshotted at Build / Reset. Rebuild
after changing path lists, projection surfaces or switching settings.

SCATTER / SPREAD VOLUME
Choose a closed, watertight mesh in Scatter / Spread > Scatter Volume, set
Affected Units (%), and Build / Reset. This is a probability per unit, not an
exact quota: 0% disables scattering; 100% selects every unit. Selection is
made once per build using Random Seed, never rerolled every frame. Unselected
units keep their normal steering (separation from other units still applies).
When a selected living unit's grounded body center enters the volume, it
chooses a randomized reachable exit. Different units take different directions
instead of following the same formation target. Escape steering temporarily
overrides paths, cohesion/alignment and attraction/repulsion; separation,
acceleration, speed limits, slopes, obstacles and hit collisions still apply.
Normal steering resumes after the body clears the volume. Re-entry starts a
new escape, with the same selected subset and a new seeded exit direction.
The scatter mesh is evaluated each frame, including animated transforms,
parents and deformation. Rewinds and bakes reproduce the same choices.
Navigation includes the volume's Start Frame bounds plus Grid Margin. For
large animated sweeps, increase Grid Margin and ensure Ground Mesh covers
the exits. A trapped unit waits and reports a status warning rather than
crossing walls or missing terrain. The scatter volume is a trigger, not an
obstacle: do not also include it in Obstacles or Hit Collections unless that
interaction is intentional. Use wire display/hide in render for the trigger.

NAVIGATION
World Z is up. This is a 2.5D, single-ground-surface simulation, not a navmesh
or rigid-body engine: bridges above tunnels, overhang walking, flying units
and deforming terrain are not supported. Ground and attraction/repulsion fields
are snapshotted at Start Frame on Build / Reset (including modifiers). Rebuild
after editing these or changing settings. Obstacles and hit collections are
evaluated EVERY simulation frame, including animation, parenting, constraints
and modifiers. Obstacle changes refresh blocked cells and cached routes, so
units can reroute and use passages that open again. Navigation bounds remain
fixed at Build / Reset; increase Grid Margin for larger detours. If obstacles
cover the entire grid, units wait with a status warning and resume when it
clears. When a path target is covered, units skip forward to a reachable clear
point and take the shortest grid route there (including slope costs). They do
not return to the skipped section if the obstacle moves away. This also works
across closed-path seams and with nearby-path switching.
If an obstacle moves over a unit, it walks toward the nearest safe grid exit
at the configured speed, rather than teleporting. Recovery can leave existing
overlaps but cannot enter another obstacle, re-enter a cleared obstacle, or
cross missing/too-steep ground. If no straight safe exit exists, the unit waits
and reports a warning. Obstacles do not kill units; use Hit Collections for that.
Duplicate hit memberships at the same transform are tested once.
Skipping frames replays each intervening frame; rewinding
restarts deterministically. Baking uses the same evaluated obstacle/hit animation.
Collision is frame-sampled: very fast obstacles/hit meshes can cross a unit entirely
between frames; increase scene FPS for those shots.
Use closed, outward-facing obstacle/hit mesh volumes
where possible; open surfaces also block within the unit radius.

Grid Cell controls routing detail. Use cells no larger than the smallest unit
radius for tight passages. Grid Margin expands the route/spawn navigation
area; detours outside it are impossible. Grid Cell Limit applies per group and prevents runaway
allocation. If no forward rejoin point is reachable, agents stop rather than
crossing walls.
Single-file compression requires a passage wider than one unit's diameter
plus grid discretization clearance. Formation targets relax around obstacles;
individual collisions use soft separation, not hard rigid-body packing.

Slope Weight/Power control both navigation cost and the CrowdSlope vertex
group generated by Write Slope Weights. Weight 0 is flat, 1 is at/above Max
Slope. The generated group is a visualization/export of the same slope rule,
not an input mask. Terrain slope comes from evaluated face normals; the group
uses original mesh vertex normals. Slope Slowdown controls uphill/downhill
slowdown. Slopes above Max Slope are not walkable.

VERTEX GUIDES
Select a group and assign Vertex Guide to replace its formation. Paths are
ignored by default. Enable Use Path Guidance to add the main path's movement
relative to its start to the animated vertex positions. For nearby path
switching, each unit follows the displacement of its own chosen path.
Build creates one unit per evaluated vertex in index order. Unit counts act
as relative weights. Keep vertex count and order stable during animation.
Animate the mesh transform, parent or deformation to lead the units. Ground
Mesh projects slots onto walkable terrain. Without ground, vertex Z supplies
the height. Routing is horizontal, using the first vertex's starting elevation
for the grid. Speed and Formation Strength control pursuit. Obstacle Clearance
adds room to yield and return; Look At, states and scatter still apply. Flocking
and separation can shift units off their slots. Clear the guide for path-only mode.

CUSTOM FORMATIONS (PATHS)
Assign a mesh: each vertex is one slot, scaled relative to the mesh origin,
using mesh-local XY (+Y forward); Z is ignored. Vertices cycle in successive
rows if there are more units than slots. Formation Spacing scales the shape.
Ring/grid/wedge shapes are generated automatically. In bottlenecks, slots
blend into a trail behind the guide and expand again when space permits.
Each group has its own guide, formation slots and navigation. Flocking
cohesion/alignment stay within a group; separation also avoids other groups.
Motion, formation, terrain and field settings are shared across groups.
Remove unused empty named groups before building. An empty Default Crowd
is ignored, so named groups can be used without a default route.

DEAD BODY COLLISION
For each unit type, Visible Geometry follows the evaluated animation. Choose
Collision Body to use a separate mesh, or Separated Collision Meshes to test
each mesh in a collection independently. The highest required lift supports
the entire fallen unit. These options affect death grounding only, not hits,
navigation or living units. Place proxies in unit space (+Y forward, feet at
the origin); collection instance offsets are respected.

Setup Separated Collision Meshes snapshots the selected unit type's source
collection at the current frame, including nested instances and modifiers.
Each disconnected surface becomes an editable wire object in a new non-rendering
collection. Originals and previous setups are preserved. Edit or simplify the
proxies, then Build / Reset Crowd. Custom proxies follow the unit root, not its
individual bones; use Visible Geometry for changing death poses.

NOTES
Random Seed makes replay deterministic. Hops have per-unit phase, height,
frequency, lean and yaw variation, aligned to the terrain and travel heading.
Hits use swept, sampled body spheres against all selected hit meshes; dead units
stop steering and fall over. At death, a downward ray from the airborne
position finds Ground Mesh directly, without navigation's slope/obstacle
filters. Jump height is preserved at impact, then gravity (9.81 units/s^2)
lowers the unit until its evaluated model geometry contacts the ground. Fall
Duration controls the tilt; descent can continue after the tilt finishes.
Contact corrects both upward penetration and downward gaps, including
triangle interiors, slopes and bumps. Instance offsets and nested collection
transforms are included. Body Radius/Height still control navigation/hits,
but do not enlarge the contact shape when model geometry is available.
Non-mesh objects use individual bounds. Fall Ground Clearance adds a
contact margin. Without ground, the cursor plane is used. If the assigned
ground has no surface under the dying unit's footprint, it keeps falling and
reports a warning rather than hovering on an imaginary floor.
Contact is applied at simulated frames, not continuous rigid-body
physics. This is a stylized fall, not ragdoll or corpse-to-corpse collision.
Plain instances share source animation; Animation States enable independent
per-unit Action playback. Start with tens/hundreds of units (fewer with private
state rigs). Python grid searches and collision
queries are CPU work; this is not intended for tens of thousands of agents.
Saving a .blend preserves settings, unit instances, painted route and baked
keys. Unbaked preview state is rebuilt on demand, not serialized. Undo/load
discard the in-memory simulation; Live Preview rebuilds it automatically on
the next timeline change. Generated unbaked instances are replaced, as on
Build / Reset. Baked animation is never replaced automatically: use Build /
Reset explicitly to discard a bake and return to live simulation.
"""

bl_info = {
    "name": "Crowd Trails",
    "author": "Copilot",
    "version": (1, 6, 0),
    "blender": (5, 2, 0),
    "location": "View3D > Sidebar > Crowd",
    "description": "Paint crowd paths, navigate terrain, flock, form shapes and fall",
    "category": "Animation",
}

import heapq
import math
import random
import traceback
import uuid
from collections import OrderedDict, defaultdict
from contextlib import contextmanager

import bpy
from bpy.app.handlers import persistent
from bpy.props import (
    BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
    IntProperty, IntVectorProperty, PointerProperty, StringProperty,
)
from bpy_extras import view3d_utils
from mathutils import Euler, Matrix, Quaternion, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import interpolate_bezier


_SIMULATIONS = {}
_BUSY = False
_UP = Vector((0.0, 0.0, 1.0))
_FORWARD = Vector((0.0, 1.0, 0.0))
_X_AXIS = Vector((1.0, 0.0, 0.0))
_NEIGHBORS = ((1, 0), (-1, 0), (0, 1), (0, -1),
              (1, 1), (-1, 1), (1, -1), (-1, -1))
_BOX_FACES = ((0, 2, 6, 4), (1, 5, 7, 3), (0, 4, 5, 1),
              (2, 3, 7, 6), (0, 1, 3, 2), (4, 6, 7, 5))
_BOX_TRIANGLES = tuple(tri for a, b, c, d in _BOX_FACES for tri in ((a, b, c), (a, c, d)))
_STATES = ("IDLE", "WALK", "RUN", "JUMP", "FIGHT", "DIE", "DEAD", "LOOK_AROUND", "CLIMB",
           "FIRE", "EXPLOSION_DIE", "CUSTOM")
# Stored enum numbers stay stable for files saved before CLIMB existed.
_STATE_NUMBERS = {"CUSTOM": 8, "CLIMB": 9, "FIRE": 10, "EXPLOSION_DIE": 11}
_STATE_ITEMS = [(name, "Fire / Shoot" if name == "FIRE" else name.replace("_", " ").title(),
                 "", _STATE_NUMBERS.get(name, index))
                for index, name in enumerate(_STATES)]
_FIRE_RANGES = ("first_delay", "burst_count", "shot_frames", "shot_gap", "burst_rest", "shot_speed")


@contextmanager
def suspend_preview():
    global _BUSY
    previous = _BUSY
    _BUSY = True
    try:
        yield
    finally:
        _BUSY = previous


def flat(vector):
    return Vector((vector.x, vector.y, 0.0))


def limited(vector, maximum):
    return vector.normalized() * maximum if vector.length > maximum else vector


def slope_weight(angle, maximum, power):
    return min(1.0, max(0.0, angle / max(maximum, 0.001))) ** power


def mesh_poll(self, obj):
    return obj.type == "MESH"


def curve_poll(self, obj):
    return obj.type == "CURVE"


class MeshSurface:
    """World-space triangle queries, so non-uniform object scale is respected."""

    def __init__(self, obj, depsgraph, world_matrix=None):
        evaluated = obj.evaluated_get(depsgraph)
        mesh = evaluated.to_mesh()
        try:
            mesh.calc_loop_triangles()
            matrix = evaluated.matrix_world if world_matrix is None else world_matrix
            points = [matrix @ v.co for v in mesh.vertices]
            triangles = [tuple(t.vertices) for t in mesh.loop_triangles]
            if not triangles:
                raise ValueError(f"Mesh '{obj.name}' has no faces")
            self.tree = BVHTree.FromPolygons(points, triangles, all_triangles=True)
            self.vertices = points
            self.triangles = triangles
            self.low = Vector(tuple(min(p[i] for p in points) for i in range(3)))
            self.high = Vector(tuple(max(p[i] for p in points) for i in range(3)))
            self.center = (self.low + self.high) * 0.5
        finally:
            evaluated.to_mesh_clear()

    def ground(self, x, y):
        origin = Vector((x, y, self.high.z + 1.0))
        point, normal, _, _ = self.tree.ray_cast(
            origin, -_UP, self.high.z - self.low.z + 2.0
        )
        if point is None:
            return None
        angle = math.acos(max(-1.0, min(1.0, normal.dot(_UP))))
        return point, normal, angle

    def inside(self, point):
        if any(point[i] < self.low[i] or point[i] > self.high[i] for i in range(3)):
            return False
        # A non-axis ray avoids most shared-edge ambiguities of boxes.
        direction = Vector((0.8273, 0.3911, 0.4047)).normalized()
        remaining = (self.high - self.low).length + 1.0
        origin = point.copy()
        hits = 0
        while remaining > 0.0:
            location, _, _, distance = self.tree.ray_cast(origin, direction, remaining)
            if location is None:
                break
            hits += 1
            advance = distance + 1e-5
            origin += direction * advance
            remaining -= advance
        return hits % 2 == 1

    def touches(self, point, radius):
        if any(point[i] < self.low[i] - radius or
               point[i] > self.high[i] + radius for i in range(3)):
            return False
        nearest = self.tree.find_nearest(point, radius)
        return nearest[0] is not None or self.inside(point)

    def body_touches(self, position, radius, height):
        count = max(1, math.ceil(max(0.0, height - 2 * radius) / radius))
        top = max(radius, height - radius)
        return any(self.touches(position + _UP * (radius + (top - radius) * i / count),
                                radius) for i in range(count + 1))

    def swept_body(self, start, end, radius, height):
        steps = max(1, math.ceil((end - start).length / (radius * 0.5)))
        for i in range(steps + 1):
            point = start.lerp(end, i / steps)
            if self.body_touches(point, radius, height):
                return point
        return None

    def force(self, position, radius, strength, power, repel=False):
        nearest, normal, _, distance = self.tree.find_nearest(position)
        if nearest is None or distance >= radius:
            return Vector()
        inside = self.inside(position)
        delta = nearest - position
        if delta.length < 1e-6:
            delta = -normal
        if repel:
            delta = delta if inside else -delta
        elif inside:
            return Vector()
        delta = flat(delta)
        if delta.length < 1e-6:
            return Vector()
        weight = 1.0 if inside else (1.0 - distance / radius) ** power
        return delta.normalized() * strength * weight


def box_corners(low, high):
    return [Vector((x, y, z)) for x in (low[0], high[0])
            for y in (low[1], high[1]) for z in (low[2], high[2])]


def collection_geometry(collection, depsgraph, transform=None, ancestors=frozenset()):
    if collection in ancestors:
        raise ValueError("Unit collections contain a circular instance reference")
    if transform is None:
        transform = Matrix.Identity(4)
    transform = transform @ Matrix.Translation(-collection.instance_offset)
    for obj in collection.all_objects:
        evaluated = obj.evaluated_get(depsgraph)
        matrix = transform @ evaluated.matrix_world
        if obj.instance_type == "COLLECTION" and obj.instance_collection:
            yield from collection_geometry(obj.instance_collection, depsgraph, matrix,
                                           ancestors | {collection})
        elif obj.type in {"MESH", "CURVE", "SURFACE", "META", "FONT", "VOLUME", "CURVES"}:
            yield evaluated, matrix


def mesh_contact_shape(mesh, matrix):
    points, triangles = [], []
    mesh.calc_loop_triangles()
    # Loose vertices are not part of the rendered surface.
    indices = {}
    for face in mesh.loop_triangles:
        triangle = []
        for index in face.vertices:
            if index not in indices:
                indices[index] = len(points)
                points.append(matrix @ mesh.vertices[index].co)
            triangle.append(indices[index])
        triangles.append(triangle)
    return points, triangles


def contact_geometry(unit, depsgraph, visual=None):
    if unit.death_collision == "BODY":
        if not unit.collision_body:
            raise ValueError(f"{unit.collection.name}: assign a Collision Body mesh")
        body = unit.collision_body.evaluated_get(depsgraph)
        geometry = [(body, body.matrix_world)]
    elif unit.death_collision == "PARTS":
        if not unit.collision_parts:
            raise ValueError(f"{unit.collection.name}: assign or set up Separated Collision Meshes")
        geometry = collection_geometry(unit.collision_parts, depsgraph)
    elif visual:
        inverse = visual.root.evaluated_get(depsgraph).matrix_world.inverted_safe()
        geometry = [(obj, inverse @ obj.matrix_world)
                    for obj in (item.evaluated_get(depsgraph) for item in visual.geometry)]
    else:
        geometry = collection_geometry(unit.collection, depsgraph)
    shapes = []
    for evaluated, matrix in geometry:
        if evaluated.type == "MESH":
            points, triangles = mesh_contact_shape(evaluated.data, matrix)
            if triangles:
                shapes.append((points, triangles))
        elif unit.death_collision == "AUTO":
            corners = box_corners(evaluated.bound_box[0], evaluated.bound_box[6])
            shapes.append(([matrix @ corner for corner in corners], _BOX_TRIANGLES))
    if shapes:
        return shapes
    if unit.death_collision != "AUTO":
        raise ValueError(f"{unit.collection.name}: death collision requires a mesh with faces")
    corners = box_corners((-unit.radius, -unit.radius, 0),
                          (unit.radius, unit.radius, max(unit.height, unit.radius * 2)))
    return [(corners, _BOX_TRIANGLES)]


def clip_to_triangle(polygon, triangle):
    """Clip a polygon to a clockwise triangle in XY, retaining its Z."""
    for a, b in zip(triangle, triangle[1:] + triangle[:1]):
        if not polygon:
            break
        edge = b - a

        def side(point):
            return edge.x * (point.y - a.y) - edge.y * (point.x - a.x)

        clipped = []
        previous = polygon[-1]
        previous_side = side(previous)
        for point in polygon:
            current_side = side(point)
            if (previous_side <= 0) != (current_side <= 0):
                clipped.append(previous.lerp(point, previous_side / (previous_side - current_side)))
            if current_side <= 0:
                clipped.append(point)
            previous, previous_side = point, current_side
        polygon = clipped
    return polygon


class GroundContact:
    """Vertical contact between evaluated model and terrain triangles."""

    def __init__(self, terrain, plane):
        self.terrain = terrain
        self.plane = plane
        self.cells = None

    def lift(self, corners, clearance):
        return self.mesh_lift(corners, _BOX_TRIANGLES, clearance)

    def mesh_lift(self, points, triangles, clearance):
        """Signed vertical correction, or None when the footprint misses terrain."""
        lowest = min(points, key=lambda point: point.z)
        if self.terrain is None:
            return self.plane + clearance - lowest.z
        terrain = self.terrain
        # On a level floor the lowest vertex already proves the maximum correction.
        hit = terrain.ground(lowest.x, lowest.y)
        if hit and abs(hit[0].z - terrain.high.z) < 1e-6:
            return hit[0].z + clearance - lowest.z
        if self.cells is None:
            self.cell = max(0.25, max(terrain.high.x - terrain.low.x,
                                      terrain.high.y - terrain.low.y) / 64)
            self.cells = defaultdict(list)
            for index, face in enumerate(terrain.triangles):
                vertices = [terrain.vertices[i] for i in face]
                for key in self.covered_cells(vertices):
                    self.cells[key].append(index)
        candidates = {index for key in self.covered_cells(points)
                      for index in self.cells.get(key, ())}
        lift = hit[0].z + clearance - lowest.z if hit else -math.inf
        for index in candidates:
            triangle = [terrain.vertices[i] for i in terrain.triangles[index]]
            a, b, c = triangle
            normal = (b - a).cross(c - a)
            if abs(normal.z) < 1e-10:
                continue
            if normal.z > 0:
                triangle.reverse()
            ceiling = max(a.z, b.z, c.z) + clearance
            if ceiling - lowest.z <= lift:
                continue
            for i, j, k in triangles:
                if ceiling - min(points[i].z, points[j].z, points[k].z) <= lift:
                    continue
                polygon = clip_to_triangle([points[i], points[j], points[k]], triangle)
                for point in polygon:
                    floor = a.z - (normal.x * (point.x - a.x) +
                                   normal.y * (point.y - a.y)) / normal.z
                    lift = max(lift, floor + clearance - point.z)
        return lift if lift != -math.inf else None

    def covered_cells(self, points):
        xmin = math.floor(min(p.x for p in points) / self.cell)
        xmax = math.floor(max(p.x for p in points) / self.cell)
        ymin = math.floor(min(p.y for p in points) / self.cell)
        ymax = math.floor(max(p.y for p in points) / self.cell)
        return ((x, y) for x in range(xmin, xmax + 1) for y in range(ymin, ymax + 1))


class Route:
    def __init__(self, points, cyclic=False):
        self.cyclic = cyclic
        self.points = [Vector(points[0])]
        for point in points[1:]:
            if flat(Vector(point) - self.points[-1]).length > 1e-5:
                self.points.append(Vector(point))
        if len(self.points) < 2:
            raise ValueError("The path must contain at least two different XY positions")
        if cyclic:
            if flat(self.points[-1] - self.points[0]).length > 1e-5:
                self.points.append(self.points[0].copy())
            else:
                self.points[-1] = self.points[0].copy()
        self.lengths = [0.0]
        for a, b in zip(self.points, self.points[1:]):
            self.lengths.append(self.lengths[-1] + flat(b - a).length)
        self.length = self.lengths[-1]

    @classmethod
    def from_object(cls, obj):
        if obj is None or obj.type != "CURVE":
            raise ValueError("Paint a path or select a curve first")
        if len(obj.data.splines) != 1:
            raise ValueError("The path must have exactly one spline")
        spline = obj.data.splines[0]
        if spline.type == "BEZIER":
            points = []
            controls = list(spline.bezier_points)
            if spline.use_cyclic_u and controls:
                controls.append(controls[0])
            for a, b in zip(controls, controls[1:]):
                segment = interpolate_bezier(a.co, a.handle_right, b.handle_left, b.co,
                                             max(4, spline.resolution_u + 1))
                points.extend(segment if not points else segment[1:])
        elif spline.type == "POLY":
            points = [p.co.xyz for p in spline.points]
        else:
            raise ValueError("Convert the route to a Poly or Bezier spline")
        if len(points) < 2:
            raise ValueError("The path needs at least two points")
        return cls([obj.matrix_world @ point for point in points], spline.use_cyclic_u)

    def sample(self, distance):
        if self.cyclic:
            distance %= self.length
        if distance < 0.0:
            direction = flat(self.points[1] - self.points[0]).normalized()
            return self.points[0] + direction * distance, direction
        for i in range(1, len(self.points)):
            if distance <= self.lengths[i]:
                a, b = self.points[i - 1:i + 1]
                factor = (distance - self.lengths[i - 1]) / (
                    self.lengths[i] - self.lengths[i - 1])
                return a.lerp(b, factor), flat(b - a).normalized()
        return self.points[-1].copy(), flat(self.points[-1] - self.points[-2]).normalized()

    def nearest(self, position):
        best_distance = math.inf
        best_progress = 0.0
        for i, (a, b) in enumerate(zip(self.points, self.points[1:])):
            delta = flat(b - a)
            factor = min(1.0, max(0.0, flat(position - a).dot(delta) / delta.length_squared))
            distance = flat(position - a.lerp(b, factor)).length
            if distance < best_distance:
                best_distance = distance
                best_progress = self.lengths[i] + delta.length * factor
        return best_progress, best_distance


def formation_slots(settings, count):
    spacing = settings.spacing
    if settings.formation == "CUSTOM":
        obj = settings.formation_mesh
        if obj is None or not obj.data.vertices:
            raise ValueError("Custom formation requires a mesh with vertices")
        shape = [(v.co.x * obj.scale.x * spacing, v.co.y * obj.scale.y * spacing)
                 for v in obj.data.vertices]
        depth = max(y for _, y in shape) - min(y for _, y in shape) + spacing
        return [Vector((shape[i % len(shape)][0],
                        shape[i % len(shape)][1] - (i // len(shape)) * depth, 0))
                for i in range(count)]
    if settings.formation == "RING":
        radius = max(spacing, count * spacing / (2 * math.pi))
        return [Vector((math.cos(i * math.tau / count) * radius,
                        math.sin(i * math.tau / count) * radius - radius, 0))
                for i in range(count)]
    if settings.formation == "WEDGE":
        return [Vector((0 if i == 0 else ((i + 1) // 2) * spacing * (-1 if i % 2 else 1),
                        -((i + 1) // 2) * spacing, 0)) for i in range(count)]
    columns = 1 if settings.formation == "LINE" else settings.columns
    return [Vector((((i % columns) - (min(columns, count) - 1) / 2) * spacing,
                    -(i // columns) * spacing, 0)) for i in range(count)]


class Navigation:
    def __init__(self, settings, route, slots, terrain, obstacles, radius, height, z,
                 extra_routes=(), extra_bounds=()):
        self.settings = settings
        self.terrain = terrain
        self.obstacles = obstacles
        self.radius = radius
        self.height = height
        self.z = z
        self.cell = settings.grid_cell
        self.vertex_mode = route is None
        if route is None:
            self.build_grid(list(slots) + list(extra_bounds), settings.grid_margin)
            return
        # Include the trail behind the start without padding every side by its length.
        tail = min(slot.y for slot in slots)
        if settings.compress:
            tail = min(tail, -(len(slots) - 1) * settings.spacing)
        bounds = route.points + [route.sample(tail)[0]]
        bounds += [point for extra in extra_routes for point in extra.points]
        bounds += list(extra_bounds)
        margin = settings.grid_margin + max(abs(slot.x) for slot in slots)
        self.build_grid(bounds, margin)

    def build_grid(self, bounds, margin):
        settings = self.settings
        self.x = math.floor((min(p.x for p in bounds) - margin) / self.cell) * self.cell
        self.y = math.floor((min(p.y for p in bounds) - margin) / self.cell) * self.cell
        self.nx = math.ceil((max(p.x for p in bounds) + margin - self.x) / self.cell) + 1
        self.ny = math.ceil((max(p.y for p in bounds) + margin - self.y) / self.cell) + 1
        if self.nx * self.ny > settings.grid_limit:
            raise ValueError(f"Navigation needs {self.nx * self.ny:,} cells (limit "
                             f"{settings.grid_limit:,}); increase Grid Cell, reduce "
                             "Margin/count/spacing, or raise Grid Cell Limit")
        self.ground_nodes = {}
        self.edges = {}
        self.flows = OrderedDict()
        for y in range(self.ny):
            for x in range(self.nx):
                sample = self.ground_sample(self.x + x * self.cell, self.y + y * self.cell)
                if sample is not None:
                    self.ground_nodes[(x, y)] = sample
        self.update_obstacles(self.obstacles)
        if not self.nodes and not self.vertex_mode:
            raise ValueError("No walkable ground: check terrain, slopes and obstacle sizes")

    def update_obstacles(self, obstacles):
        self.obstacles = obstacles
        self.nodes = {
            key: sample for key, sample in self.ground_nodes.items()
            if not any(ob.body_touches(sample[0], self.radius, self.height) for ob in obstacles)
        }
        # Thin moving walls can change edge clearance without blocking any grid nodes.
        self.edges.clear()
        self.flows.clear()

    def ground_sample(self, x, y):
        if self.terrain:
            hit = self.terrain.ground(x, y)
            if hit is None:
                return None
            point, normal, angle = hit
        else:
            point, normal, angle = Vector((x, y, self.z)), _UP.copy(), 0.0
        if angle > self.settings.max_slope:
            return None
        return point, normal, slope_weight(angle, self.settings.max_slope,
                                           self.settings.slope_power)

    def sample(self, x, y, lift=0.0):
        sample = self.ground_sample(x, y)
        if sample is None or any(ob.body_touches(sample[0] + _UP * lift, self.radius, self.height)
                                 for ob in self.obstacles):
            return None
        return sample

    def key(self, point):
        return (round((point.x - self.x) / self.cell),
                round((point.y - self.y) / self.cell))

    def nearest(self, point):
        key = self.key(point)
        if key in self.nodes:
            return key
        return min(self.nodes, key=lambda k: flat(self.nodes[k][0] - point).length_squared)

    def connected(self, a, b):
        if b not in self.nodes:
            return False
        dx, dy = b[0] - a[0], b[1] - a[1]
        if dx and dy and ((a[0] + dx, a[1]) not in self.nodes or
                          (a[0], a[1] + dy) not in self.nodes):
            return False
        pa, pb = self.nodes[a][0], self.nodes[b][0]
        horizontal = flat(pb - pa).length
        if abs(pb.z - pa.z) > math.tan(self.settings.max_slope) * horizontal + 1e-5:
            return False
        if not self.terrain and not self.obstacles:
            return True
        edge = (a, b) if a < b else (b, a)
        if edge not in self.edges:
            destination, _ = self.move(pa, flat(pb - pa))
            self.edges[edge] = (destination - pb).length < 1e-4
        return self.edges[edge]

    def flow(self, goal):
        if goal in self.flows:
            self.flows.move_to_end(goal)
            return self.flows[goal]
        distances = {goal: 0.0}
        next_node = {}
        heap = [(0.0, goal)]
        while heap:
            cost, key = heapq.heappop(heap)
            if cost > distances[key]:
                continue
            for dx, dy in _NEIGHBORS:
                other = (key[0] + dx, key[1] + dy)
                if not self.connected(key, other):
                    continue
                weight = (self.nodes[key][2] + self.nodes[other][2]) * 0.5
                step = self.cell * math.hypot(dx, dy) * (1 + self.settings.slope_cost * weight)
                total = cost + step
                if total < distances.get(other, math.inf):
                    distances[other] = total
                    next_node[other] = key
                    heapq.heappush(heap, (total, other))
        self.flows[goal] = next_node
        if len(self.flows) > 64:
            self.flows.popitem(last=False)
        return next_node

    def steer(self, position, target):
        if self.vertex_mode:
            delta = flat(target - position)
            if not self.terrain and not self.obstacles:
                return delta
            # Avoid a full flow field per vertex on a clear, level approach.
            destination, _ = self.move(position, delta)
            if (destination - position - delta).length < 1e-4:
                return delta
        if not self.nodes:
            return Vector()
        source, goal = self.nearest(position), self.nearest(target)
        if source == goal:
            # Exact slots are allowed only if the ground there is walkable.
            exact = self.sample(target.x, target.y)
            return flat((exact[0] if exact else self.nodes[goal][0]) - position)
        next_key = self.flow(goal).get(source)
        if next_key is None:
            return Vector()
        waypoint = self.nodes[next_key][0]
        destination, _ = self.move(position, flat(waypoint - position))
        if flat(destination - waypoint).length > 1e-4 or (
                self.terrain and abs(destination.z - waypoint.z) > 1e-4):
            waypoint = self.nodes[source][0]
        return flat(waypoint - position)

    def forward_target(self, route, progress, position, lateral):
        def point_at(distance):
            point, heading = route.sample(distance)
            return point + heading.cross(_UP) * lateral

        target = point_at(progress)
        ground = self.ground_sample(target.x, target.y)
        if not self.nodes or ground is None or not self.overlaps(ground[0]):
            return progress, target
        source = self.nearest(position)
        reachable = self.flow(source)
        end = progress + route.length if route.cyclic else route.length
        distance = progress
        while distance < end:
            distance = min(end, distance + self.cell * 0.5)
            point = point_at(distance)
            key = self.key(point)
            if key not in self.nodes or (key != source and key not in reachable):
                continue
            destination, _ = self.move(self.nodes[key][0], flat(point - self.nodes[key][0]))
            if flat(destination - point).length < 1e-4:
                return distance, point
        return progress, target

    def overlaps(self, point, lift=0.0):
        return {ob for ob in self.obstacles
                if ob.body_touches(point + _UP * lift, self.radius, self.height)}

    def escape_target(self, position):
        candidates = sorted(self.nodes, key=lambda key:
                            flat(self.nodes[key][0] - position).length_squared)
        for key in candidates:
            target = self.nodes[key][0]
            if self.vertex_mode and not self.terrain:
                target = Vector((target.x, target.y, position.z))
                if self.overlaps(target):
                    continue
            destination, _ = self.move(position, flat(target - position), escaping=True)
            if (destination - target).length < 1e-4:
                return target
        return None

    def corridor(self, center, right, width):
        if self.sample(center.x, center.y) is None:
            return 0.0
        distances = []
        step = self.cell * 0.5
        for sign in (-1, 1):
            distance = step
            while distance < width + step:
                p = center + right * distance * sign
                if self.sample(p.x, p.y) is None:
                    break
                distance += step
            distances.append(max(0.0, distance - step))
        return min(distances)

    def move(self, start, delta, escaping=False, lift=0.0):
        steps = max(1, math.ceil(delta.length / min(self.cell * 0.4, self.radius * 0.5)))
        position = start.copy()
        free_height = self.vertex_mode and not self.terrain
        offset = start.z - self.z if free_height else 0.0
        sample = self.sample(start.x, start.y, lift + offset)
        allowed = self.overlaps(start, lift) if escaping else set()
        for _ in range(steps):
            proposal = position + delta / steps
            key = self.key(proposal)
            hit = None
            if key in self.ground_nodes:
                if free_height:
                    offset = proposal.z - self.z
                hit = (self.ground_sample(proposal.x, proposal.y) if escaping else
                       self.sample(proposal.x, proposal.y, lift + offset))
            if hit is None:
                break
            if free_height:
                hit[0].z = proposal.z
            if escaping:
                touching = self.overlaps(hit[0], lift)
                if not touching.issubset(allowed):
                    break
                # Only leave existing overlaps; never enter another obstacle or re-enter one.
                allowed.intersection_update(touching)
            horizontal = flat(hit[0] - position).length
            if not free_height and abs(hit[0].z - position.z) > (
                    math.tan(self.settings.max_slope) * horizontal + 1e-5):
                break
            position = hit[0]
            sample = hit
        return position, sample


class CROWD_PG_state(bpy.types.PropertyGroup):
    kind: EnumProperty(name="State", items=_STATE_ITEMS, default="IDLE")
    name: StringProperty(name="Custom State Name", default="Unique")
    collection: PointerProperty(name="Replacement Collection", type=bpy.types.Collection)
    action: PointerProperty(name="Action Override", type=bpy.types.Action)
    action_object: PointerProperty(name="Source Rig / Object", type=bpy.types.Object)
    action_slot: StringProperty(name="Action Slot",
                               description="Slot identifier; blank selects the matching or only slot")
    rate: FloatProperty(name="Playback Speed", default=1.0, min=0.01)
    loop: BoolProperty(name="Loop", default=True)
    trigger_object: PointerProperty(name="Trigger Object", type=bpy.types.Object)
    trigger_collection: PointerProperty(name="Trigger Collection", type=bpy.types.Collection)
    volume_collection: PointerProperty(
        name="Volume Trigger Collection", type=bpy.types.Collection,
        description="Trigger when the unit center enters any closed mesh in this collection")
    trigger_distance: FloatProperty(name="Trigger Distance", default=3.0, min=0.01,
                                   subtype="DISTANCE")
    priority: IntProperty(name="Trigger Priority", default=0)
    stop_movement: BoolProperty(name="Pause Movement", default=True)
    fire_volume: PointerProperty(name="Fire Volume", type=bpy.types.Object, poll=mesh_poll,
                                 description="Fire while the unit center is inside this closed mesh")
    fire_collection: PointerProperty(name="Fire Collection", type=bpy.types.Collection,
                                     description="Extra effects shown only during each shot")
    fire_variants: PointerProperty(
        name="Fire Effect Variants", type=bpy.types.Collection,
        description="Child collections are random, world-space effects started by each shot")
    first_delay: IntVectorProperty(name="First Delay", size=2, default=(0, 6), min=0)
    burst_count: IntVectorProperty(name="Shots per Burst", size=2, default=(1, 4), min=1)
    shot_frames: IntVectorProperty(name="Shot Frames", size=2, default=(2, 4), min=1)
    shot_gap: IntVectorProperty(name="Shot Gap", size=2, default=(1, 3), min=0)
    burst_rest: IntVectorProperty(name="Burst Rest", size=2, default=(12, 36), min=0)
    shot_speed: FloatVectorProperty(name="Playback Speed", size=2, default=(0.9, 1.1), min=0.01)


class CROWD_PG_unit(bpy.types.PropertyGroup):
    collection: PointerProperty(name="Unit Collection", type=bpy.types.Collection)
    death_collision: EnumProperty(name="Dead Body Collision", items=[
        ("AUTO", "Visible Geometry", "Follow the current evaluated pose"),
        ("BODY", "Collision Body", "Use one separate mesh in unit space for ground contact"),
        ("PARTS", "Separated Collision Meshes", "Test each mesh in the collision collection"),
    ], default="AUTO")
    collision_body: PointerProperty(name="Collision Body", type=bpy.types.Object, poll=mesh_poll)
    collision_parts: PointerProperty(name="Collision Meshes", type=bpy.types.Collection)
    death_effects: PointerProperty(
        name="Death Effect Variants", type=bpy.types.Collection,
        description="Each child collection is one randomly chosen death effect variant")
    count: IntProperty(name="Count", default=12, min=1, max=2000)
    radius: FloatProperty(name="Body Radius", default=0.25, min=0.02, subtype="DISTANCE")
    height: FloatProperty(name="Body Height", default=1.0, min=0.04, subtype="DISTANCE")
    scale: FloatProperty(name="Scale", default=1.0, min=0.01)
    states: CollectionProperty(type=CROWD_PG_state)
    state_index: IntProperty(default=0)
    state_override: IntProperty(name="Override Slot (0 = Auto)", default=0, min=0,
                               description="Keyframe this number; slots are numbered from 1")
    idle_speed: FloatProperty(name="Idle Below Speed", default=0.05, min=0.0)
    run_speed: FloatProperty(name="Run Above Speed", default=2.5, min=0.01)
    animation_phase: FloatProperty(name="Loop Phase Variation", default=0.25, min=0.0, max=1.0)


class CROWD_PG_path(bpy.types.PropertyGroup):
    object: PointerProperty(name="Path", type=bpy.types.Object, poll=curve_poll)


class CROWD_PG_hit_collection(bpy.types.PropertyGroup):
    collection: PointerProperty(name="Hit Collection", type=bpy.types.Collection)


class CROWD_PG_explosion(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", default="Explosion")
    volume: PointerProperty(name="Blast Volume", type=bpy.types.Object, poll=mesh_poll)
    use_frame: BoolProperty(name="Detonate on Frame", default=False)
    frame: IntProperty(name="Detonation Frame", default=25)
    detonate: BoolProperty(name="Detonate", default=False,
                           description="Keyframe off then on; each entry fires once per reset")
    trigger_object: PointerProperty(name="Trigger Object", type=bpy.types.Object)
    trigger_collection: PointerProperty(name="Trigger Collection", type=bpy.types.Collection)
    strength: FloatProperty(name="Shockwave Speed", default=8.0, min=0.0,
                             description="Outward launch speed in Blender units per second")
    shockwave_strength: FloatProperty(
        name="Shockwave Strength", default=1.0, min=0.0,
        description="Multiplier for outward speed and upward throw; zero disables throw, not death")
    lift: FloatProperty(name="Upward Throw", default=5.0, min=0.0)
    falloff: FloatProperty(name="Falloff Power", default=1.0, min=0.0,
                           description="Reduce throw with distance from the blast center; zero is uniform")
    use_death_state: BoolProperty(
        name="Use Explosion Die State", default=False,
        description="Use the unit's assigned Explosion Die animation; otherwise use normal Die")


class CROWD_PG_group(bpy.types.PropertyGroup):
    name: StringProperty(name="Group Name", default="Group")
    vertex_guide: PointerProperty(name="Vertex Guide", type=bpy.types.Object, poll=mesh_poll,
                                  description="One unit per animated mesh vertex")
    guide_paths: BoolProperty(name="Use Path Guidance", default=False,
                              description="Add path movement to the animated vertex positions")
    guide_clearance: FloatProperty(name="Obstacle Clearance", default=0.35, min=0, subtype="DISTANCE",
                                    description="Extra space around obstacles for vertex-guided units")
    path: PointerProperty(name="Group Path", type=bpy.types.Object, poll=curve_poll)
    units: CollectionProperty(type=CROWD_PG_unit)
    unit_index: IntProperty(default=0)
    paths: CollectionProperty(type=CROWD_PG_path)
    path_index: IntProperty(default=0)
    random_paths: BoolProperty(name="Switch Between Nearby Paths", default=False)
    nearest_paths: IntProperty(name="Nearest Candidates", default=3, min=1, max=100)
    path_radius: FloatProperty(name="Path Search Radius", default=3.0, min=0.05, subtype="DISTANCE")
    switch_interval: FloatProperty(name="Switch Interval (Seconds)", default=2.0, min=0.1)
    zombie_climb: BoolProperty(name="Zombie Climbing", default=True,
                               description="Let this group pile up when global Zombie Pile-Up is on")


class CROWD_PG_settings(bpy.types.PropertyGroup):
    vertex_guide: PointerProperty(name="Vertex Guide", type=bpy.types.Object, poll=mesh_poll,
                                  description="One unit per animated mesh vertex")
    guide_paths: BoolProperty(name="Use Path Guidance", default=False,
                              description="Add path movement to the animated vertex positions")
    guide_clearance: FloatProperty(name="Obstacle Clearance", default=0.35, min=0, subtype="DISTANCE",
                                    description="Extra space around obstacles for vertex-guided units")
    units: CollectionProperty(type=CROWD_PG_unit)
    unit_index: IntProperty(default=0)
    groups: CollectionProperty(type=CROWD_PG_group)
    group_index: IntProperty(default=-1, min=-1)
    output: PointerProperty(type=bpy.types.Collection)
    owner_id: StringProperty()
    path: PointerProperty(name="Crowd Path", type=bpy.types.Object, poll=curve_poll)
    paths: CollectionProperty(type=CROWD_PG_path)
    path_index: IntProperty(default=0)
    random_paths: BoolProperty(name="Switch Between Nearby Paths", default=False)
    nearest_paths: IntProperty(name="Nearest Candidates", default=3, min=1, max=100)
    path_radius: FloatProperty(name="Path Search Radius", default=3.0, min=0.05, subtype="DISTANCE")
    switch_interval: FloatProperty(name="Switch Interval (Seconds)", default=2.0, min=0.1)
    ground: PointerProperty(name="Ground Mesh", type=bpy.types.Object, poll=mesh_poll)
    obstacles: PointerProperty(
        name="Obstacles (Animated)", type=bpy.types.Collection,
        description="Mesh obstacles evaluated each frame; updates collision and routing")
    hit_object: PointerProperty(name="Hit / Kill Mesh", type=bpy.types.Object, poll=mesh_poll)
    hit_collections: CollectionProperty(type=CROWD_PG_hit_collection)
    hit_collection_index: IntProperty(default=0)
    explosions: CollectionProperty(type=CROWD_PG_explosion)
    explosion_index: IntProperty(default=0)
    attractor: PointerProperty(name="Attraction Mesh", type=bpy.types.Object, poll=mesh_poll)
    repeller: PointerProperty(name="Repel Mesh", type=bpy.types.Object, poll=mesh_poll)
    attract_radius: FloatProperty(name="Attract Falloff Distance", default=5.0, min=0.01)
    attract_strength: FloatProperty(name="Attract Strength", default=1.0, min=0.0)
    attract_power: FloatProperty(name="Attract Falloff Power", default=2.0, min=0.1)
    repel_radius: FloatProperty(name="Repel Falloff Distance", default=3.0, min=0.01)
    repel_strength: FloatProperty(name="Repel Strength", default=3.0, min=0.0)
    repel_power: FloatProperty(name="Repel Falloff Power", default=2.0, min=0.1)
    scatter_object: PointerProperty(name="Scatter Volume", type=bpy.types.Object, poll=mesh_poll)
    scatter_probability: FloatProperty(
        name="Affected Units (%)", default=50.0, min=0.0, max=100.0, subtype="PERCENTAGE",
        description="Probability per unit, chosen once using Random Seed on Build / Reset")
    look_object: PointerProperty(name="Look At Object", type=bpy.types.Object)
    look_collection: PointerProperty(name="Look At Collection", type=bpy.types.Collection)
    look_distance: FloatProperty(name="Look Distance", default=5.0, min=0.01, subtype="DISTANCE")
    look_falloff: FloatProperty(name="Look Falloff Power", default=1.0, min=0.1)
    look_strength: FloatProperty(name="Look Strength", default=1.0, min=0.0, max=1.0)
    look_turn_speed: FloatProperty(name="Look Turn Speed", default=6.0, min=0.1)
    zombie_climb: BoolProperty(
        name="Zombie Pile-Up", default=False,
        description="Blocked units climb over each other and pile up to scale obstacles")
    climb_strength: FloatProperty(
        name="Climb Strength", default=0.6, min=0.0, max=1.0, subtype="FACTOR",
        description="How quickly pressure builds, how much bodies compress and how fast units climb")
    climb_speed: FloatProperty(name="Climb Speed", default=1.5, min=0.01,
                               description="Maximum vertical climb speed at full strength")
    climb_layer: FloatProperty(name="Layer Height", default=0.6, min=0.05, max=1.0,
                               subtype="FACTOR",
                               description="Height gained per climbed unit, as a fraction of body height")
    climb_max_height: FloatProperty(name="Max Pile Height", default=5.0, min=0.0,
                                    subtype="DISTANCE")
    climb_obstacles: BoolProperty(name="Scale Obstacles", default=True,
                                  description="Units raised high enough can cross obstacles")
    climb_lean: FloatProperty(name="Climb Lean", default=0.6, min=0.0, max=1.5, subtype="ANGLE")
    formation: EnumProperty(name="Formation", items=[
        ("GRID", "Grid", ""), ("WEDGE", "Wedge", ""), ("RING", "Ring", ""),
        ("LINE", "Single File", ""), ("CUSTOM", "Mesh Vertices", "")], default="GRID")
    formation_mesh: PointerProperty(name="Formation Mesh", type=bpy.types.Object, poll=mesh_poll)
    columns: IntProperty(name="Columns", default=4, min=1, max=100)
    spacing: FloatProperty(name="Formation Spacing", default=0.9, min=0.05)
    formation_strength: FloatProperty(name="Formation Strength", default=2.0, min=0.0)
    compress: BoolProperty(name="Single File in Narrow Passages", default=True)
    stretch: FloatProperty(name="Guide Wait Distance", default=5.0, min=0.5)
    speed: FloatProperty(name="Speed", default=1.5, min=0.01)
    acceleration: FloatProperty(name="Acceleration", default=5.0, min=0.01)
    flocking: BoolProperty(name="Flocking", default=True)
    neighbor_radius: FloatProperty(name="Neighbor Distance", default=2.0, min=0.05)
    separation: FloatProperty(name="Separation", default=2.5, min=0.0)
    cohesion: FloatProperty(name="Cohesion", default=0.4, min=0.0)
    alignment: FloatProperty(name="Alignment", default=0.7, min=0.0)
    hop_height: FloatProperty(name="Jump Height", default=0.12, min=0.0)
    hop_rate: FloatProperty(name="Jumps / Second", default=1.8, min=0.0)
    hop_variation: FloatProperty(name="Jump Variation", default=0.35, min=0.0, max=0.95)
    hop_lean: FloatProperty(name="Jump Lean", default=0.12, min=0.0, max=0.8, subtype="ANGLE")
    terrain_align: FloatProperty(name="Slope Alignment", default=0.7, min=0.0, max=1.0)
    fall_duration: FloatProperty(name="Fall Duration", default=0.45, min=0.01)
    ground_clearance: FloatProperty(name="Fall Ground Clearance", default=0.01, min=0.0,
                                    subtype="DISTANCE")
    grid_cell: FloatProperty(name="Grid Cell", default=0.4, min=0.05, subtype="DISTANCE")
    grid_margin: FloatProperty(name="Grid Margin", default=4.0, min=0.5, subtype="DISTANCE")
    grid_limit: IntProperty(name="Grid Cell Limit", default=150000, min=100, max=2000000)
    max_slope: FloatProperty(name="Max Slope", default=math.radians(45),
                             min=math.radians(1), max=math.radians(85), subtype="ANGLE")
    slope_cost: FloatProperty(name="Slope Weight", default=4.0, min=0.0)
    slope_power: FloatProperty(name="Slope Power", default=1.5, min=0.1)
    slope_slow: FloatProperty(name="Slope Slowdown", default=0.8, min=0.0, max=0.99)
    brush_spacing: FloatProperty(name="Brush Point Spacing", default=0.35, min=0.02)
    paint_projection: EnumProperty(name="Projection", items=[
        ("AUTO", "Ground / Plane (Auto)", "Use Ground Mesh, or the cursor plane if none"),
        ("SURFACE", "Selected Surface", "Project onto the selected mesh; misses add no points"),
        ("PLANE", "Cursor Plane", "Paint on the horizontal plane through the 3D cursor"),
    ], default="AUTO")
    paint_surface: PointerProperty(name="Projection Surface", type=bpy.types.Object, poll=mesh_poll)
    paint_multiple: BoolProperty(name="Paint Multiple Paths", default=False,
                                 description="Each LMB drag is a separate path; Enter adds all, Esc cancels all")
    paint_closed: BoolProperty(name="Paint Closed Paths", default=False,
                               description="Connect each painted path's end to its start for continuous laps")
    seed: IntProperty(name="Random Seed", default=7, min=0)
    start_frame: IntProperty(name="Start Frame", default=1)
    end_frame: IntProperty(name="Bake End", default=250)
    preview: BoolProperty(name="Live Preview", default=False)
    status: StringProperty(name="Status", default="Add units and assign a vertex guide or path")


class FireSequence:
    def __init__(self, seed):
        self.rng = random.Random(seed)
        self.next_frame = None
        self.end = 0
        self.remaining = 0

    def update(self, state, frame):
        if state is None:
            self.next_frame = None
            return False
        if self.next_frame is None:
            self.remaining = 0
            self.end = frame
            self.next_frame = frame + self.rng.randint(*state.first_delay)
        if frame < self.next_frame:
            return frame < self.end
        if not self.remaining:
            self.remaining = self.rng.randint(*state.burst_count)
        self.remaining -= 1
        self.start = frame
        self.end = frame + self.rng.randint(*state.shot_frames)
        self.speed = self.rng.uniform(*state.shot_speed)
        gap = state.shot_gap if self.remaining else state.burst_rest
        self.next_frame = self.end + self.rng.randint(*gap)
        return True


class Agent:
    def __init__(self, obj, position, radius, height, scale, slot, index, rng):
        self.obj = obj
        self.position = position.copy()
        self.velocity = Vector()
        self.heading = _FORWARD.copy()
        self.normal = _UP.copy()
        self.radius = radius
        self.height = height
        self.scale = scale
        self.slot = slot
        self.index = index
        self.phase = rng.random()
        self.height_jitter = rng.uniform(-1, 1)
        self.rate_jitter = rng.uniform(-1, 1)
        self.lean_jitter = rng.uniform(-1, 1)
        self.yaw_jitter = rng.uniform(-1, 1)
        self.dead_at = None
        self.death_state = "DIE"
        self.death_origin = None
        self.death_effect = None
        self.shot_effect = None
        self.death_ground_warning = False
        self.death_rotation = Quaternion()
        self.blast_origin = None
        self.blast_velocity = None
        self.blast_at = 0.0
        self.blast_landed = False
        self.death_axis = Vector((rng.uniform(-1, 1), rng.uniform(-1, 1), 0)).normalized()
        self.compression = 1.0
        self.visual_position = position.copy()
        self.bypass_progress = None
        self.obstacle_blocked = False
        self.climb = 0.0
        self.climbing = False
        self.climb_rate = 0.0
        self.pressure = 0.0
        self.climb_wish = None
        self.visuals = {}
        self.fire = None
        self.state = None
        self.state_since = 0.0
        self.active_visual = None
        self.forced_state = None
        self.trigger_target = None
        self.paused = False
        self.look_heading = _FORWARD.copy()
        self.look_frame = None


def collection_contains(root, target, visited=None):
    visited = set() if visited is None else visited
    if root == target:
        return True
    if root in visited:
        return False
    visited.add(root)
    linked = list(root.children)
    linked.extend(obj.instance_collection for obj in root.objects
                  if obj.instance_type == "COLLECTION" and obj.instance_collection)
    return any(collection_contains(child, target, visited) for child in linked)


def state_key(state):
    return "CUSTOM:" + state.name.strip() if state.kind == "CUSTOM" else state.kind


def source_members(collection):
    # Linking clones can invalidate Blender's live all_objects iterator.
    members = tuple(collection.all_objects)
    if any(obj is None for obj in members):
        raise ValueError(f"Animation collection '{collection.name}' contains a missing object")
    return members


def source_objects(collection, ancestors=frozenset()):
    if collection in ancestors:
        raise ValueError("Animation collections contain a circular instance reference")
    members = source_members(collection)
    objects = list(members)
    for obj in members:
        if obj.instance_type == "COLLECTION" and obj.instance_collection:
            objects.extend(source_objects(obj.instance_collection, ancestors | {collection}))
    return list(dict.fromkeys(objects))


def effect_variants(collection, settings, label, start_property, end_property,
                    private_volumes=False):
    if collection is None:
        return []
    if collection.objects:
        raise ValueError(f"{label} Variants must contain child collections, not direct objects")
    variants = list(collection.children)
    if not variants:
        raise ValueError(f"{label} Variants needs at least one child collection")
    for variant in variants:
        if getattr(variant, start_property) > getattr(variant, end_property):
            raise ValueError(f"{label} '{variant.name}': Start must not exceed End")
        if settings.output and collection_contains(variant, settings.output):
            raise ValueError(f"{label} sources cannot contain generated crowd units")
        objects = source_objects(variant)
        if not objects or any(obj.get("crowd_owner") for obj in objects):
            raise ValueError(f"{label} '{variant.name}' needs source objects, not generated units")
        for obj in objects:
            ids = [obj]
            if obj.type == "MESH" and obj.data.shape_keys:
                ids.append(obj.data.shape_keys)
            if obj.type in {"LIGHT", "VOLUME"}:
                ids.append(obj.data)
            if private_volumes and obj.type == "VOLUME" and obj.data.animation_data:
                animation = obj.data.animation_data
                if animation.action or animation.nla_tracks or animation.drivers:
                    raise ValueError(f"'{obj.name}': remove Volume data animation before using "
                                     "Fire Effect Variants; animate the object instead")
            if private_volumes and obj.type == "VOLUME" and obj.data.is_sequence:
                if not obj.data.filepath:
                    raise ValueError(f"'{obj.name}': assign an OpenVDB sequence file")
                offset = obj.data.bl_rna.properties["frame_offset"]
                if (getattr(variant, start_property) - 1 < offset.hard_min or
                        getattr(variant, end_property) - 1 > offset.hard_max):
                    raise ValueError(f"{label} '{variant.name}': VDB frame range is out of bounds")
            for data in ids:
                animation = data.animation_data
                if animation and animation.nla_tracks:
                    raise ValueError(f"'{obj.name}': bake source NLA stacks to Actions before using effects")
                if animation and animation.action and animation.action_slot is None:
                    raise ValueError(f"'{obj.name}': its source Action needs an assigned slot")
    return variants


def death_effect_variants(unit, settings):
    return effect_variants(unit.death_effects, settings, "Death Effect",
                           "crowd_death_start", "crowd_death_end")


def action_binding(state, collection):
    if not state.action:
        return None, None
    objects = source_objects(collection)
    target = state.action_object
    if target is None:
        rigs = [obj for obj in objects if obj.type == "ARMATURE"]
        if len(rigs) == 1:
            target = rigs[0]
        elif len(objects) == 1:
            target = objects[0]
        else:
            raise ValueError(f"{state_key(state)}: choose a Source Rig / Object for the Action")
    if target not in objects:
        raise ValueError(f"{state_key(state)}: Action target must belong to its source collection")
    slots = [slot for slot in state.action.slots if slot.target_id_type == "OBJECT"]
    if state.action_slot:
        slots = [slot for slot in slots if slot.identifier == state.action_slot]
    elif len(slots) > 1:
        slots = [slot for slot in slots if slot.name_display == target.name]
    if len(slots) != 1:
        raise ValueError(f"{state_key(state)}: choose one compatible OBJECT Action Slot identifier")
    slot = slots[0]
    curves = [curve for layer in state.action.layers for strip in layer.strips
              if (bag := strip.channelbag(slot)) is not None for curve in bag.fcurves]
    if not curves:
        raise ValueError(f"{state_key(state)}: selected Action Slot has no animation channels")
    for curve in curves:
        try:
            target.path_resolve(curve.data_path)
        except (ValueError, AttributeError) as error:
            raise ValueError(f"{state_key(state)}: Action channel '{curve.data_path}' "
                             f"does not exist on '{target.name}'") from error
    return target, slot


def validate_states(unit, settings):
    if not unit.states:
        return
    if unit.run_speed <= unit.idle_speed:
        raise ValueError("Run Above Speed must exceed Idle Below Speed")
    seen = set()
    for state in unit.states:
        key = state_key(state)
        if key == "FIRE" and key in seen:
            raise ValueError("Use one Fire state per unit type; assign multiple meshes "
                             "to its Volume Trigger Collection")
        if key == "CUSTOM:" or key in seen:
            raise ValueError("Animation states need unique kinds/custom names and non-empty names")
        seen.add(key)
        if key == "FIRE":
            for name in _FIRE_RANGES:
                low, high = getattr(state, name)
                if low > high:
                    raise ValueError(f"Fire: {state.bl_rna.properties[name].name} minimum exceeds maximum")
        collection = state.collection or unit.collection
        action_binding(state, collection)
    collections = dict.fromkeys([unit.collection] + [
        state.collection for state in unit.states if state.collection])
    effects = {state.fire_collection for state in unit.states
               if state.kind == "FIRE" and state.fire_collection}
    collections.update(dict.fromkeys(effects))
    for collection in collections:
        if settings.output and collection_contains(collection, settings.output):
            raise ValueError("Animation sources cannot contain generated crowd units")
        objects = source_objects(collection)
        if not objects or any(obj.get("crowd_owner") for obj in objects):
            raise ValueError("Animation collections must contain source objects, not generated units")
        for obj in objects:
            ids = [obj]
            if obj.type == "MESH" and obj.data.shape_keys:
                ids.append(obj.data.shape_keys)
            if collection in effects and obj.type in {"LIGHT", "VOLUME"}:
                ids.append(obj.data)
            if any(data.animation_data and data.animation_data.nla_tracks for data in ids):
                raise ValueError(f"'{obj.name}': bake source NLA stacks to Actions before using states")
            if any(data.animation_data and data.animation_data.action and
                   data.animation_data.action_slot is None for data in ids):
                raise ValueError(f"'{obj.name}': its source Action needs an assigned slot")
    if unit.state_override > len(unit.states):
        raise ValueError("Override Slot is outside the unit's animation state list")


def target_points(obj, collection, depsgraph):
    points = []
    seen = set()

    def add(source, matrix):
        key = (source.as_pointer(), tuple(matrix.translation))
        if key not in seen and not source.get("crowd_visual"):
            seen.add(key)
            points.append((source, matrix.translation.copy()))

    def collect(root, transform, ancestors):
        if root in ancestors:
            raise ValueError("Target collections contain a circular instance reference")
        for source in root.all_objects:
            matrix = transform @ source.evaluated_get(depsgraph).matrix_world
            if source.instance_type == "COLLECTION" and source.instance_collection:
                collect(source.instance_collection,
                        matrix @ Matrix.Translation(-source.instance_collection.instance_offset),
                        ancestors | {root})
            else:
                add(source, matrix)

    if obj:
        add(obj, obj.evaluated_get(depsgraph).matrix_world)
    if collection:
        collect(collection, Matrix.Identity(4), set())
    return points


class StateVisual:
    """Private object hierarchies share geometry/Actions, never animation clocks."""

    def __init__(self, agent, state, settings, effect=False, collection_override=None,
                 root_override=None, private_caches=False, private_volumes=False):
        self.objects = []
        self.geometry = []
        self.clocks = []
        self.caches = []
        self.volumes = []
        self.state = state
        self.root = root_override if root_override is not None else agent.obj
        if collection_override is not None:
            collection = collection_override
            override, override_slot = None, None
        elif effect:
            collection = state.fire_collection
            override, override_slot = None, None
        else:
            collection = state.collection if state and state.collection else agent.unit.collection
            override, override_slot = action_binding(state, collection) if state else (None, None)
        cache_copies = {}

        def link(obj):
            obj["crowd_owner"] = settings.owner_id
            obj["crowd_visual"] = True
            settings.output.objects.link(obj)
            obj.hide_render = obj.hide_viewport = True
            self.objects.append(obj)
            return obj

        def remap(owner, copies):
            for prop in owner.bl_rna.properties:
                if prop.type == "POINTER" and not prop.is_readonly:
                    value = getattr(owner, prop.identifier)
                    if isinstance(value, bpy.types.ID) and value in copies:
                        setattr(owner, prop.identifier, copies[value])

        def clock(data, action, slot):
            animation = data.animation_data
            if animation:
                animation.action = None
                for track in list(animation.nla_tracks):
                    animation.nla_tracks.remove(track)
            if action is None:
                return
            if slot is None:
                raise ValueError(f"'{data.name}': its source Action needs an assigned slot")
            animation = data.animation_data_create()
            track = animation.nla_tracks.new()
            track.name = "Crowd State Playback"
            strip = track.strips.new("Crowd State", settings.start_frame, action)
            strip.action_slot = slot
            strip.frame_end = max(settings.end_frame, settings.start_frame + 1)
            strip.use_animated_time = True
            strip.extrapolation = "HOLD_FORWARD"
            self.clocks.append(strip)

        def collect(source, parent, ancestors, references):
            if source in ancestors:
                raise ValueError("Animation collections contain a circular instance reference")
            container = link(bpy.data.objects.new(f"{agent.obj.name} - {source.name}", None))
            container.parent = parent
            container.location = -source.instance_offset
            copies = {}
            originals = source_members(source)
            for original in originals:
                clone = link(original.copy())
                clone.name = f"{agent.obj.name} - {original.name}"
                copies[original] = clone
                if original.type == "MESH" and original.data.shape_keys:
                    clone.data = original.data.copy()
                    clone.data["crowd_owner"] = settings.owner_id
                    copies[original.data.shape_keys] = clone.data.shape_keys
                elif effect and original.type in {"LIGHT", "VOLUME"} and (
                        original.data.animation_data or
                        (private_volumes and original.type == "VOLUME")):
                    clone.data = original.data.copy()
                    clone.data["crowd_owner"] = settings.owner_id
                    copies[original.data] = clone.data
                    if private_volumes and original.type == "VOLUME" and clone.data.is_sequence:
                        clone.data.frame_start = 1
                        clone.data.frame_duration = 1
                        clone.data.sequence_mode = "EXTEND"
                        self.volumes.append(clone.data)
            references = {**references, **copies}
            for original in originals:
                clone = copies[original]
                clone.parent = copies.get(original.parent, container)
                if original.parent not in copies:
                    clone.matrix_parent_inverse = original.matrix_world @ original.matrix_basis.inverted_safe()
                for owner in list(clone.modifiers) + list(clone.constraints):
                    remap(owner, references)
                    cache = getattr(owner, "cache_file", None)
                    if private_caches and cache:
                        if cache not in cache_copies:
                            copy = cache.copy()
                            copy.animation_data_clear()
                            copy["crowd_owner"] = settings.owner_id
                            copy.override_frame = True
                            copy.frame_offset = 0
                            cache_copies[cache] = copy
                            self.caches.append(copy)
                        owner.cache_file = cache_copies[cache]
                if clone.pose:
                    for bone in clone.pose.bones:
                        for constraint in bone.constraints:
                            remap(constraint, references)
                ids = [(original, clone)]
                if original.type == "MESH" and original.data.shape_keys:
                    ids.append((original.data.shape_keys, clone.data.shape_keys))
                elif effect and original.type in {"LIGHT", "VOLUME"} and clone.data != original.data:
                    ids.append((original.data, clone.data))
                for old, new in ids:
                    animation = old.animation_data
                    action = animation.action if animation else None
                    slot = animation.action_slot if animation else None
                    if old == override:
                        action, slot = state.action, override_slot
                    clock(new, action, slot)
                    if new.animation_data:
                        for curve in new.animation_data.drivers:
                            for variable in curve.driver.variables:
                                for target in variable.targets:
                                    if target.id in references:
                                        target.id = references[target.id]
                if original.instance_type == "COLLECTION" and original.instance_collection:
                    clone.instance_type = "NONE"
                    clone.instance_collection = None
                    collect(original.instance_collection, clone, ancestors | {source}, references)
                elif clone.type in {"MESH", "CURVE", "SURFACE", "META", "FONT", "VOLUME", "CURVES"}:
                    self.geometry.append(clone)

        collect(collection, self.root, set(), {})

    def duration(self, fps, fallback):
        if self.state and self.state.action:
            start, end = self.state.action.frame_range
            length = end - start
        elif self.state and self.state.collection:
            length = max((strip.action_frame_end - strip.action_frame_start
                          for strip in self.clocks), default=0.0)
        else:
            length = 0.0
        return length / (fps * self.state.rate) if length > 0 and self.state else fallback

    def update(self, agent, elapsed, frame, fps, active, source_frame=None):
        for obj in self.objects:
            obj.hide_render = obj.hide_viewport = not active
        if not active:
            return
        state = self.state
        rate = state.rate if state else 1.0
        if state and state.kind == "FIRE":
            rate = agent.fire.speed
        loop = state.loop and state.kind not in {"DIE", "EXPLOSION_DIE", "DEAD", "FIRE"} if state else True
        for strip in self.clocks:
            strip.frame_end = max(strip.frame_end, frame + 1)
            start, end = strip.action_frame_start, strip.action_frame_end
            if source_frame is not None:
                strip.strip_time = max(start, min(end, source_frame))
                continue
            length = end - start
            offset = elapsed * fps * rate
            if loop and length > 0:
                offset = (offset + agent.phase * agent.unit.animation_phase * length) % length
            strip.strip_time = start + min(length, offset)

    def bake(self, frame):
        for obj in self.objects:
            obj.keyframe_insert("hide_render", frame=frame, group="Crowd State")
            obj.keyframe_insert("hide_viewport", frame=frame, group="Crowd State")
            obj.animation_data.action["crowd_owner"] = obj["crowd_owner"]
        for strip in self.clocks:
            strip.keyframe_insert("strip_time", frame=frame)
            for curve in strip.fcurves:
                if curve.keyframe_points:
                    curve.keyframe_points[-1].interpolation = "LINEAR"


class DeathEffect:
    def __init__(self, agent, variant, settings):
        self.start_frame = variant.crowd_death_start
        self.end_frame = variant.crowd_death_end
        self.death_frame = None
        self.root = bpy.data.objects.new(f"{agent.obj.name} - Death Effect", None)
        self.root["crowd_owner"] = settings.owner_id
        self.root["crowd_visual"] = True
        self.root["crowd_death_effect"] = True
        self.root["crowd_effect_variant"] = variant.name
        settings.output.objects.link(self.root)
        self.visual = StateVisual(agent, None, settings, effect=True,
                                  collection_override=variant, root_override=self.root,
                                  private_caches=True)
        for cache in self.visual.caches:
            cache.frame = self.start_frame

    def start(self, position, frame):
        self.root.location = position
        self.death_frame = frame

    def update(self, agent, frame, fps):
        active = self.death_frame is not None
        source_frame = min(self.end_frame, self.start_frame + frame - self.death_frame) if active else self.start_frame
        self.visual.update(agent, 0.0, frame, fps, active, source_frame=source_frame)
        for cache in self.visual.caches:
            cache.frame = source_frame
            cache.update_tag()

    def bake(self, agent, frame, fps):
        self.root.keyframe_insert("location", frame=frame, group="Death Effect")
        self.root.animation_data.action["crowd_owner"] = self.root["crowd_owner"]
        self.update(agent, frame, fps)
        self.visual.bake(frame)
        for cache in self.visual.caches:
            cache.keyframe_insert("frame", frame=frame, group="Death Effect")
            cache.animation_data.action["crowd_owner"] = self.root["crowd_owner"]
            action = cache.animation_data.action
            for layer in action.layers:
                for strip in layer.strips:
                    bag = strip.channelbag(cache.animation_data.action_slot)
                    if bag:
                        for curve in bag.fcurves:
                            if curve.keyframe_points:
                                curve.keyframe_points[-1].interpolation = "LINEAR"


def action_curves(data):
    animation = data.animation_data
    if not animation or not animation.action:
        return
    for layer in animation.action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(animation.action_slot)
            if bag:
                yield from bag.fcurves


def set_last_key_interpolation(data, interpolation):
    for curve in action_curves(data):
        if curve.keyframe_points:
            curve.keyframe_points[-1].interpolation = interpolation


class ShotEffect:
    def __init__(self, agent, variants, settings):
        self.rng = random.Random(settings.seed * 1000081 + agent.index + 67867967)
        self.root = bpy.data.objects.new(f"{agent.obj.name} - Fire Effect", None)
        self.root.rotation_mode = "QUATERNION"
        self.root["crowd_owner"] = settings.owner_id
        self.root["crowd_visual"] = True
        self.root["crowd_shot_effect"] = True
        settings.output.objects.link(self.root)
        self.variants = []
        for variant in variants:
            visual = StateVisual(agent, None, settings, effect=True, collection_override=variant,
                                 root_override=self.root, private_caches=True, private_volumes=True)
            self.variants.append((variant.crowd_fire_start, variant.crowd_fire_end, visual))
        self.source_frames = [start for start, _, _ in self.variants]
        self.index = None
        self.shot_frame = None
        self.speed = 1.0

    def start(self, agent, frame):
        if self.shot_frame == frame:
            return
        self.shot_frame = frame
        self.speed = agent.fire.speed
        self.index = self.rng.randrange(len(self.variants))
        self.root.matrix_world = Matrix.LocRotScale(
            agent.obj.location, agent.obj.rotation_quaternion, agent.obj.scale)

    def update(self, agent, frame, fps):
        active_index = None
        if self.index is not None:
            start, end, _ = self.variants[self.index]
            source_frame = start + math.floor((frame - self.shot_frame) * self.speed + 1e-8)
            if start <= source_frame <= end:
                active_index = self.index
                self.source_frames[self.index] = source_frame
        for index, (_, _, visual) in enumerate(self.variants):
            source_frame = self.source_frames[index]
            visual.update(agent, 0.0, frame, fps, index == active_index, source_frame=source_frame)
            for cache in visual.caches:
                if cache.frame != source_frame:
                    cache.frame = source_frame
                    cache.update_tag()
            for volume in visual.volumes:
                if volume.frame_offset != source_frame - 1:
                    volume.frame_offset = source_frame - 1
                    volume.update_tag()

    def bake(self, agent, frame, fps):
        for name in ("location", "rotation_quaternion", "scale"):
            self.root.keyframe_insert(name, frame=frame, group="Fire Effect")
        self.root.animation_data.action["crowd_owner"] = self.root["crowd_owner"]
        set_last_key_interpolation(self.root, "CONSTANT")
        self.update(agent, frame, fps)
        for index, (_, _, visual) in enumerate(self.variants):
            visual.bake(frame)
            source_frame = self.source_frames[index]
            for cache in visual.caches:
                cache.frame = source_frame
                cache.keyframe_insert("frame", frame=frame, group="Fire Effect")
                cache.animation_data.action["crowd_owner"] = self.root["crowd_owner"]
                set_last_key_interpolation(cache, "CONSTANT")
            for volume in visual.volumes:
                volume.frame_offset = source_frame - 1
                volume.keyframe_insert("frame_offset", frame=frame, group="Fire Effect")
                volume.animation_data.action["crowd_owner"] = self.root["crowd_owner"]
                set_last_key_interpolation(volume, "CONSTANT")


class HitMeshes:
    def __init__(self, settings, depsgraph):
        self.surfaces = []
        seen = set()

        def add(obj, matrix):
            key = (obj.as_pointer(), tuple(value for row in matrix for value in row))
            if key not in seen:
                seen.add(key)
                self.surfaces.append(MeshSurface(obj, depsgraph, matrix))

        def collect(collection, transform, ancestors):
            if collection in ancestors:
                raise ValueError("Hit collections contain a circular instance reference")
            count = 0
            for obj in collection.all_objects:
                if obj.get("crowd_owner"):
                    raise ValueError("Hit collections cannot contain generated crowd units")
                evaluated = obj.evaluated_get(depsgraph)
                matrix = transform @ evaluated.matrix_world
                if obj.type == "MESH":
                    add(obj, matrix)
                    count += 1
                if obj.instance_type == "COLLECTION" and obj.instance_collection:
                    count += collect(obj.instance_collection,
                                     matrix @ Matrix.Translation(-obj.instance_collection.instance_offset),
                                     ancestors | {collection})
            return count

        if settings.hit_object:
            add(settings.hit_object, settings.hit_object.evaluated_get(depsgraph).matrix_world)
        for entry in settings.hit_collections:
            if entry.collection is None:
                raise ValueError("Assign every Hit Collection slot, or remove empty slots")
            if collect(entry.collection, Matrix.Identity(4), set()) == 0:
                raise ValueError(f"Hit collection '{entry.collection.name}' contains no mesh objects")

    def swept_body(self, start, end, radius, height):
        contacts = [point for surface in self.surfaces
                    if (point := surface.swept_body(start, end, radius, height)) is not None]
        return min(contacts, key=lambda point: (point - start).length_squared, default=None)


def owned_objects(settings):
    if not settings.output or not settings.owner_id:
        return []
    return [obj for obj in settings.output.objects
            if obj.get("crowd_owner") == settings.owner_id and not obj.get("crowd_visual")]


def clear_generated(settings):
    if settings.output and settings.owner_id:
        for obj in list(settings.output.objects):
            if obj.get("crowd_owner") == settings.owner_id:
                bpy.data.objects.remove(obj, do_unlink=True)
        caches = [data for data in bpy.data.cache_files
                  if data.get("crowd_owner") == settings.owner_id and data.users == 0]
        if caches:
            bpy.data.batch_remove(ids=caches)
        for library in (bpy.data.meshes, bpy.data.lights, bpy.data.volumes, bpy.data.actions):
            for data in list(library):
                if data.get("crowd_owner") == settings.owner_id and data.users == 0:
                    library.remove(data)


def active_group(settings):
    if 0 <= settings.group_index < len(settings.groups):
        return settings.groups[settings.group_index]
    return settings


def active_unit(settings):
    group = active_group(settings)
    return group.units[group.unit_index] if 0 <= group.unit_index < len(group.units) else None


def obstacle_surfaces(settings, depsgraph):
    return [MeshSurface(obj, depsgraph) for obj in settings.obstacles.all_objects
            if obj.type == "MESH"] if settings.obstacles else []


def scatter_surface(settings, depsgraph):
    if settings.scatter_object is None or settings.scatter_probability <= 0:
        return None
    return closed_volume(settings.scatter_object, depsgraph, "Scatter Volume")


def closed_volume(obj, depsgraph, label, world_matrix=None):
    surface = MeshSurface(obj, depsgraph, world_matrix)
    edges = defaultdict(int)
    for triangle in surface.triangles:
        for a, b in zip(triangle, triangle[1:] + triangle[:1]):
            edges[tuple(sorted((a, b)))] += 1
    if any(count != 2 for count in edges.values()):
        raise ValueError(f"{label} must be a closed, watertight mesh")
    if min(surface.high - surface.low) < 1e-6:
        raise ValueError(f"{label} must have non-zero volume and scale")
    return surface


def explosion_surfaces(settings, scene, depsgraph):
    surfaces = {}
    for explosion in settings.explosions:
        obj = explosion.volume
        if obj is None:
            raise ValueError(f"{explosion.name}: assign a Blast Volume")
        if obj.get("crowd_owner"):
            raise ValueError("Blast Volume cannot be a generated unit")
        if scene.objects.get(obj.name) != obj:
            raise ValueError(f"Blast Volume '{obj.name}' is not linked to this scene")
        if obj not in surfaces:
            surfaces[obj] = closed_volume(obj, depsgraph, f"Blast Volume '{obj.name}'")
        if explosion.trigger_object and scene.objects.get(
                explosion.trigger_object.name) != explosion.trigger_object:
            raise ValueError(f"{explosion.name}: Trigger Object is not linked to this scene")
        collection = explosion.trigger_collection
        if collection and collection != scene.collection and collection not in scene.collection.children_recursive:
            raise ValueError(f"{explosion.name}: Trigger Collection is not linked to this scene")
    return surfaces


def fire_volume_surfaces(types, scene, depsgraph):
    volumes = {}
    for unit in types:
        for state in unit.states:
            obj = state.fire_volume if state.kind == "FIRE" else None
            if obj is None or obj in volumes:
                continue
            if obj.get("crowd_owner"):
                raise ValueError("Fire Volume cannot be a generated unit")
            if scene.objects.get(obj.name) != obj:
                raise ValueError(f"Fire Volume '{obj.name}' is not linked to this scene; "
                                 "assign the animated mesh in the scene")
            volumes[obj] = closed_volume(obj, depsgraph, "Fire Volume")
    return volumes


def volume_collection_surfaces(types, scene, depsgraph):
    collections = {}

    def collect(collection, transform, ancestors, surfaces, seen):
        if collection in ancestors:
            raise ValueError("Volume trigger collections contain a circular instance reference")
        for obj in collection.all_objects:
            if obj.get("crowd_owner"):
                raise ValueError("Volume trigger collections cannot contain generated crowd units")
            evaluated = obj.evaluated_get(depsgraph)
            matrix = transform @ evaluated.matrix_world
            if obj.type == "MESH":
                key = (obj.as_pointer(), tuple(value for row in matrix for value in row))
                if key not in seen:
                    seen.add(key)
                    surfaces.append(closed_volume(
                        obj, depsgraph, f"Trigger Volume '{obj.name}'", matrix))
            if obj.instance_type == "COLLECTION" and obj.instance_collection:
                collect(obj.instance_collection,
                        matrix @ Matrix.Translation(-obj.instance_collection.instance_offset),
                        ancestors | {collection}, surfaces, seen)

    for unit in types:
        for state in unit.states:
            collection = state.volume_collection
            if collection is None or collection in collections:
                continue
            if collection == scene.collection or (
                    scene.crowd_trails.output and
                    collection_contains(collection, scene.crowd_trails.output)):
                raise ValueError("Volume trigger collections cannot contain generated crowd units")
            if collection not in scene.collection.children_recursive:
                raise ValueError(f"Volume trigger collection '{collection.name}' is not linked to this scene")
            surfaces = []
            collect(collection, Matrix.Identity(4), set(), surfaces, set())
            if not surfaces:
                raise ValueError(f"Volume trigger collection '{collection.name}' contains no mesh objects")
            collections[collection] = surfaces
    return collections


class CrowdGroup:
    def __init__(self, name, definition, settings, terrain, obstacles, z, depsgraph, scatter=None):
        self.name = name
        self.definition = definition
        self.types = list(definition.units)
        self.counts = [unit.count for unit in self.types]
        self.distance = 0.0
        self.agents = []
        self.pending = []
        self.guide = definition.vertex_guide
        self.routes = []
        if not self.guide or definition.guide_paths:
            try:
                objects = [definition.path]
                for entry in definition.paths:
                    if entry.object is None:
                        raise ValueError("Assign every extra path slot, or remove empty slots")
                    if entry.object not in objects:
                        objects.append(entry.object)
                self.routes = [Route.from_object(obj) for obj in objects]
            except ValueError as error:
                raise ValueError(f"{name}: {error}") from error
        self.route = self.routes[0] if self.routes else None
        self.switching = definition.random_paths and len(self.routes) > 1
        radius = max(unit.radius * unit.scale for unit in self.types)
        height = max(max(unit.height, 2 * unit.radius) * unit.scale for unit in self.types)
        extra = (scatter.low, scatter.high) if scatter else ()
        if self.guide:
            self.slots = self.guide_points(depsgraph)
            total = sum(self.counts)
            cumulative = assigned = 0
            for i, weight in enumerate(self.counts):
                cumulative += weight
                end = round(len(self.slots) * cumulative / total)
                self.counts[i] = end - assigned
                assigned = end
            self.nav = Navigation(settings, None, self.slots, terrain, obstacles,
                                  radius + definition.guide_clearance, height, self.slots[0].z,
                                  extra_bounds=extra)
            self.place_vertices()
            return
        self.slots = formation_slots(settings, sum(self.counts))
        self.nav = Navigation(settings, self.route, self.slots, terrain, obstacles, radius, height, z,
                              self.routes[1:] if self.switching else (), extra)
        self.width = max(abs(slot.x) for slot in self.slots) + settings.spacing
        origin, heading = self.route.sample(0)
        right = heading.cross(_UP)
        used = set()
        for slot in self.slots:
            if self.route.cyclic:
                base, direction = self.route.sample(slot.y)
                point = base + direction.cross(_UP) * slot.x
            else:
                point = origin + right * slot.x + heading * slot.y
            key = self.nav.nearest(point)
            if key in used:
                candidates = (k for k in self.nav.nodes if k not in used)
                key = min(candidates, key=lambda k: flat(self.nav.nodes[k][0] - point).length_squared,
                          default=None)
                if key is None:
                    raise ValueError(f"{name}: not enough walkable cells to spawn the crowd")
            used.add(key)
            self.pending.append(self.nav.nodes[key][0].copy())

    def guide_points(self, depsgraph):
        evaluated = self.guide.evaluated_get(depsgraph)
        matrix = evaluated.matrix_world
        points = [matrix @ vertex.co for vertex in evaluated.data.vertices]
        if not points:
            raise ValueError(f"{self.name}: Vertex Guide needs a mesh with vertices")
        return points

    def place_vertices(self):
        if not self.nav.nodes:
            raise ValueError(f"{self.name}: no walkable cells near Vertex Guide")
        self.pending.clear()
        for point in self.slots:
            sample = self.nav.sample(point.x, point.y, 0 if self.nav.terrain else point.z - self.nav.z)
            if sample is None:
                sample = self.nav.nodes[self.nav.nearest(point)]
            position = sample[0].copy()
            if not self.nav.terrain:
                position.z = point.z
            self.pending.append(position)

    def update_guide(self, depsgraph, scatter):
        points = self.guide_points(depsgraph)
        if len(points) != len(self.slots):
            raise ValueError(f"{self.name}: Vertex Guide count changed; keep topology stable and rebuild")
        if not self.agents and points == self.slots and self.pending:
            return
        if self.switching:
            for agent in self.agents:
                points[agent.group_index] += agent.path_offset
        elif self.route:
            offset = self.route.sample(self.distance)[0] - self.route.points[0]
            for point in points:
                point += offset
        self.slots = points
        nav = self.nav
        if not self.agents or any(not (0 < x < nav.nx - 1 and 0 < y < nav.ny - 1)
                                  for x, y in map(nav.key, points)):
            bounds = points + [a.position for a in self.agents if a.dead_at is None]
            if scatter:
                bounds.extend((scatter.low, scatter.high))
            nav.build_grid(bounds, nav.settings.grid_margin)
        if not self.agents:
            self.place_vertices()


class Simulation:
    def __init__(self, scene, depsgraph):
        self.scene = scene
        self.depsgraph = depsgraph
        self.settings = settings = scene.crowd_trails
        definitions = [("Default Crowd", settings)] if settings.units else []
        definitions.extend((group.name, group) for group in settings.groups)
        for name, definition in definitions:
            if not definition.units:
                raise ValueError(f"{name}: add at least one unit type")
        types = [unit for _, definition in definitions for unit in definition.units]
        if not types or any(unit.collection is None for unit in types):
            raise ValueError("Add at least one unit type and assign every unit collection")
        if any(not unit.collection.all_objects for unit in types):
            raise ValueError("Unit collections must contain objects")
        if settings.end_frame < settings.start_frame:
            raise ValueError("Bake End must be at or after Start Frame")
        self.death_variants = {
            unit.as_pointer(): death_effect_variants(unit, settings) for unit in types
        }
        self.shot_variants = {
            state.as_pointer(): effect_variants(
                state.fire_variants, settings, "Fire Effect",
                "crowd_fire_start", "crowd_fire_end", private_volumes=True)
            for unit in types for state in unit.states if state.kind == "FIRE"
        }
        for unit in types:
            validate_states(unit, settings)
            if unit.death_collision != "AUTO":
                if unit.death_collision == "PARTS" and unit.collision_parts and (
                        unit.collision_parts == scene.collection or
                        settings.output and collection_contains(unit.collision_parts, settings.output)):
                    raise ValueError("Collision Meshes cannot contain generated units")
                if unit.death_collision == "BODY" and unit.collision_body and (
                        unit.collision_body.get("crowd_owner")):
                    raise ValueError("Collision Body cannot be a generated unit")
                contact_geometry(unit, depsgraph)
        self.fire_volumes = fire_volume_surfaces(types, scene, depsgraph)
        self.explosion_volumes = explosion_surfaces(settings, scene, depsgraph)
        self.volume_collections = volume_collection_surfaces(types, scene, depsgraph)
        for entry in settings.hit_collections:
            if entry.collection == scene.collection or (
                    settings.output and entry.collection and
                    collection_contains(entry.collection, settings.output)):
                raise ValueError("Hit collections cannot contain the generated crowd collection")
        if settings.output:
            if any(other != scene and other.crowd_trails.output == settings.output
                   for other in bpy.data.scenes):
                raise ValueError("This scene shares generated units with another scene; "
                                 "use a new scene with its own Crowd Trails setup")
            for unit in types:
                if collection_contains(unit.collection, settings.output):
                    raise ValueError("A unit source cannot contain the generated crowd collection")
            if settings.obstacles and collection_contains(settings.obstacles, settings.output):
                raise ValueError("The obstacle collection cannot contain generated units")
        self.terrain = MeshSurface(settings.ground, depsgraph) if settings.ground else None
        self.ground_contact = GroundContact(self.terrain, scene.cursor.location.z)
        self.obstacles = obstacle_surfaces(settings, depsgraph)
        self.hit = HitMeshes(settings, depsgraph)
        self.attract = MeshSurface(settings.attractor, depsgraph) if settings.attractor else None
        self.repel = MeshSurface(settings.repeller, depsgraph) if settings.repeller else None
        self.scatter = scatter_surface(settings, depsgraph)
        self.groups = [CrowdGroup(name, definition, settings, self.terrain, self.obstacles,
                                 scene.cursor.location.z, depsgraph, self.scatter)
                       for name, definition in definitions]
        self.frame = settings.start_frame
        self.exploded = set()
        self.agents = []
        self.fps = scene.render.fps / scene.render.fps_base

    def create(self):
        settings = self.settings
        if not settings.owner_id:
            settings.owner_id = uuid.uuid4().hex
        if settings.output is None:
            settings.output = bpy.data.collections.new("Crowd Trails Units")
            self.scene.collection.children.link(settings.output)
        elif settings.output.name not in self.scene.collection.children and not any(
                child == settings.output for child in self.scene.collection.children_recursive):
            self.scene.collection.children.link(settings.output)
        clear_generated(settings)
        self.agents.clear()
        self.exploded.clear()
        for group in self.groups:
            if group.guide and group.agents:
                group.pending.clear()
            group.agents.clear()
            group.distance = 0.0
        self.frame = settings.start_frame
        self.evaluate_frame(self.frame)
        rng = random.Random(settings.seed)
        for group in self.groups:
            for unit, count in zip(group.types, group.counts):
                for _ in range(count):
                    index = len(self.agents)
                    group_index = len(group.agents)
                    obj = bpy.data.objects.new(f"Crowd {index + 1:04d} - {unit.collection.name}", None)
                    obj.instance_type = "COLLECTION"
                    obj.instance_collection = unit.collection
                    obj.empty_display_size = unit.radius
                    obj.rotation_mode = "QUATERNION"
                    obj.scale = (unit.scale,) * 3
                    obj["crowd_owner"] = settings.owner_id
                    obj["crowd_group"] = group.name
                    obj["crowd_dead"] = False
                    settings.output.objects.link(obj)
                    agent = Agent(obj, group.pending[group_index], unit.radius * unit.scale,
                                  max(unit.height, 2 * unit.radius) * unit.scale,
                                  unit.scale, group.slots[group_index], index, rng)
                    agent.unit = unit
                    agent.group = group
                    agent.group_index = group_index
                    agent.climbing = settings.zombie_climb and group.definition.zombie_climb
                    agent.route_index = 0
                    agent.route_progress = 0.0
                    if group.guide and group.switching:
                        agent.path_offset = Vector()
                    agent.path_rng = random.Random(settings.seed * 1000003 + index)
                    agent.next_path_choice = 0.0
                    agent.scatter_rng = random.Random(settings.seed * 1000033 + index + 15485863)
                    agent.scatter_selected = (agent.scatter_rng.random() <
                                              settings.scatter_probability / 100.0)
                    agent.scattering = False
                    agent.scatter_direction = Vector()
                    agent.scatter_target = None
                    agent.scatter_retry_frame = self.frame
                    agent.scatter_blocked = False
                    variants = self.death_variants[unit.as_pointer()]
                    if variants:
                        rng_variant = random.Random(settings.seed * 1000039 + index + 49979687)
                        agent.death_effect = DeathEffect(agent, rng_variant.choice(variants), settings)
                    if unit.states:
                        obj.instance_type = "NONE"
                        obj.instance_collection = None
                        agent.visuals[None] = StateVisual(agent, None, settings)
                        for state in unit.states:
                            if state.kind == "FIRE":
                                agent.fire = FireSequence(settings.seed * 1000037 + index + 32452843)
                                variants = self.shot_variants[state.as_pointer()]
                                if variants:
                                    agent.shot_effect = ShotEffect(agent, variants, settings)
                                if state.fire_collection:
                                    agent.visuals["FIRE_EFFECT"] = StateVisual(
                                        agent, state, settings, effect=True)
                                if not (state.collection or state.action):
                                    continue
                            agent.visuals[state_key(state)] = StateVisual(agent, state, settings)
                    if group.switching:
                        self.choose_path(agent, 0.0, initial=True)
                    if group.route:
                        agent.heading = group.routes[agent.route_index].sample(agent.route_progress)[1]
                    agent.look_heading = agent.heading.copy()
                    agent.normal = group.nav.nodes[group.nav.nearest(agent.position)][1].copy()
                    self.agents.append(agent)
                    group.agents.append(agent)
                    self.update_forced_state(agent, 0.0)
                    self.pose(agent, 0.0)
                    self.detect_hit(agent, agent.visual_position, 0.0)
        self.update_explosions(0.0)

    def target(self, agent, dt):
        settings = self.settings
        group = agent.group
        if agent.scattering:
            return agent.scatter_target if agent.scatter_target is not None else agent.position
        if group.guide:
            return group.slots[agent.group_index]
        if group.switching:
            route = group.routes[agent.route_index]
            progress, _ = route.nearest(agent.position)
            lookahead = max(group.nav.cell * 1.5, settings.speed * 0.5)
            if route.cyclic:
                # Unwrap nearest progress across the seam without treating jitter as a lap.
                delta = (progress - agent.route_progress + route.length * 0.5) % (
                    route.length) - route.length * 0.5
                if agent.bypass_progress is None:
                    agent.route_progress += max(0.0, delta)
                lookahead = min(lookahead, route.length * 0.25)
            elif agent.bypass_progress is None:
                agent.route_progress = max(agent.route_progress, progress)
            progress = agent.route_progress + lookahead
            base, heading = route.sample(progress)
        else:
            route = group.route
            base, heading = route.sample(group.distance + agent.slot.y)
        right = heading.cross(_UP)
        clearance = group.nav.corridor(base, right, group.width) if settings.compress else group.width
        desired = min(1.0, clearance / max(group.width, 0.001))
        # Small remaining lateral gaps should become an actual single-file trail.
        if desired < 0.6:
            desired = 0.0
        agent.compression += (desired - agent.compression) * min(1.0, dt * 6.0)
        if not group.switching:
            longitudinal = agent.slot.y * agent.compression - (
                agent.group_index * settings.spacing * (1 - agent.compression))
            progress = group.distance + longitudinal
        lateral = agent.slot.x * agent.compression
        if agent.bypass_progress is not None and not group.switching:
            # Formation slots move with compression; drop a stale skip once the slot is clear.
            resumed, target = group.nav.forward_target(route, progress, agent.position, lateral)
            if resumed <= progress:
                agent.bypass_progress = None
        if agent.bypass_progress is not None:
            if progress >= agent.bypass_progress:
                agent.bypass_progress = None
            else:
                progress = agent.bypass_progress
        resumed, target = group.nav.forward_target(route, progress, agent.position, lateral)
        if resumed > progress:
            agent.bypass_progress = resumed
        if agent.bypass_progress is not None and flat(target - agent.position).length < (
                group.nav.cell * 0.5):
            if group.switching:
                agent.route_progress = agent.bypass_progress
            else:
                group.distance = max(group.distance, agent.bypass_progress - longitudinal)
            agent.bypass_progress = None
        return target

    def nearby_paths(self, agent):
        group = agent.group
        if not group.nav.nodes:
            return []
        source = group.nav.nearest(agent.position)
        nearby = []
        for index, route in enumerate(group.routes):
            progress, distance = route.nearest(agent.position)
            if distance <= group.definition.path_radius:
                nearby.append((distance, index, progress))
        candidates = []
        for distance, index, progress in sorted(nearby):
            route = group.routes[index]
            point, _ = route.sample(progress)
            goal = group.nav.nearest(point)
            if flat(group.nav.nodes[goal][0] - point).length > group.nav.cell * 1.5:
                continue
            if source != goal and source not in group.nav.flow(goal):
                continue
            candidates.append((distance, index, progress))
            if len(candidates) >= group.definition.nearest_paths:
                break
        return candidates

    def choose_path(self, agent, time, initial=False):
        candidates = self.nearby_paths(agent)
        if candidates:
            _, index, progress = agent.path_rng.choice(candidates)
            if initial or index != agent.route_index:
                agent.route_index = index
                agent.route_progress = progress
                agent.bypass_progress = None
        agent.next_path_choice = time + agent.group.definition.switch_interval

    def scatter_exit(self, agent):
        nav = agent.group.nav
        if not nav.nodes:
            return None
        source = nav.nearest(agent.position)
        reachable = nav.flow(source)
        best_score = math.inf
        goal = None
        for key, (point, _, _) in nav.nodes.items():
            if key != source and key not in reachable:
                continue
            delta = flat(point - agent.position)
            distance = delta.length
            if distance < 1e-6:
                continue
            score = distance * (1 + 4 * (1 - delta.dot(agent.scatter_direction) / distance))
            if score >= best_score:
                continue
            center = point + _UP * (agent.height * 0.5)
            if not self.scatter.touches(center, agent.radius + nav.cell * 0.5):
                best_score = score
                goal = point.copy()
        return goal

    def update_scatter(self, agent):
        center = agent.position + _UP * (agent.height * 0.5)
        if self.scatter is None or not agent.scatter_selected or agent.dead_at is not None:
            inside = False
        elif agent.scattering:
            # A small body-radius release band avoids rapid boundary toggling.
            inside = self.scatter.touches(center, agent.radius)
        else:
            inside = self.scatter.inside(center)
        if not inside:
            if agent.scatter_blocked:
                self.settings.status = "Scatter blockage cleared"
            agent.scattering = False
            agent.scatter_target = None
            agent.scatter_blocked = False
            return
        if not agent.scattering:
            angle = agent.scatter_rng.uniform(0, math.tau)
            agent.scatter_direction = Vector((math.cos(angle), math.sin(angle), 0))
            agent.scattering = True
            agent.scatter_retry_frame = self.frame
        target = agent.scatter_target
        if target is not None and self.scatter.touches(
                target + _UP * (agent.height * 0.5), agent.radius):
            agent.scatter_target = None
            agent.scatter_retry_frame = self.frame
        if agent.scatter_target is None and self.frame >= agent.scatter_retry_frame:
            agent.scatter_target = self.scatter_exit(agent)
            agent.scatter_retry_frame = self.frame + max(1, round(self.fps))
            if agent.scatter_target is None:
                if not agent.scatter_blocked:
                    message = ("Scatter: no reachable exit for " + agent.obj.name +
                               "; check Ground, obstacles and Grid Margin")
                    self.settings.status = message
                    print("Crowd Trails: " + message)
                agent.scatter_blocked = True
            elif agent.scatter_blocked:
                agent.scatter_blocked = False
                self.settings.status = "Scatter exit found; movement resumed"

    def flock_force(self, agent, neighbors):
        settings = self.settings
        separation = Vector()
        center = Vector()
        velocity = Vector()
        count = 0
        for other in neighbors:
            if other is agent or other.dead_at is not None:
                continue
            if not self.terrain and (agent.group.guide or other.group.guide) and (
                    agent.position.z >= other.position.z + other.height or
                    other.position.z >= agent.position.z + agent.height):
                continue
            delta = flat(agent.position - other.position)
            distance = delta.length
            if distance >= settings.neighbor_radius:
                continue
            if not agent.scattering and not other.scattering and other.group is agent.group and (
                    not agent.group.switching or other.route_index == agent.route_index):
                count += 1
                center += other.position
                if agent.group.guide:
                    # Cohere around assigned offsets rather than shrinking the mesh.
                    center += (agent.group.slots[agent.group_index] -
                               agent.group.slots[other.group_index])
                velocity += other.velocity
            safe = (agent.radius + other.radius) * 1.4
            # Units on different pile layers pass over each other instead of pushing.
            layered = abs(agent.climb - other.climb) > (
                0.75 * settings.climb_layer * min(agent.height, other.height))
            if distance < safe and not layered:
                if distance < 1e-6:
                    delta = Vector((1 if agent.index > other.index else -1, 0, 0))
                separation += delta.normalized() * (1 - min(distance / safe, 1.0))
        force = separation * settings.separation
        if agent.climbing:
            force *= 1 - 0.8 * settings.climb_strength * agent.pressure
        if settings.flocking and count:
            force += flat(center / count - agent.position) * settings.cohesion
            force += (velocity / count - agent.velocity) * settings.alignment
        return force

    def prepare_death_ground(self, agent, origin):
        agent.death_origin = origin.copy()
        agent.position = origin.copy()
        if self.terrain is None:
            agent.position.z = self.ground_contact.plane
            return
        point, _, _, _ = self.terrain.tree.ray_cast(
            origin + _UP * 1e-4, -_UP, max(1e-4, origin.z - self.terrain.low.z + 1.0))
        if point is not None:
            agent.position = point

    def death_duration(self, agent):
        visual = agent.visuals.get(agent.death_state)
        return visual.duration(self.fps, self.settings.fall_duration) if visual else self.settings.fall_duration

    def kill(self, agent, origin, time):
        if agent.dead_at is not None:
            return
        self.prepare_death_ground(agent, origin)
        if agent.death_effect:
            agent.death_effect.start(agent.death_origin, self.scene.frame_current)
        agent.dead_at = time
        agent.velocity = Vector()
        agent.death_rotation = agent.obj.rotation_quaternion.copy()
        agent.obj["crowd_dead"] = True

    def update_explosions(self, time):
        for explosion in self.settings.explosions:
            key = explosion.as_pointer()
            if key in self.exploded:
                continue
            surface = self.explosion_volumes[explosion.volume]
            triggered = explosion.detonate or (
                explosion.use_frame and self.scene.frame_current >= explosion.frame)
            if not triggered:
                triggered = any(surface.inside(point) for _, point in target_points(
                    explosion.trigger_object, explosion.trigger_collection, self.depsgraph))
            if not triggered:
                continue
            self.exploded.add(key)
            radius = max((point - surface.center).length for point in surface.vertices)
            for agent in self.agents:
                origin = agent.visual_position.copy()
                center = origin + _UP * agent.height * 0.5
                if not surface.inside(center):
                    continue
                delta = center - surface.center
                distance = delta.length
                if distance > 1e-6:
                    direction = delta / distance
                else:
                    angle = agent.index * 2.399963229728653
                    direction = Vector((math.cos(angle), math.sin(angle), 0))
                weight = max(0.0, 1 - distance / radius) ** explosion.falloff
                if agent.dead_at is None and explosion.use_death_state:
                    visual = agent.visuals.get("EXPLOSION_DIE")
                    if visual and (visual.state.collection or visual.state.action):
                        agent.death_state = "EXPLOSION_DIE"
                self.kill(agent, origin, time)
                velocity = (agent.blast_velocity - _UP * 9.81 * (time - agent.blast_at)
                            if agent.blast_velocity is not None and not agent.blast_landed
                            else Vector())
                agent.blast_origin = origin
                agent.blast_at = time
                agent.blast_velocity = velocity + (
                    direction * explosion.strength + _UP * explosion.lift) * (
                        weight * explosion.shockwave_strength)
                agent.blast_landed = False
                self.pose(agent, time)

    def climb_height(self, agent, position, neighbors, dt):
        settings = self.settings
        target = 0.0
        pressured = agent.climb_wish is not None and agent.pressure >= 0.5
        for other in neighbors:
            if other is agent or other.dead_at is not None:
                continue
            delta = flat(other.position - position)
            distance = delta.length
            reach = agent.radius + other.radius
            top = other.climb + other.height * settings.climb_layer
            below = other.climb < agent.climb - 1e-6 or (
                abs(other.climb - agent.climb) <= 1e-6 and agent.climb > 1e-6 and
                other.index < agent.index)
            if below and distance < reach:
                target = max(target, top)
            elif (pressured and distance < reach * 1.4 and top > agent.climb and
                  delta.dot(agent.climb_wish[0]) > 0 and (
                      other.climb > agent.climb + 1e-6 or other.climb_wish is None or
                      delta.dot(other.climb_wish[0]) >= 0 or other.index < agent.index)):
                target = max(target, top)
        target = min(target, settings.climb_max_height)
        if target > agent.climb:
            rise = settings.climb_speed * settings.climb_strength * dt
            return min(target, agent.climb + rise)
        rate = min(0.0, agent.climb_rate) - 9.81 * dt
        height = max(target, agent.climb + rate * dt)
        nav = agent.group.nav
        if height < agent.climb and settings.climb_obstacles and nav.overlaps(position, height):
            # Settle on top of the obstacle instead of sinking into it.
            low, high = height, agent.climb
            for _ in range(6):
                middle = (low + high) * 0.5
                low, high = (low, middle) if not nav.overlaps(position, middle) else (middle, high)
            height = high
        return height

    def climb_steering(self, agent, target, steering, lift):
        nav = agent.group.nav
        direct = flat(target - agent.position)
        if direct.length < nav.cell or not nav.nodes:
            return steering
        goal = nav.nearest(target)
        source = nav.nearest(agent.position)
        blocked = (flat(nav.nodes[goal][0] - target).length > nav.cell * 1.5 or
                   (source != goal and source not in nav.flow(goal)))
        if blocked or steering.length < 1e-6:
            return direct
        if lift > 0.05:
            probe = direct.normalized() * nav.cell
            raised, _ = nav.move(agent.position, probe, lift=lift)
            ground, _ = nav.move(agent.position, probe)
            if flat(raised - ground).length > 1e-4:
                return direct
        return steering

    def update_forced_state(self, agent, time):
        unit = agent.unit
        if unit.state_override > len(unit.states):
            raise ValueError("Override Slot is outside the unit's animation state list")
        agent.forced_state = None
        agent.trigger_target = None
        if unit.state_override:
            agent.forced_state = unit.states[unit.state_override - 1]
        else:
            candidates = []
            for index, state in enumerate(unit.states):
                center = agent.position + _UP * (agent.height * 0.5 + agent.climb)
                volumes = self.volume_collections.get(state.volume_collection, ())
                inside = next((volume for volume in volumes if volume.inside(center)), None)
                if state.kind == "FIRE":
                    volume = self.fire_volumes.get(state.fire_volume)
                    if inside or (volume and volume.inside(center)):
                        candidates.append((-state.priority, 0.0, index, None))
                    continue
                if inside:
                    candidates.append((-state.priority, 0.0, index, inside.center))
                nearby = [((point - agent.position).length, point)
                          for obj, point in self.state_targets.get(state.as_pointer(), ())
                          if obj != agent.obj]
                if not nearby:
                    continue
                distance, point = min(nearby, key=lambda item: item[0])
                if distance <= state.trigger_distance:
                    candidates.append((-state.priority, distance, index, point))
            if candidates:
                _, _, index, point = min(candidates, key=lambda item: item[:3])
                agent.forced_state = unit.states[index]
                agent.trigger_target = point
        state = agent.forced_state
        if agent.fire:
            firing = state and state.kind == "FIRE"
            active = agent.fire.update(state if firing else None, self.scene.frame_current)
            if firing and not active:
                agent.forced_state = state = None
        agent.paused = bool(state and state.stop_movement)
        if state and state.kind in {"DIE", "EXPLOSION_DIE", "DEAD"} and agent.dead_at is None:
            if state.kind != "DEAD":
                agent.death_state = state.kind
            self.kill(agent, agent.visual_position, time)
            if state.kind == "DEAD":
                agent.dead_at -= self.death_duration(agent)

    def update_animation(self, agent, time, airborne):
        if agent.dead_at is not None:
            key = agent.death_state if time - agent.dead_at < self.death_duration(agent) else "DEAD"
        elif agent.forced_state:
            key = state_key(agent.forced_state)
        elif agent.climb > 0.05:
            key = "CLIMB"
        elif airborne:
            key = "JUMP"
        elif agent.velocity.length < agent.unit.idle_speed:
            key = "IDLE"
        elif agent.velocity.length >= agent.unit.run_speed:
            key = "RUN"
        else:
            key = "WALK"
        if agent.state != key:
            agent.state, agent.state_since = key, time
        agent.obj["crowd_state"] = (_STATES.index(key) if key in _STATES else
                                   len(_STATES) + next(i for i, state in enumerate(agent.unit.states)
                                                      if state_key(state) == key))
        visual = agent.visuals.get(key)
        if key == "DEAD" and (visual is None or not (
                visual.state.collection or visual.state.action)):
            dying = agent.visuals.get(agent.death_state)
            if dying and (dying.state.collection or dying.state.action):
                visual = dying
        if visual is None and key == "CLIMB":
            visual = agent.visuals.get("JUMP")
        if visual is None:
            visual = agent.visuals.get(None)
        agent.active_visual = visual
        elapsed = time - agent.state_since
        if agent.dead_at is not None and visual and visual.state:
            elapsed = time - agent.dead_at
            if visual.state.kind == "DEAD":
                elapsed -= self.death_duration(agent)
        frame = self.scene.frame_current
        for name, item in agent.visuals.items():
            active = item is visual or (key == "FIRE" and name == "FIRE_EFFECT")
            clock = elapsed
            if active and item.state and item.state.kind == "FIRE":
                clock = (frame - agent.fire.start) / self.fps
            item.update(agent, max(0.0, clock), frame, self.fps, active)
        return visual.state if visual else None

    def look_direction(self, agent):
        settings = self.settings
        if settings.look_strength <= 0:
            return agent.heading
        points = [(obj, point) for obj, point in self.look_targets if obj != agent.obj]
        if agent.forced_state and agent.forced_state.kind == "FIGHT" and agent.trigger_target is not None:
            points = [(None, agent.trigger_target)]
            distance_limit = agent.forced_state.trigger_distance
        else:
            distance_limit = settings.look_distance
        if not points and not (settings.look_object or settings.look_collection):
            return agent.heading
        if agent.look_frame == self.scene.frame_current:
            return agent.look_heading
        agent.look_frame = self.scene.frame_current
        heading = math.atan2(agent.heading.x, agent.heading.y)
        if points:
            point = min(points, key=lambda item: (item[1] - agent.position).length_squared)[1]
            delta = point - agent.position
            distance = delta.length
            if 1e-6 < flat(delta).length and distance < distance_limit:
                angle = math.atan2(delta.x, delta.y)
                weight = settings.look_strength * (1 - distance / distance_limit) ** settings.look_falloff
                heading += ((angle - heading + math.pi) % math.tau - math.pi) * weight
        previous = math.atan2(agent.look_heading.x, agent.look_heading.y)
        angle = previous + ((heading - previous + math.pi) % math.tau - math.pi) * min(
            1.0, settings.look_turn_speed / self.fps)
        agent.look_heading = Vector((math.sin(angle), math.cos(angle), 0))
        return agent.look_heading

    def update_shot_effect(self, agent):
        effect = agent.shot_effect
        if effect is None:
            return
        frame = self.scene.frame_current
        if (agent.dead_at is None and agent.state == "FIRE" and
                agent.fire.start == frame):
            effect.start(agent, frame)
        effect.update(agent, frame, self.fps)

    def pose(self, agent, time):
        settings = self.settings
        if agent.death_effect:
            agent.death_effect.update(agent, self.scene.frame_current, self.fps)
        motion = min(1.0, agent.velocity.length / max(0.01, settings.speed * 0.4))
        phase = (time * settings.hop_rate * (1 + agent.rate_jitter * settings.hop_variation)
                 + agent.phase) % 1.0
        flight = (math.sin(math.pi * phase / 0.65)
                  if phase < 0.65 and settings.hop_rate > 0 else 0.0)
        state = self.update_animation(agent, time, flight * motion * settings.hop_height > 1e-5)
        custom_motion = bool(state and (state.collection or state.action))
        if agent.dead_at is not None:
            if agent.death_origin is None:
                self.prepare_death_ground(agent, agent.visual_position)
            elapsed = max(0.0, time - agent.dead_at)
            progress = min(1.0, elapsed / settings.fall_duration)
            ease = progress * progress * (3 - 2 * progress)
            rotation = agent.death_rotation.copy()
            if not custom_motion or state.kind not in {"DIE", "EXPLOSION_DIE", "DEAD"}:
                rotation @= Quaternion(agent.death_axis, math.pi * 0.5 * ease)
            blast_time = max(0.0, time - agent.blast_at)
            if agent.blast_velocity is not None and not agent.blast_landed:
                agent.position = (agent.blast_origin + agent.blast_velocity * blast_time -
                                  _UP * (0.5 * 9.81 * blast_time * blast_time))
            if agent.active_visual and agent.unit.death_collision == "AUTO":
                self.depsgraph.update()
                shapes = contact_geometry(agent.unit, self.depsgraph, agent.active_visual)
            else:
                key = agent.unit.as_pointer()
                if key not in self.contact_shapes:
                    self.contact_shapes[key] = contact_geometry(agent.unit, self.depsgraph)
                shapes = self.contact_shapes[key]
            lift = None
            for points, triangles in shapes:
                world = [agent.position + rotation @ (point * agent.scale) for point in points]
                correction = self.ground_contact.mesh_lift(world, triangles, settings.ground_clearance)
                if correction is not None and (lift is None or correction > lift):
                    lift = correction
            height = (agent.position.z if agent.blast_velocity is not None else
                      agent.death_origin.z - 0.5 * 9.81 * elapsed * elapsed)
            if lift is not None:
                height = (agent.position.z + lift if agent.blast_landed else
                          max(height, agent.position.z + lift))
                if (agent.blast_velocity is not None and
                        agent.blast_velocity.z - 9.81 * blast_time <= 0 and lift >= -1e-6):
                    agent.blast_landed = True
                    agent.position.z = height
            elif not agent.death_ground_warning:
                message = ("No Ground Mesh surface beneath dying unit " + agent.obj.name +
                           "; falling without contact. Check ground coverage")
                settings.status = message
                print("Crowd Trails: " + message)
                agent.death_ground_warning = True
            agent.visual_position = Vector((agent.position.x, agent.position.y, height))
            agent.obj.location = agent.visual_position
            agent.obj.rotation_quaternion = rotation
            self.update_shot_effect(agent)
            return
        up = _UP.lerp(agent.normal, settings.terrain_align).normalized()
        heading = self.look_direction(agent)
        forward = heading - up * heading.dot(up)
        if forward.length < 1e-6:
            forward = _FORWARD.copy()
        forward.normalize()
        right = forward.cross(up).normalized()
        rotation = Matrix((right, forward, up)).transposed().to_quaternion()
        if custom_motion and state.kind == "JUMP":
            flight = 0.0
        height = settings.hop_height * agent.scale * (
            1 + agent.height_jitter * settings.hop_variation) * flight * motion
        lean = settings.hop_lean * flight * motion
        rotation @= Euler((lean * (1 + agent.lean_jitter * settings.hop_variation),
                            lean * agent.lean_jitter,
                            lean * agent.yaw_jitter), "XYZ").to_quaternion()
        if agent.climb > 1e-4:
            rising = min(1.0, max(0.0, agent.climb_rate) / max(settings.climb_speed * 0.5, 1e-3))
            rotation @= Quaternion(_X_AXIS, -settings.climb_lean * max(rising, 0.3))
        rotation.make_compatible(agent.obj.rotation_quaternion)
        agent.visual_position = agent.position + up * height + _UP * agent.climb
        agent.obj.location = agent.visual_position
        agent.obj.rotation_quaternion = rotation
        self.update_shot_effect(agent)

    def detect_hit(self, agent, previous_visual, time):
        if self.hit is None or agent.dead_at is not None:
            return
        point = self.hit.swept_body(previous_visual, agent.visual_position,
                                    agent.radius, agent.height)
        if point is not None:
            self.kill(agent, point, time)
            self.pose(agent, time)

    def step(self):
        settings = self.settings
        self.evaluate_frame(self.frame + 1)
        dt = 1.0 / self.fps
        time = (self.frame + 1 - settings.start_frame) * dt
        self.update_explosions(time)
        alive = [agent for agent in self.agents if agent.dead_at is None]
        for agent in alive:
            self.update_forced_state(agent, time)
            self.update_scatter(agent)
            if not agent.scattering and agent.group.switching and time >= agent.next_path_choice:
                self.choose_path(agent, time)
        alive = [agent for agent in alive if agent.dead_at is None]
        for group in self.groups:
            if not group.route or (group.switching and not group.guide):
                continue
            members = [agent for agent in group.agents
                       if agent.dead_at is None and not agent.scattering and not agent.paused]
            if group.switching:
                for agent in members:
                    slot = group.slots[agent.group_index]
                    if flat(agent.position - slot).length >= settings.stretch:
                        continue
                    route = group.routes[agent.route_index]
                    previous = route.sample(agent.route_progress)[0]
                    agent.route_progress += settings.speed * dt
                    agent.path_offset += route.sample(agent.route_progress)[0] - previous
                continue
            if not members:
                continue
            guide, _ = group.route.sample(group.distance)
            # The foremost slot is the guide's reference, not the long tail.
            lead = members[0]
            near = flat(lead.position - self.target(lead, 0.0)).length < settings.stretch
            if not near and lead.climbing:
                # A unit pinned under a pile must not hold back those who climbed past.
                near = any(flat(agent.position - self.target(agent, 0.0)).length < settings.stretch
                           for agent in members[1:])
            if near:
                reference = lead.position if group.guide else guide
                current = group.nav.sample(reference.x, reference.y)
                slow = 1 - settings.slope_slow * current[2] if current else 1.0
                distance = group.distance + settings.speed * slow * dt
                group.distance = distance if group.route.cyclic else min(group.route.length, distance)
        for group in self.groups:
            if group.guide:
                group.update_guide(self.depsgraph, self.scatter)
        buckets = defaultdict(list)
        size = settings.neighbor_radius
        for agent in alive:
            buckets[(math.floor(agent.position.x / size),
                     math.floor(agent.position.y / size))].append(agent)
        proposals = []
        for agent in alive:
            nav = agent.group.nav
            agent.climb_wish = None
            lift = agent.climb if agent.climbing and settings.climb_obstacles else 0.0
            if nav.overlaps(agent.position, lift):
                escape = nav.escape_target(agent.position)
                if escape is None:
                    if nav.nodes and not agent.obstacle_blocked:
                        message = f"{agent.obj.name}: no safe obstacle exit; waiting for clearance"
                        settings.status = message
                        print("Crowd Trails: " + message)
                    agent.obstacle_blocked = True
                    proposals.append((agent, agent.position.copy(), None))
                else:
                    if agent.obstacle_blocked:
                        settings.status = f"{agent.obj.name}: obstacle exit found; movement resumed"
                    agent.obstacle_blocked = False
                    delta = limited(flat(escape - agent.position), settings.speed * dt)
                    position, hit = nav.move(agent.position, delta, escaping=True)
                    proposals.append((agent, position, hit))
                continue
            if agent.obstacle_blocked:
                settings.status = f"{agent.obj.name}: obstacle blockage cleared; movement resumed"
                agent.obstacle_blocked = False
            if agent.paused:
                proposals.append((agent, agent.position.copy(),
                                  nav.sample(agent.position.x, agent.position.y)))
                continue
            target = self.target(agent, dt)
            steering = nav.steer(agent.position, target)
            if agent.climbing:
                steering = self.climb_steering(agent, target, steering, lift)
            sample = nav.sample(agent.position.x, agent.position.y, lift)
            slow = 1 - settings.slope_slow * sample[2] if sample else 1.0
            speed = settings.speed * slow
            arrival_speed = (speed if agent.scattering else
                             min(speed, flat(target - agent.position).length *
                                 settings.formation_strength))
            desired = steering.normalized() * arrival_speed if steering.length > 1e-6 else Vector()
            if agent.climbing and steering.length > 1e-6:
                agent.climb_wish = (steering.normalized(), arrival_speed)
            key = (math.floor(agent.position.x / size), math.floor(agent.position.y / size))
            neighbors = [other for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                         for other in buckets.get((key[0] + dx, key[1] + dy), ())]
            desired += self.flock_force(agent, neighbors)
            if self.attract and not agent.scattering:
                desired += self.attract.force(agent.position, settings.attract_radius,
                                              settings.attract_strength, settings.attract_power)
            if self.repel and not agent.scattering:
                desired += self.repel.force(agent.position, settings.repel_radius,
                                            settings.repel_strength, settings.repel_power, True)
            if nav.vertex_mode and not nav.terrain and not agent.scattering:
                desired.z = (target.z - agent.position.z) * settings.formation_strength
            velocity = agent.velocity + limited(
                limited(desired, speed) - agent.velocity, settings.acceleration * dt)
            position, hit = nav.move(agent.position, velocity * dt, lift=lift)
            proposals.append((agent, position, hit))
        climbs = {}
        for agent, position, hit in proposals:
            if agent.climbing:
                key = (math.floor(agent.position.x / size), math.floor(agent.position.y / size))
                neighbors = [other for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                             for other in buckets.get((key[0] + dx, key[1] + dy), ())]
                climbs[agent] = self.climb_height(agent, position, neighbors, dt)
        for agent, position, hit in proposals:
            previous = agent.visual_position.copy()
            if agent.climbing:
                wish = agent.climb_wish
                if wish is not None:
                    achieved = flat(position - agent.position).dot(wish[0]) / dt
                    blocked = wish[1] > 0.3 * settings.speed and achieved < 0.5 * wish[1]
                else:
                    blocked = False
                agent.pressure = (min(1.0, agent.pressure + dt * 2 * settings.climb_strength)
                                  if blocked else max(0.0, agent.pressure - dt * 1.5))
                agent.climb_rate = (climbs[agent] - agent.climb) / dt
                agent.climb = climbs[agent]
            travel = flat(position - agent.position) / dt
            agent.velocity = ((position - agent.position) / dt
                              if agent.group.guide and not self.terrain else travel)
            agent.position = position
            if travel.length > 1e-4:
                heading = agent.heading.lerp(travel.normalized(), min(1.0, dt * 8))
                if heading.length > 1e-5:
                    agent.heading = heading.normalized()
            if hit:
                agent.normal = hit[1]
            self.pose(agent, time)
            self.detect_hit(agent, previous, time)
        for agent in self.agents:
            if agent.dead_at is not None:
                self.pose(agent, time)
        self.frame += 1

    def evaluate_frame(self, frame):
        if self.scene.frame_current != frame or self.scene.frame_subframe != 0:
            with suspend_preview():
                self.scene.frame_set(frame)
        depsgraph = self.depsgraph
        depsgraph.update()
        self.explosion_volumes = explosion_surfaces(self.settings, self.scene, depsgraph)
        self.look_targets = target_points(
            self.settings.look_object, self.settings.look_collection, depsgraph)
        self.state_targets = {
            state.as_pointer(): target_points(state.trigger_object, state.trigger_collection, depsgraph)
            for group in self.groups for unit in group.types for state in unit.states
            if state.kind != "FIRE"
        }
        self.fire_volumes = fire_volume_surfaces(
            (unit for group in self.groups for unit in group.types), self.scene, depsgraph)
        self.volume_collections = volume_collection_surfaces(
            (unit for group in self.groups for unit in group.types), self.scene, depsgraph)
        obstacles = obstacle_surfaces(self.settings, depsgraph)
        if len(obstacles) != len(self.obstacles) or any(
                current.vertices != previous.vertices or current.triangles != previous.triangles
                for current, previous in zip(obstacles, self.obstacles)):
            self.obstacles = obstacles
            for group in self.groups:
                was_blocked = not group.nav.nodes
                group.nav.update_obstacles(obstacles)
                if not group.nav.nodes and not was_blocked:
                    message = f"{group.name}: navigation blocked by obstacles; waiting for clearance"
                    self.settings.status = message
                    print("Crowd Trails: " + message)
                elif group.nav.nodes and was_blocked:
                    self.settings.status = f"{group.name}: obstacle blockage cleared; movement resumed"
        self.hit = HitMeshes(self.settings, depsgraph)
        self.scatter = scatter_surface(self.settings, depsgraph)
        for group in self.groups:
            if group.guide and not group.agents:
                group.update_guide(depsgraph, self.scatter)
        self.contact_shapes = {}

    def advance(self, frame):
        if any(agent.obj.name not in bpy.data.objects for agent in self.agents):
            raise ValueError("Generated units were removed; Build / Reset Crowd")
        while self.frame < frame:
            self.step()


def build_simulation(scene, depsgraph):
    with suspend_preview():
        scene.frame_set(scene.crowd_trails.start_frame)
        depsgraph.update()
        simulation = Simulation(scene, depsgraph)
        simulation.create()
    _SIMULATIONS[scene.as_pointer()] = simulation
    scene.crowd_trails.status = (f"{len(simulation.agents)} units in "
                                f"{len(simulation.groups)} groups ready")
    return simulation


@persistent
def crowd_frame_change(scene, depsgraph=None):
    if _BUSY or not scene.crowd_trails.preview:
        return
    settings = scene.crowd_trails
    requested_frame = scene.frame_current
    requested_subframe = scene.frame_subframe
    try:
        with suspend_preview():
            simulation = _SIMULATIONS.get(scene.as_pointer())
            frame = max(settings.start_frame, requested_frame)
            if simulation is None:
                if any(obj.animation_data for obj in owned_objects(settings)):
                    raise ValueError("Generated units have animation; use Build / Reset Crowd "
                                     "to replace it with live preview")
                simulation = build_simulation(
                    scene, depsgraph if depsgraph is not None else
                    bpy.context.evaluated_depsgraph_get())
            elif depsgraph is not None:
                simulation.depsgraph = depsgraph
            if frame < simulation.frame:
                # Recreate only owned instances; seed and static snapshot are unchanged.
                simulation.create()
            simulation.advance(frame)
    except (ValueError, RuntimeError, ReferenceError) as error:
        settings.preview = False
        settings.status = f"Preview stopped: {error}"
        traceback.print_exc()
    finally:
        if scene.frame_current != requested_frame or scene.frame_subframe != requested_subframe:
            with suspend_preview():
                scene.frame_set(requested_frame, subframe=requested_subframe)


@persistent
def crowd_clear_runtime(*args):
    _SIMULATIONS.clear()


class CROWD_OT_group_add(bpy.types.Operator):
    bl_idname = "crowd_trails.group_add"
    bl_label = "Add Unit Group"
    bl_description = "Add a crowd group with its own unit types and path"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.crowd_trails
        group = settings.groups.add()
        group.name = f"Group {len(settings.groups)}"
        settings.group_index = len(settings.groups) - 1
        return {"FINISHED"}


class CROWD_OT_group_remove(bpy.types.Operator):
    bl_idname = "crowd_trails.group_remove"
    bl_label = "Remove Unit Group"
    bl_description = "Remove the group's setup; rebuild to remove its generated units"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        settings = context.scene.crowd_trails
        return 0 <= settings.group_index < len(settings.groups)

    def execute(self, context):
        settings = context.scene.crowd_trails
        settings.groups.remove(settings.group_index)
        settings.group_index = min(settings.group_index, len(settings.groups) - 1)
        return {"FINISHED"}


class CROWD_OT_default_group(bpy.types.Operator):
    bl_idname = "crowd_trails.default_group"
    bl_label = "Default Crowd"
    bl_description = "Edit the default group (existing single-path setups)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        context.scene.crowd_trails.group_index = -1
        return {"FINISHED"}


class CROWD_OT_path_add(bpy.types.Operator):
    bl_idname = "crowd_trails.path_add"
    bl_label = "Add Extra Path"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        group = active_group(context.scene.crowd_trails)
        group.paths.add()
        group.path_index = len(group.paths) - 1
        return {"FINISHED"}


class CROWD_OT_path_remove(bpy.types.Operator):
    bl_idname = "crowd_trails.path_remove"
    bl_label = "Remove Extra Path"
    bl_description = "Remove the path assignment without deleting its curve"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        group = active_group(context.scene.crowd_trails)
        return 0 <= group.path_index < len(group.paths)

    def execute(self, context):
        group = active_group(context.scene.crowd_trails)
        group.paths.remove(group.path_index)
        group.path_index = max(0, min(group.path_index, len(group.paths) - 1))
        return {"FINISHED"}


class CROWD_OT_hit_add(bpy.types.Operator):
    bl_idname = "crowd_trails.hit_add"
    bl_label = "Add Hit Collection"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.crowd_trails
        settings.hit_collections.add()
        settings.hit_collection_index = len(settings.hit_collections) - 1
        return {"FINISHED"}


class CROWD_OT_hit_remove(bpy.types.Operator):
    bl_idname = "crowd_trails.hit_remove"
    bl_label = "Remove Hit Collection"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        settings = context.scene.crowd_trails
        return 0 <= settings.hit_collection_index < len(settings.hit_collections)

    def execute(self, context):
        settings = context.scene.crowd_trails
        settings.hit_collections.remove(settings.hit_collection_index)
        settings.hit_collection_index = max(0, min(settings.hit_collection_index,
                                                  len(settings.hit_collections) - 1))
        return {"FINISHED"}


class CROWD_OT_explosion_add(bpy.types.Operator):
    bl_idname = "crowd_trails.explosion_add"
    bl_label = "Add Explosion"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.crowd_trails
        explosion = settings.explosions.add()
        explosion.name = f"Explosion {len(settings.explosions)}"
        settings.explosion_index = len(settings.explosions) - 1
        if context.object and context.object.type == "MESH" and not context.object.get("crowd_owner"):
            explosion.volume = context.object
        return {"FINISHED"}


class CROWD_OT_explosion_remove(bpy.types.Operator):
    bl_idname = "crowd_trails.explosion_remove"
    bl_label = "Remove Explosion"
    bl_description = "Remove this blast assignment without deleting its mesh; rebuild or rebake"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        settings = context.scene.crowd_trails
        return 0 <= settings.explosion_index < len(settings.explosions)

    def execute(self, context):
        settings = context.scene.crowd_trails
        settings.explosions.remove(settings.explosion_index)
        settings.explosion_index = max(0, min(settings.explosion_index, len(settings.explosions) - 1))
        return {"FINISHED"}


class CROWD_OT_explosion_detonate(bpy.types.Operator):
    bl_idname = "crowd_trails.explosion_detonate"
    bl_label = "Detonate Now"
    bl_description = "Schedule this explosion at the current frame and replay live preview; rebake baked crowds"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        settings = context.scene.crowd_trails
        return (0 <= settings.explosion_index < len(settings.explosions) and
                context.scene.frame_current >= settings.start_frame)

    def execute(self, context):
        scene = context.scene
        settings = scene.crowd_trails
        explosion = settings.explosions[settings.explosion_index]
        if explosion.volume is None:
            self.report({"ERROR"}, "Assign a Blast Volume before detonating")
            return {"CANCELLED"}
        frame = scene.frame_current
        explosion.use_frame = True
        explosion.frame = frame
        try:
            if settings.preview:
                with suspend_preview():
                    simulation = build_simulation(scene, context.evaluated_depsgraph_get())
                    simulation.advance(frame)
                settings.status = f"{explosion.name}: replayed to frame {frame}"
            else:
                settings.status = f"{explosion.name}: scheduled at {frame}; rebuild or rebake"
        except (ValueError, RuntimeError) as error:
            settings.preview = False
            settings.status = f"Detonation failed: {error}"
            self.report({"ERROR"}, settings.status)
            return {"CANCELLED"}
        finally:
            with suspend_preview():
                scene.frame_set(frame)
        return {"FINISHED"}


class CROWD_OT_unit_add(bpy.types.Operator):
    bl_idname = "crowd_trails.unit_add"
    bl_label = "Add Unit Type"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = active_group(context.scene.crowd_trails)
        settings.units.add()
        settings.unit_index = len(settings.units) - 1
        return {"FINISHED"}


class CROWD_OT_unit_remove(bpy.types.Operator):
    bl_idname = "crowd_trails.unit_remove"
    bl_label = "Remove Unit Type"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = active_group(context.scene.crowd_trails)
        if 0 <= settings.unit_index < len(settings.units):
            settings.units.remove(settings.unit_index)
            settings.unit_index = max(0, min(settings.unit_index, len(settings.units) - 1))
        return {"FINISHED"}


def loose_collision_parts(mesh, matrix):
    faces = [tuple(face.vertices) for face in mesh.polygons]
    linked = defaultdict(list)
    for index, face in enumerate(faces):
        for vertex in face:
            linked[vertex].append(index)
    seen = set()
    for start in range(len(faces)):
        if start in seen:
            continue
        pending = [start]
        seen.add(start)
        indices, vertices, polygons = {}, [], []
        while pending:
            face = faces[pending.pop()]
            for vertex in face:
                if vertex in indices:
                    continue
                indices[vertex] = len(vertices)
                vertices.append(matrix @ mesh.vertices[vertex].co)
                for neighbor in linked[vertex]:
                    if neighbor not in seen:
                        seen.add(neighbor)
                        pending.append(neighbor)
            polygons.append([indices[vertex] for vertex in face])
        yield vertices, polygons


def collision_parts(collection, depsgraph):
    for obj, matrix in collection_geometry(collection, depsgraph):
        if obj.type == "MESH":
            parts = loose_collision_parts(obj.data, matrix)
            for vertices, faces in parts:
                yield obj.name, vertices, faces
        elif obj.type in {"CURVE", "SURFACE", "FONT", "META"}:
            mesh = obj.to_mesh()
            try:
                if mesh is not None:
                    for vertices, faces in loose_collision_parts(mesh, matrix):
                        yield obj.name, vertices, faces
            finally:
                obj.to_mesh_clear()
        else:
            corners = box_corners(obj.bound_box[0], obj.bound_box[6])
            yield obj.name, [matrix @ corner for corner in corners], _BOX_FACES


class CROWD_OT_setup_collision_parts(bpy.types.Operator):
    bl_idname = "crowd_trails.setup_collision_parts"
    bl_label = "Setup Separated Collision Meshes"
    bl_description = "Copy each disconnected surface of the unit source into a new collision collection"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        unit = active_unit(context.scene.crowd_trails)
        return unit is not None and unit.collection is not None and context.mode == "OBJECT"

    def execute(self, context):
        settings = context.scene.crowd_trails
        unit = active_unit(settings)
        try:
            if unit.collection == context.scene.collection or (
                    settings.output and collection_contains(unit.collection, settings.output)):
                raise ValueError("Choose a unit source collection without generated units")
            parts = list(collision_parts(unit.collection, context.evaluated_depsgraph_get()))
            if not parts:
                raise ValueError("Unit source has no surfaces to separate")
        except (ValueError, RuntimeError) as error:
            settings.status = str(error)
            self.report({"ERROR"}, settings.status)
            return {"CANCELLED"}
        collection = bpy.data.collections.new(f"{unit.collection.name} - Death Collisions")
        collection.hide_render = True
        context.scene.collection.children.link(collection)
        for index, (name, vertices, faces) in enumerate(parts, 1):
            center = sum(vertices, Vector()) / len(vertices)
            mesh = bpy.data.meshes.new(f"Collision {index:03d} - {name}")
            mesh.from_pydata([point - center for point in vertices], [], faces)
            mesh.update()
            obj = bpy.data.objects.new(mesh.name, mesh)
            obj.location = center
            obj.display_type = "WIRE"
            obj.hide_render = True
            collection.objects.link(obj)
        unit.collision_parts = collection
        unit.death_collision = "PARTS"
        settings.status = f"Created {len(parts)} collision meshes; Build / Reset Crowd"
        self.report({"INFO"}, settings.status)
        return {"FINISHED"}


class CROWD_OT_state_add(bpy.types.Operator):
    bl_idname = "crowd_trails.state_add"
    bl_label = "Add Animation State"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return active_unit(context.scene.crowd_trails) is not None

    def execute(self, context):
        unit = active_unit(context.scene.crowd_trails)
        used = {state.kind for state in unit.states}
        state = unit.states.add()
        state.kind = next((kind for kind in _STATES if kind not in used), "CUSTOM")
        state.name = f"Unique {len(unit.states)}"
        unit.state_index = len(unit.states) - 1
        return {"FINISHED"}


class CROWD_OT_state_presets(bpy.types.Operator):
    bl_idname = "crowd_trails.state_presets"
    bl_label = "Add Standard States"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return active_unit(context.scene.crowd_trails) is not None

    def execute(self, context):
        unit = active_unit(context.scene.crowd_trails)
        used = {state.kind for state in unit.states}
        for kind in _STATES[:-1]:
            if kind not in used:
                unit.states.add().kind = kind
        return {"FINISHED"}


class CROWD_OT_state_remove(bpy.types.Operator):
    bl_idname = "crowd_trails.state_remove"
    bl_label = "Remove Animation State"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        unit = active_unit(context.scene.crowd_trails)
        return unit is not None and 0 <= unit.state_index < len(unit.states)

    def execute(self, context):
        unit = active_unit(context.scene.crowd_trails)
        removed = unit.state_index + 1
        if unit.state_override == removed:
            unit.state_override = 0
        elif unit.state_override > removed:
            unit.state_override -= 1
        unit.states.remove(unit.state_index)
        unit.state_index = max(0, min(unit.state_index, len(unit.states) - 1))
        return {"FINISHED"}


class CROWD_OT_build(bpy.types.Operator):
    bl_idname = "crowd_trails.build"
    bl_label = "Build / Reset Crowd"
    bl_description = "Replace generated units and their baked animation; initialize navigation"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        global _BUSY
        _BUSY = True
        settings = context.scene.crowd_trails
        settings.preview = False
        try:
            build_simulation(context.scene, context.evaluated_depsgraph_get())
            context.scene.frame_set(settings.start_frame)
            settings.preview = True
        except (ValueError, RuntimeError) as error:
            settings.status = str(error)
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        finally:
            _BUSY = False
        return {"FINISHED"}


class CROWD_OT_bake(bpy.types.Operator):
    bl_idname = "crowd_trails.bake"
    bl_label = "Bake Keyframes"
    bl_description = "Rebuild and bake generated unit transforms and death flags; disables live preview"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        global _BUSY
        scene = context.scene
        settings = scene.crowd_trails
        previous = scene.frame_current
        settings.preview = False
        _BUSY = True
        muted_curves = set()
        context.window_manager.progress_begin(settings.start_frame, settings.end_frame + 1)
        try:
            simulation = build_simulation(scene, context.evaluated_depsgraph_get())
            baked_objects = [obj for obj in settings.output.objects
                             if obj.get("crowd_owner") == settings.owner_id]
            visuals = [visual for agent in simulation.agents for visual in agent.visuals.values()]
            for agent in simulation.agents:
                if agent.death_effect:
                    visuals.append(agent.death_effect.visual)
                if agent.shot_effect:
                    visuals.extend(visual for _, _, visual in agent.shot_effect.variants)
            for frame in range(settings.start_frame, settings.end_frame + 1):
                simulation.advance(frame)
                for agent in simulation.agents:
                    obj = agent.obj
                    obj.keyframe_insert("location", frame=frame, group="Crowd")
                    obj.keyframe_insert("rotation_quaternion", frame=frame, group="Crowd")
                    obj.keyframe_insert('["crowd_dead"]', frame=frame, group="Crowd")
                    obj.keyframe_insert('["crowd_state"]', frame=frame, group="Crowd")
                    obj.animation_data.action["crowd_owner"] = settings.owner_id
                    for visual in agent.visuals.values():
                        visual.bake(frame)
                    if agent.death_effect:
                        agent.death_effect.bake(agent, frame, simulation.fps)
                    if agent.shot_effect:
                        agent.shot_effect.bake(agent, frame, simulation.fps)
                # Accumulated bake keys must not override the next simulated pose.
                for obj in baked_objects:
                    for curve in action_curves(obj):
                        curve.mute = True
                        muted_curves.add(curve)
                for visual in visuals:
                    for strip in visual.clocks:
                        for curve in strip.fcurves:
                            curve.mute = True
                            muted_curves.add(curve)
                context.window_manager.progress_update(frame)
            for curve in muted_curves:
                curve.mute = False
            muted_curves.clear()
            settings.status = (f"Baked {len(simulation.agents)} units, "
                               f"frames {settings.start_frame}-{settings.end_frame}")
            _SIMULATIONS.pop(scene.as_pointer(), None)
            scene.frame_set(previous)
        except (ValueError, RuntimeError) as error:
            settings.status = f"Bake failed: {error}"
            self.report({"ERROR"}, settings.status)
            return {"CANCELLED"}
        finally:
            for curve in muted_curves:
                curve.mute = False
            context.window_manager.progress_end()
            _BUSY = False
        return {"FINISHED"}


class CROWD_OT_slope_weights(bpy.types.Operator):
    bl_idname = "crowd_trails.slope_weights"
    bl_label = "Write Slope Weights"
    bl_description = "Write CrowdSlope vertex group: 0 flat, 1 at/above maximum slope"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        settings = context.scene.crowd_trails
        obj = settings.ground
        if obj is None or not obj.is_editable or context.mode != "OBJECT":
            self.report({"ERROR"}, "Choose an editable ground mesh and use Object Mode")
            return {"CANCELLED"}
        if abs(obj.matrix_world.determinant()) < 1e-12:
            self.report({"ERROR"}, "Ground has zero scale")
            return {"CANCELLED"}
        group = obj.vertex_groups.get("CrowdSlope") or obj.vertex_groups.new(name="CrowdSlope")
        normal_matrix = obj.matrix_world.to_3x3().inverted().transposed()
        for vertex in obj.data.vertices:
            normal = (normal_matrix @ vertex.normal).normalized()
            angle = math.acos(max(-1, min(1, normal.dot(_UP))))
            group.add([vertex.index], slope_weight(angle, settings.max_slope, settings.slope_power),
                      "REPLACE")
        settings.status = f"Wrote CrowdSlope on {obj.name}"
        return {"FINISHED"}


def create_path(context, points):
    if len(points) < 2:
        raise ValueError("Paint at least two path points")
    settings = context.scene.crowd_trails
    Route(points, settings.paint_closed)
    data = bpy.data.curves.new("Crowd Painted Path", "CURVE")
    data.dimensions = "3D"
    spline = data.splines.new("POLY")
    spline.use_cyclic_u = settings.paint_closed
    spline.points.add(len(points) - 1)
    for point, value in zip(spline.points, points):
        point.co = (*value, 1.0)
    obj = bpy.data.objects.new("Crowd Painted Path", data)
    context.scene.collection.objects.link(obj)
    obj.show_in_front = True
    obj.hide_render = True
    group = active_group(settings)
    if settings.paint_multiple and group.path is not None:
        group.paths.add().object = obj
        group.path_index = len(group.paths) - 1
    else:
        group.path = obj
    return obj


class BrushProjection:
    def __init__(self, settings, depsgraph, plane):
        self.plane = plane
        surface = None
        if settings.paint_projection == "SURFACE":
            surface = settings.paint_surface
            if surface is None:
                raise ValueError("Choose a Projection Surface before painting")
        elif settings.paint_projection == "AUTO":
            surface = settings.ground
        self.surface = MeshSurface(surface, depsgraph) if surface else None

    def project(self, origin, direction):
        if self.surface is not None:
            return self.surface.tree.ray_cast(origin, direction)[0]
        if abs(direction.z) < 1e-6:
            return None
        distance = (self.plane - origin.z) / direction.z
        return origin + direction * distance if distance >= 0 else None


def commit_painted_paths(context, strokes):
    if not strokes:
        raise ValueError("Paint at least one path before accepting")
    for points in strokes:
        Route(points, context.scene.crowd_trails.paint_closed)
    return [create_path(context, points) for points in strokes]


class CROWD_OT_paint_path(bpy.types.Operator):
    bl_idname = "crowd_trails.paint_path"
    bl_label = "Paint Path"
    bl_description = "LMB drag using Projection; each drag is a path in Multiple mode; Enter accept all"
    bl_options = {"REGISTER", "UNDO", "BLOCKING"}

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D" and context.mode == "OBJECT"

    def invoke(self, context, event):
        import gpu
        from gpu_extras.batch import batch_for_shader

        self.points = []
        self.strokes = []
        self.dragging = False
        self.area = context.area
        self.region = next(region for region in self.area.regions if region.type == "WINDOW")
        self.view = context.space_data.region_3d
        settings = context.scene.crowd_trails
        self.multiple = settings.paint_multiple
        self.closed = settings.paint_closed
        try:
            self.projection = BrushProjection(settings, context.evaluated_depsgraph_get(),
                                              context.scene.cursor.location.z)
        except (ValueError, RuntimeError) as error:
            self.report({"ERROR"}, str(error))
            return {"CANCELLED"}
        self.shader = gpu.shader.from_builtin("UNIFORM_COLOR")
        self.batch_builder = batch_for_shader
        self.handle = bpy.types.SpaceView3D.draw_handler_add(self.draw_path, (), "WINDOW", "POST_VIEW")
        context.window_manager.modal_handler_add(self)
        self.area.header_text_set("Crowd Paths: LMB drag | Enter accept all | Esc cancel all | MMB navigate")
        context.window.cursor_modal_set("PAINT_BRUSH")
        return {"RUNNING_MODAL"}

    def draw_path(self):
        if bpy.context.area != self.area:
            return
        self.shader.bind()
        self.shader.uniform_float("color", (0.1, 0.8, 1.0, 1.0))
        for points in self.strokes + [self.points]:
            if len(points) >= 2:
                vertices = points + [points[0]] if self.closed else points
                self.batch_builder(self.shader, "LINE_STRIP", {"pos": vertices}).draw(self.shader)

    def finish(self, context):
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
        self.area.header_text_set(None)
        context.window.cursor_modal_restore()
        self.area.tag_redraw()

    def cancel(self, context):
        self.finish(context)

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"}:
            self.finish(context)
            return {"CANCELLED"}
        if event.type in {"RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            strokes = self.strokes + ([self.points] if len(self.points) >= 2 else [])
            if not strokes:
                self.report({"WARNING"}, "Drag to paint at least two points before accepting")
                return {"RUNNING_MODAL"}
            try:
                commit_painted_paths(context, strokes)
            except ValueError as error:
                self.report({"ERROR"}, str(error))
                self.finish(context)
                return {"CANCELLED"}
            self.finish(context)
            return {"FINISHED"}
        if event.type in {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            return {"PASS_THROUGH"}
        if event.type == "LEFTMOUSE":
            self.dragging = event.value == "PRESS"
            if event.value == "RELEASE" and self.multiple:
                if len(self.points) >= 2:
                    self.strokes.append(self.points)
                elif self.points:
                    self.report({"WARNING"}, "Stroke too short; drag to paint at least two points")
                self.points = []
                self.area.tag_redraw()
        if self.dragging and event.type in {"MOUSEMOVE", "LEFTMOUSE"}:
            coord = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
            if not (0 <= coord[0] < self.region.width and 0 <= coord[1] < self.region.height):
                return {"RUNNING_MODAL"}
            origin = view3d_utils.region_2d_to_origin_3d(self.region, self.view, coord)
            direction = view3d_utils.region_2d_to_vector_3d(self.region, self.view, coord)
            point = self.projection.project(origin, direction)
            if point is not None and (not self.points or
                    (point - self.points[-1]).length >= context.scene.crowd_trails.brush_spacing):
                self.points.append(point.copy())
                self.area.tag_redraw()
        return {"RUNNING_MODAL"}


class CROWD_UL_units(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "collection", text="", icon="OUTLINER_COLLECTION")
        layout.prop(item, "count", text="")


class CROWD_UL_groups(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "name", text="", emboss=False, icon="OUTLINER_COLLECTION")
        guide = item.vertex_guide or item.path
        layout.label(text=guide.name if guide else "No guide")


class CROWD_UL_paths(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "object", text="", icon="CURVE_DATA")


class CROWD_UL_hits(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "collection", text="", icon="OUTLINER_COLLECTION")


class CROWD_UL_states(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        label = item.name if item.kind == "CUSTOM" else item.kind.replace("_", " ").title()
        layout.label(text=f"{index + 1}. {label}", icon="ACTION")
        source = item.fire_collection if item.kind == "FIRE" else item.collection
        layout.label(text=source.name if source else "Base collection")


class CROWD_UL_explosions(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        layout.prop(item, "name", text="", emboss=False, icon="FORCE_EXPLOSION")
        layout.label(text=item.volume.name if item.volume else "No blast volume")


class CROWD_PT_main(bpy.types.Panel):
    bl_label = "Crowd Trails"
    bl_idname = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.crowd_trails
        layout.label(text="Unit Groups")
        layout.operator("crowd_trails.default_group", depress=settings.group_index < 0)
        row = layout.row()
        row.template_list("CROWD_UL_groups", "", settings, "groups", settings, "group_index", rows=2)
        col = row.column(align=True)
        col.operator("crowd_trails.group_add", text="", icon="ADD")
        col.operator("crowd_trails.group_remove", text="", icon="REMOVE")
        group = active_group(settings)
        layout.label(text="Default Crowd" if group == settings else group.name)
        layout.prop(group, "vertex_guide")
        if group.vertex_guide:
            layout.label(text="One unit per vertex; counts set the mix.")
            layout.prop(group, "guide_clearance")
            layout.prop(group, "guide_paths")
        row = layout.row()
        row.template_list("CROWD_UL_units", "", group, "units", group, "unit_index", rows=3)
        col = row.column(align=True)
        col.operator("crowd_trails.unit_add", text="", icon="ADD")
        col.operator("crowd_trails.unit_remove", text="", icon="REMOVE")
        if 0 <= group.unit_index < len(group.units):
            unit = group.units[group.unit_index]
            row = layout.row(align=True)
            row.prop(unit, "radius")
            row.prop(unit, "height")
            layout.prop(unit, "scale")
            box = layout.box()
            box.prop(unit, "death_collision")
            if unit.death_collision == "BODY":
                box.prop(unit, "collision_body")
            elif unit.death_collision == "PARTS":
                box.prop(unit, "collision_parts")
            box.operator("crowd_trails.setup_collision_parts", icon="MESH_DATA")
            box.prop(unit, "death_effects")
            if unit.death_effects:
                box.label(text="Each child collection is one variant:")
                for variant in unit.death_effects.children:
                    row = box.row(align=True)
                    row.label(text=variant.name)
                    row.prop(variant, "crowd_death_start", text="Start")
                    row.prop(variant, "crowd_death_end", text="End")
        layout.prop(settings, "ground")
        layout.prop(settings, "obstacles")
        layout.prop(settings, "start_frame")
        layout.prop(settings, "end_frame")
        layout.prop(settings, "seed")
        layout.operator("crowd_trails.build", icon="FILE_REFRESH")
        layout.prop(settings, "preview")
        layout.operator("crowd_trails.bake", icon="ACTION")
        layout.label(text=settings.status, icon="INFO")
        layout.label(text="Rebuild after edits. Bake before rendering.")
        layout.label(text="Sources: feet at origin, +Y forward, +Z up.")


class CROWD_PT_states(bpy.types.Panel):
    bl_label = "Animation States (Selected Unit Type)"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"

    def draw(self, context):
        layout = self.layout
        unit = active_unit(context.scene.crowd_trails)
        if unit is None:
            layout.label(text="Select a unit type first.")
            return
        layout.operator("crowd_trails.state_presets", icon="ACTION")
        row = layout.row()
        row.template_list("CROWD_UL_states", "", unit, "states", unit, "state_index", rows=4)
        col = row.column(align=True)
        col.operator("crowd_trails.state_add", text="", icon="ADD")
        col.operator("crowd_trails.state_remove", text="", icon="REMOVE")
        if 0 <= unit.state_index < len(unit.states):
            state = unit.states[unit.state_index]
            box = layout.box()
            box.prop(state, "kind")
            if state.kind == "CUSTOM":
                box.prop(state, "name")
            if state.kind == "FIRE":
                box.prop(state, "fire_volume")
                box.prop(state, "volume_collection")
                box.prop(state, "fire_collection")
                box.prop(state, "fire_variants")
                if state.fire_variants:
                    box.label(text="Each child collection is one variant:")
                    for variant in state.fire_variants.children:
                        row = box.row(align=True)
                        row.label(text=variant.name)
                        row.prop(variant, "crowd_fire_start", text="Start")
                        row.prop(variant, "crowd_fire_end", text="End")
                box.label(text="Min / Max (timing in frames)")
                for name in _FIRE_RANGES:
                    row = box.row(align=True)
                    row.label(text=state.bl_rna.properties[name].name)
                    row.prop(state, name, index=0, text="")
                    row.prop(state, name, index=1, text="")
                box.prop(state, "priority")
                box.label(text="Optional shooter pose:")
            box.prop(state, "collection")
            box.prop(state, "action")
            if state.action:
                box.prop(state, "action_object")
                box.prop(state, "action_slot")
                if len(state.action.slots) > 1:
                    for slot in state.action.slots:
                        box.label(text=slot.identifier)
            if state.kind != "FIRE":
                box.prop(state, "rate")
                if state.kind not in {"DIE", "EXPLOSION_DIE", "DEAD"}:
                    box.prop(state, "loop")
                box.prop(state, "trigger_object")
                box.prop(state, "trigger_collection")
                box.prop(state, "volume_collection")
                if state.trigger_object or state.trigger_collection:
                    box.prop(state, "trigger_distance")
                if state.trigger_object or state.trigger_collection or state.volume_collection:
                    box.prop(state, "priority")
            box.prop(state, "stop_movement")
            if state.kind == "EXPLOSION_DIE":
                box.label(text="Enable Use Explosion Die State on the blast.")
        if unit.states:
            for name in ("state_override", "idle_speed", "run_speed", "animation_phase"):
                layout.prop(unit, name)
            layout.label(text="Override > triggers > jump / speed; death wins.")
            layout.label(text="In-place Actions; private rigs use more memory.")
            layout.label(text="Blank collection uses base. Rebuild after setup edits.")


class CROWD_PT_look(bpy.types.Panel):
    bl_label = "Look At Targets"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.crowd_trails
        for name in ("look_object", "look_collection", "look_distance",
                     "look_falloff", "look_strength", "look_turn_speed"):
            self.layout.prop(settings, name)
        self.layout.label(text="Nearest target origin; whole-unit yaw, not head IK.")
        self.layout.label(text="Animated targets; navigation direction is unchanged.")


class CROWD_PT_zombie(bpy.types.Panel):
    bl_label = "Zombie Pile-Up"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.prop(context.scene.crowd_trails, "zombie_climb", text="")

    def draw(self, context):
        layout = self.layout
        settings = context.scene.crowd_trails
        layout.active = settings.zombie_climb
        for name in ("climb_strength", "climb_speed", "climb_layer", "climb_max_height",
                     "climb_obstacles", "climb_lean"):
            layout.prop(settings, name)
        group = active_group(settings)
        if group != settings:
            layout.prop(group, "zombie_climb", text=f"Climbing: {group.name}")
        layout.label(text="Blocked units climb units ahead; piles scale walls.")
        layout.label(text="Uses the Climb state (else Jump). Rebuild after edits.")


class CROWD_PT_paths(bpy.types.Panel):
    bl_label = "Paths & Surface Painting"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.crowd_trails
        group = active_group(settings)
        layout.label(text="Default Crowd" if group == settings else group.name)
        if group.vertex_guide and not group.guide_paths:
            layout.label(text="Enable Use Path Guidance to use paths.")
            return
        layout.prop(group, "path", text="Main / Spawn Path")
        if group.path and len(group.path.data.splines) == 1:
            layout.prop(group.path.data.splines[0], "use_cyclic_u", text="Closed Loop")
        row = layout.row()
        row.template_list("CROWD_UL_paths", "", group, "paths", group, "path_index", rows=2)
        col = row.column(align=True)
        col.operator("crowd_trails.path_add", text="", icon="ADD")
        col.operator("crowd_trails.path_remove", text="", icon="REMOVE")
        layout.prop(group, "random_paths")
        if group.random_paths:
            for name in ("nearest_paths", "path_radius", "switch_interval"):
                layout.prop(group, name)
            layout.label(text="Independent forward targets; formations relax.")
        layout.prop(settings, "paint_projection")
        if settings.paint_projection == "SURFACE":
            layout.prop(settings, "paint_surface")
        layout.prop(settings, "paint_multiple")
        layout.prop(settings, "paint_closed")
        layout.prop(settings, "brush_spacing")
        layout.operator("crowd_trails.paint_path", icon="GREASEPENCIL")
        layout.label(text="Multiple: each drag adds a path; Enter accepts all.")


class CROWD_PT_hits(bpy.types.Panel):
    bl_label = "Hit Collections (Animated)"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.crowd_trails
        row = layout.row()
        row.template_list("CROWD_UL_hits", "", settings, "hit_collections",
                          settings, "hit_collection_index", rows=2)
        col = row.column(align=True)
        col.operator("crowd_trails.hit_add", text="", icon="ADD")
        col.operator("crowd_trails.hit_remove", text="", icon="REMOVE")
        if settings.hit_object:
            layout.prop(settings, "hit_object", text="Legacy Hit Mesh")
        layout.label(text="Animate members, parents or collection instances.")


class CROWD_PT_explosions(bpy.types.Panel):
    bl_label = "Explosions"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.crowd_trails
        row = layout.row()
        row.template_list("CROWD_UL_explosions", "", settings, "explosions",
                          settings, "explosion_index", rows=2)
        col = row.column(align=True)
        col.operator("crowd_trails.explosion_add", text="", icon="ADD")
        col.operator("crowd_trails.explosion_remove", text="", icon="REMOVE")
        if 0 <= settings.explosion_index < len(settings.explosions):
            explosion = settings.explosions[settings.explosion_index]
            layout.prop(explosion, "volume")
            layout.prop(explosion, "use_frame")
            row = layout.row()
            row.enabled = explosion.use_frame
            row.prop(explosion, "frame")
            layout.prop(explosion, "detonate")
            layout.operator("crowd_trails.explosion_detonate", icon="FORCE_EXPLOSION")
            layout.prop(explosion, "trigger_object")
            layout.prop(explosion, "trigger_collection")
            for name in ("shockwave_strength", "strength", "lift", "falloff"):
                layout.prop(explosion, name)
            layout.prop(explosion, "use_death_state")
            if explosion.use_death_state:
                layout.label(text="Assign Explosion Die in each unit type's states.")
        layout.label(text="Closed blast mesh; trigger origins enter its volume.")
        layout.label(text="Each entry fires once per reset. Rebake after edits.")


class CROWD_PT_motion(bpy.types.Panel):
    bl_label = "Movement, Flocking & Formations"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        settings = context.scene.crowd_trails
        for name in ("speed", "acceleration", "formation", "spacing", "formation_strength"):
            layout.prop(settings, name)
        if settings.formation == "GRID":
            layout.prop(settings, "columns")
        if settings.formation == "CUSTOM":
            layout.prop(settings, "formation_mesh")
        for name in ("compress", "stretch", "flocking", "neighbor_radius",
                     "separation", "cohesion", "alignment"):
            layout.prop(settings, name)


class CROWD_PT_jumps(bpy.types.Panel):
    bl_label = "Jumps & Falling"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.crowd_trails
        for name in ("hop_height", "hop_rate", "hop_variation", "hop_lean", "terrain_align",
                     "fall_duration", "ground_clearance"):
            self.layout.prop(settings, name)


class CROWD_PT_navigation(bpy.types.Panel):
    bl_label = "Terrain & Navigation"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.crowd_trails
        for name in ("grid_cell", "grid_margin", "grid_limit", "max_slope",
                     "slope_cost", "slope_power", "slope_slow"):
            self.layout.prop(settings, name)
        self.layout.operator("crowd_trails.slope_weights", icon="GROUP_VERTEX")
        self.layout.label(text="CrowdSlope is an output/visualization map.")


class CROWD_PT_fields(bpy.types.Panel):
    bl_label = "Attraction & Repulsion"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.crowd_trails
        for name in ("attractor", "attract_radius", "attract_strength", "attract_power",
                     "repeller", "repel_radius", "repel_strength", "repel_power"):
            self.layout.prop(settings, name)


class CROWD_PT_scatter(bpy.types.Panel):
    bl_label = "Scatter / Spread"
    bl_parent_id = "CROWD_PT_main"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Crowd"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        settings = context.scene.crowd_trails
        self.layout.prop(settings, "scatter_object")
        self.layout.prop(settings, "scatter_probability")
        self.layout.label(text="Closed mesh volume; animated transforms supported.")
        self.layout.label(text="Probability per unit; rebuild after changing %.")
        self.layout.label(text="Units resume paths after clearing the volume.")


_CLASSES = (
    CROWD_PG_state, CROWD_PG_unit, CROWD_PG_path, CROWD_PG_hit_collection,
    CROWD_PG_explosion, CROWD_PG_group, CROWD_PG_settings,
    CROWD_OT_group_add, CROWD_OT_group_remove, CROWD_OT_default_group,
    CROWD_OT_path_add, CROWD_OT_path_remove, CROWD_OT_hit_add, CROWD_OT_hit_remove,
    CROWD_OT_explosion_add, CROWD_OT_explosion_remove, CROWD_OT_explosion_detonate,
    CROWD_OT_unit_add, CROWD_OT_unit_remove, CROWD_OT_setup_collision_parts,
    CROWD_OT_state_add, CROWD_OT_state_remove, CROWD_OT_state_presets,
    CROWD_OT_build, CROWD_OT_bake, CROWD_OT_slope_weights, CROWD_OT_paint_path,
    CROWD_UL_units, CROWD_UL_groups, CROWD_UL_paths, CROWD_UL_hits, CROWD_UL_states, CROWD_UL_explosions,
    CROWD_PT_main, CROWD_PT_states, CROWD_PT_look, CROWD_PT_paths, CROWD_PT_hits, CROWD_PT_motion, CROWD_PT_jumps,
    CROWD_PT_zombie, CROWD_PT_navigation, CROWD_PT_fields, CROWD_PT_scatter, CROWD_PT_explosions,
)


def register():
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    bpy.types.Scene.crowd_trails = PointerProperty(type=CROWD_PG_settings)
    bpy.types.Collection.crowd_death_start = IntProperty(
        name="Start", default=1, description="First source frame of this death effect")
    bpy.types.Collection.crowd_death_end = IntProperty(
        name="End", default=50, description="Last source frame of this death effect")
    bpy.types.Collection.crowd_fire_start = IntProperty(
        name="Start", default=1, description="First source frame of this fire effect")
    bpy.types.Collection.crowd_fire_end = IntProperty(
        name="End", default=50, description="Last source frame of this fire effect")
    bpy.app.handlers.frame_change_post.append(crowd_frame_change)
    bpy.app.handlers.load_post.append(crowd_clear_runtime)
    bpy.app.handlers.undo_post.append(crowd_clear_runtime)
    bpy.app.handlers.redo_post.append(crowd_clear_runtime)


def unregister():
    for handlers, callback in (
        (bpy.app.handlers.frame_change_post, crowd_frame_change),
        (bpy.app.handlers.load_post, crowd_clear_runtime),
        (bpy.app.handlers.undo_post, crowd_clear_runtime),
        (bpy.app.handlers.redo_post, crowd_clear_runtime),
    ):
        if callback in handlers:
            handlers.remove(callback)
    _SIMULATIONS.clear()
    del bpy.types.Scene.crowd_trails
    del bpy.types.Collection.crowd_death_start
    del bpy.types.Collection.crowd_death_end
    del bpy.types.Collection.crowd_fire_start
    del bpy.types.Collection.crowd_fire_end
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
