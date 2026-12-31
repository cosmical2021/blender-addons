# Rust GPU Crowd

An initial Blender crowd add-on with a separate Rust/wgpu compute engine. The
engine simulates path following, acceleration, obstacle avoidance and soft
agent separation on the GPU, plus rigid dynamics for crowd and ground debris;
Blender creates instances/cut meshes and bakes their transforms as normal
keyframes. There is no dependency on the example add-on or its engine.

## Install

On Windows, install `Rust_GPU_Crowd_0.15.1.zip` from Blender's **Edit > Preferences >
Add-ons > Install from Disk**, and enable **Rust GPU Crowd**. A compatible GPU
and driver are required. The Windows ZIP includes the engine executable.

To build from source, install Rust and a C++ build toolchain, run
`cargo build --release`, then copy `target\release\crowd-gpu-engine.exe` into
`crowd_gpu_addon` before zipping that folder. During development the add-on
also finds the executable in `target\release`. On another operating system,
build the engine locally and select the executable in the panel.

## Use

1. Put a character or other unit in a collection. Its origin should be at its
   feet and its forward direction should be local +Y. Keep the source out of
   the shot. Each simulated unit is an instance of this collection.
2. Create one Poly or Bezier curve with a single spline. Cyclic splines loop.
   The XY projection must have 2–128 distinct consecutive sampled points;
   lower the curve resolution if necessary.
3. In the 3D View sidebar, open **GPU Crowd**, select the collection and path,
   configure the crowd and frame range, and press **Build Preview** to inspect
   the motion on the timeline, or **Simulate and Bake** for persistent keys.
   Blender waits for the engine and keyframe creation to finish. Each bake
   creates a new collection; delete unwanted bakes manually.
   Alternatively, press **Paint Main Path**, drag in the viewport, and press
   Enter to create and assign a path, or Escape/right-click to cancel. Paint
   uses the selected ground mesh or the 3D cursor's horizontal plane, or
   choose a different Projection Surface. Middle mouse and wheel still
   navigate. Turn on Closed for loops, or Multiple to draw separate paths
   with successive drags. Backspace removes the latest stroke. Each group
   has its own paint button and list of additional path references; use the
   arrow to assign one as its main path. Removing a reference does not delete
   its curve. Enable **Switch Between Nearby Paths** on a group and enable
   **Grid Routing** to let its units choose between the main path and its
   additional paths. Selection is seeded per unit and reconsidered at the
   configured interval among the nearest reachable paths within the search
   radius. Units navigate to the selected path without teleporting. If none
   qualify, they keep their current path. Open and closed paths can be mixed.
   With switching disabled, additional paths do not affect simulation.
4. Optionally select a ground mesh. The add-on projects each resulting XY
   position vertically onto its evaluated surface at bake time and stops with
   an error if a position is outside it. Without a ground mesh, the path
   start's Z height is used. Slope Alignment optionally tilts units toward
   the ground normal. Baked transforms persist in the blend file.
5. Optionally select an obstacle collection containing mesh objects. Their
   evaluated world-space XY bounding boxes are sampled at every bake frame,
   including animated transforms and evaluated mesh changes. Agents steer
   around the boxes, which are expanded by Body Radius. Child collections are
   included; nested collection instances are not.
   Enable **Grid Routing** to route around arrangements that local steering
   cannot solve. Grid Cell sets resolution, Grid Margin bounds detours around
   paths and spawn positions, and Grid Cell Limit caps allocation. Covered
   intermediate path points are skipped; an unreachable or covered final
   destination makes the agent wait until it clears.
   With a Ground mesh selected, enable **Terrain Routing** to mark missing
   ground and surfaces steeper than Max Slope as unwalkable, and avoid
   height changes between neighboring cells that exceed that slope. Slope Weight
   makes the router favor gentler terrain; Slope Power controls the cost
   curve, and Slope Slowdown reduces speed on steeper cells. Ground is sampled
   on the navigation grid at the current scene frame.
6. Optionally select a separate Hit Collection of meshes. A living agent
   whose swept XY body circle meets a hit box stops permanently and tilts over
   in Fall Frames. The hit boxes are sampled at each frame like obstacles.
7. Optionally select Idle, Run and Dead replacement collections. The add-on
   bakes visibility switches using the speed thresholds and hit state; the
   base collection acts as the walk/fallback state. A Dead collection replaces
   the procedural fall. By default these are lightweight collection instances
   whose source animations follow the shared scene timeline.
8. Use **Add Group** for additional unit collections and paths. All groups
   are simulated together, so separation and flocking include all agents.
   Motion, hit/obstacle, ground and replacement-state settings are shared.
9. Attraction and Repel objects provide optional distance-falloff steering
   fields centered on the evaluated object origins at bake time. Their mesh
   geometry and subsequent animation do not affect the fields.
10. An optional animated Look At Object turns each living unit's whole body
    toward its evaluated origin, with distance falloff and turn-speed limits.
    Looking changes the baked facing only, not the simulated trajectory.
11. An optional Explosion Center schedules a radial blast at Detonation
    Frame. Its evaluated origin defines a circular XY blast area; affected
    units die and receive a simple ballistic throw. Configure radius,
    shockwave speed, upward throw, falloff and gravity in the panel. Add
    further independently timed blasts with **Add Explosion**.
12. An optional Scatter Mesh makes a seeded percentage of agents temporarily
    steer toward individual exits when their centers enter its animated XY
    bounding box. Normal path steering resumes after they leave.

### Mesh-accurate obstacles and hits

Enable **Mesh-Accurate Collisions** to replace obstacle and hit bounding boxes
with their evaluated world-space triangles. The Rust GPU engine sweeps each
living unit's upright cylinder against the triangles, including concave
surfaces and holes, and tests containment in closed meshes. **Body Radius**
and **Collision Body Height** are world-space dimensions; this is not
deformed character-mesh-to-mesh collision. Meshes above the cylinder do not
block or kill it. Open meshes act as surfaces, not filled volumes.

Use **Grid Routing** for complex detours; its CPU occupancy grid tests mesh
geometry instead of filling entire bounding boxes. The grid remains
conservative and can reject narrow gaps. Without Ground, each group uses its
path start height. With Ground, also enable **Terrain Routing** so collision
and navigation share sampled elevations. Different path heights without
Ground share a conservative grid that blocks geometry relevant to any group.
Terrain and obstacle animation are frame-sampled. Mesh mode allows 128 mesh
objects, **1,000,000 evaluated vertices and 1,000,000 evaluated triangles per
collection per frame**. Counts include child collections and evaluated
modifiers; polygon faces are counted after triangulation. Obstacle and Hit
collections have independent budgets. Ground and Ground Debris Collection
each have their own budget for rigid contact. The rigid solver retains
these separate budgets instead of applying
a smaller limit to their combined geometry.

Crowd mesh contact and navigation occupancy use triangle BVHs, as does rigid
contact, so nearby queries do not scan every triangle. Unchanged evaluated
mesh snapshots are shared in Blender and static collision sequences are
sent to Rust only once. Animated or deforming geometry is still sampled
every frame and can use substantial RAM and take longer to serialize.
GPU buffers request the required capacity from the adapter; insufficient
hardware storage limits produce an explicit error. The million-element
limit is a capacity limit, not a real-time performance guarantee. Nested
obstacle/hit collection instances must be
made real first.

`tests\mesh_capacity_integration.py` exercises exactly 1,000,000 vertices
and triangles, swept crowd hits, 2,000,000 combined Obstacle/Hit triangles,
rigid mesh contact, and rejection at 1,000,001 vertices or triangles.

### Explosion fracture

Enable **Fracture Units** on the main or any additional explosion. Newly killed
units are replaced with seeded, genuinely cut mesh pieces. Configure target
**Piece Count** (1–32), **Piece Scatter Speed**, and **Piece Spin**. Shockwave
strength and falloff scale scatter and spin as well as the blast impulse.
Each source mesh yields at least one piece. An object or mesh datablock name
ending exactly in `-x` (for example, `Ground-x`) keeps that mesh whole.
The legacy object-name suffix `-(X)` is also supported. These meshes still
receive explosion impulses and rigid dynamics, but are not cut, including
by later explosions. Suffixes are case-sensitive and must be at the very end:
`Ground-x.001` is not protected. If all meshes are marked, fewer than the
target count are made.

The last living evaluated pose is captured, including modifiers, rig
deformation, independent actions, hierarchy transforms, and nested unit
collection instances. Source data is unchanged. Closed meshes produce capped
chunks; open meshes produce uncapped surface fragments. Exterior materials and
UV data are retained, and caps use the first material. Meshes and
armatures/empties are supported; convert other visual
types to meshes first.
Cut caps preserve nested boundary loops and hollow cavities. Cutting uses
normalized local coordinates so tiny solids are not lost to a fixed
world-size tolerance. Invalid or unsplittable meshes still report an error
with the affected mesh and achieved piece count rather than duplicating
pieces or silently returning incomplete fracture.

Pieces now run together through a separate **Rust GPU rigid-body solver**.
The solver integrates linear and angular motion, contact impulses, bounce and
friction. Fragments use oriented-box collision proxies fitted to their mesh,
not exact fragment convex hulls. Ground and collider meshes are evaluated
and triangulated each frame; animated surface motion transfers velocity to
pieces. Use Ground for mesh terrain contact, or set **Rigid Floor Z** for a
horizontal plane. Obstacle and Hit collections act as rigid colliders.
Animated rigid colliders must retain stable triangle topology; make nested
collider instances real. Open collider meshes are surfaces.

Every later explosion also pushes already fractured pieces. Enable
**Fracture Existing Pieces** on a later explosion to cut affected fragments
again. Children inherit their parent's linear and angular motion; parents
are hidden when replaced. **Maximum Fracture Depth** bounds repeat cuts
(the initial fracture is depth one). Whole `-x` and `-(X)` meshes remain whole.
Repeated cuts rerun the GPU trajectory with the updated body activation
schedule, so rewind and baking are deterministic for the same scene/settings.
This is offline simulation, not automatic live resimulation.

Configure **Rigid Substeps**, **Contact Iterations**, **Piece Bounce**,
**Piece Friction**, and **Piece Density** in Rust GPU Rigid Pieces. Use more
substeps for fast motion or small pieces. The solver uses GPU spatial hashing
for piece-pair broadphase rather than comparing every piece with every other
piece, and a triangle BVH for mesh contact. Runtime motion can raise the
requested substep minimum up to 64 internal steps; motion beyond that bound
reports an error rather than silently tunneling. High-density piles and
complex collider meshes still increase cost. A body can have at most 128
local broadphase neighbors; excessive clustering reports an explicit error.
Animated surfaces use per-triangle sampled translation velocities. Very fast
colliders and large rotations between samples can miss contact; increase
the scene frame rate for those cases.
Rigid collision proxies can overlap the true cut surfaces and separate
touching pieces at launch; proxy contact is not mesh-exact rigid contact.
Existing intact corpses are not newly fractured.
Intact visuals disappear at detonation; pieces are hidden before it.
Preview, rewind, keyframe baking, rendering, and blend-file reload use the same
recorded piece transforms. Rebuild after edits. **Rigid Piece Limit** supports
up to 16,384 bodies including retired fracture parents, with at most
4,000,000 body-frames. Retired parents remain in the recorded history for
rewinding. JSON readback, cached matrices and Blender objects/keyframes can
use substantial RAM; thousands of pieces are not a real-time performance
guarantee.

The included `tests\rigid_large_scene.py` checks 16,384 active bodies against
mesh ground and a later shockwave over 24 frames. This scenario completed in
about 1.94 seconds on an RTX 5060 Laptop GPU, including engine startup and
JSON output parsing. This is a backend test, not a Blender fracture-generation
or keyframe-baking benchmark. `tests\rigid_engine.py` also checks 4,096 falling
bodies over 60 frames, angular contact, restitution, animated colliders,
activation/retirement, deterministic repeat, and precision/capacity errors.

### Exploding Boolean-cut ground sections

1. Prepare the areas you want to launch with your Boolean workflow. Put the
   resulting mesh objects in **Ground Debris Collection**. One object can
   contain multiple disconnected face components: each becomes an independent
   section automatically. The add-on uses the evaluated Boolean result
   without changing your source mesh or applying/deleting its modifiers.
2. Select the remaining terrain as **Ground** for debris contact, or leave
   Ground empty and use **Rigid Floor Z**. You can also select a ground object
   that is itself in the debris collection: its remaining sections are kept
   as colliders while launched sections are removed from static collision.
3. Enable **Explode Ground Pieces** on the main or an additional explosion.
   Set Detonation Frame, Blast Radius, Upward Throw, and optional scatter/spin.
   Sections whose world-space centers are inside the circular XY radius
   become rigid bodies at that frame. Other sections remain intact and static.
4. Leave **Further Fracture Ground** off to launch your existing cut sections
   without cutting again. Enable it to make **Piece Count** (1-32) fragments
   per affected section. Objects or mesh datablocks ending in `-x`, and
   objects ending in `-(X)`, stay whole (even across disconnected sections).
   Later explosions
   push existing ground debris automatically; **Fracture Existing Pieces**
   enables further cuts, using the same depth and body limits as crowd debris.
5. Enable **Ground Debris Only** to work without a Unit Collection or Path,
   or leave it off to include your crowd. Use **Build Preview** or
   **Simulate and Bake** as usual.

Ground debris and crowd fragments share one Rust GPU rigid-body batch, with
piece-pair, remaining-ground, and animated-collider contact. Intact sections
remain visible until their activation frame. Original ground objects are
temporarily hidden in the preview viewport; clearing the preview restores
their original visibility unless a bake still uses them. Bakes keep originals
hidden for viewport and rendering, and visibility ownership is saved with
the blend file. After deleting generated bake **collections**, press
**Restore Sources of Deleted Ground Bakes** to reveal the original sources.
Source mesh geometry, materials, UV maps, and vertex colors are preserved;
simulation uses independently owned meshes.

Prepare/freeze your Boolean geometry before simulation. Ground-source object
transforms can be animated and their motion is inherited on launch, but
animated deformation or changing Boolean topology reports an explicit error.
The add-on does not perform a new Boolean at detonation or dynamically rebuild
living-crowd terrain navigation after ground sections depart. For a crowd,
keep its walking path on the remaining terrain. Fragment collision remains
oriented-box based, so tightly fitted cut sections can separate at launch.
Ground source geometry is limited to 1,000,000 evaluated vertices and triangles,
and ground-section preview/bake history to 4,000,000 object-frames.

`tests\ground_debris_integration.py` checks Boolean evaluation, loose parts,
upward launches, later shocks and cuts, static-collider removal, materials,
UVs and vertex colors, mixed crowd/ground simulation, preview/bake/reload,
failure cleanup, and 2,048 prefractured sections in one GPU simulation.

### Independent actions and custom states

Enable **Independent Actions** to give each unit and state a private object
hierarchy and action clock. Active object and shape-key actions are used by
default; optional Walk, Idle, Run, and Dead Action fields override one object
per state. Choose its Action Target when the collection has multiple objects.
For multi-slot actions, enter the OBJECT slot identifier if it cannot be
selected automatically. Actions should be in-place, with +Y forward. The
playback phase varies deterministically by unit; Dead plays once and holds.

Add custom states with replacement collections and/or action overrides.
Their object and collection trigger origins are sampled each frame. Among
triggers within range, higher priority wins, then distance and list order.
The keyframeable **Override Slot** selects a 1-based custom state; zero
restores automatic selection. Death always takes priority. Custom states can
loop or play once, at a configurable rate. They change animation only; they
do not pause movement. Preview and bake use the same recorded state choices.

Private hierarchies cost more memory than collection instances. Include rig
parents in the source collection. Internal modifier and constraint targets
are remapped; external targets remain shared. Nested collection instances,
source NLA stacks, and drivers are not supported in this mode. Bake NLA and
drivers to active actions first. Animated shape-key meshes are copied per
unit and state; other animated object data is not supported. Shared material
animation still follows the scene timeline. Action settings are shared across
groups, and an explicitly selected target must belong to each relevant source.

Preview calculates the entire range once on the GPU and caches it in memory;
scrubbing and rewinding use the same poses as baking. It does not recompute
automatically after editing settings or scene objects: press **Build Preview**
again. Preview is frame-sampled, does not render, and its cache is lost on
reload or undo. If a saved file contains a frozen preview, rebuild it or use
**Clear Preview**. A bake is a separate collection; clear the preview to avoid
seeing both at once. Preview can use substantial memory for large crowds.

## Scope and limitations

This is **not feature parity** with Crowd Trails. It currently supports
multiple groups and paths, grid/wedge/ring/single-file/mesh initial formations,
speed, acceleration, separation/cohesion/alignment, attraction and repulsion,
procedural hopping, whole-unit look-at,
animated box or mesh obstacles and hit areas, timed radial explosions and fracture,
explodable Boolean-prepared ground sections,
procedural falling, optional static ground projection and baked
transforms, path painting and nearby-path switching, and basic idle/run/dead
collection switching. Living-crowd terrain sampling remains static. It has no
mesh-volume animation triggers, mesh-volume explosions, pile-up, or
automatic interactive resimulation.
Path and ground are sampled at bake time; crowd steering runs in XY and ground
height is applied afterward. Fractured rigid bodies run in 3D. Terrain routing uses sampled face normals and
cell-center elevations, so thin cliffs or gaps between grid samples can be
missed. Its GPU boundary check samples the swept path and body perimeter;
it is not exact mesh collision. It does not prevent airborne units from
leaving the ground. Separation is a steering force, not a hard collision
guarantee. Bakes do not update automatically after edits.

In default box mode, obstacles are conservative axis-aligned XY rectangles;
vertical clearance is ignored. Mesh mode uses the triangles and cylinder
described above. Local corner steering can
get stuck in complex arrangements and does not guarantee a route through
mazes unless grid routing is enabled. Grid routing uses a conservative
2D occupancy grid and CPU flow fields to guide GPU steering; it can reject
narrow passages, falls back to local steering when starting inside an obstacle,
and makes agents wait when starting in terrain-blocked cells. It does not
search for an alternate final destination. Its fixed
bounds can also exclude a viable detour. Initial formation layouts do not
maintain their exact shape while moving. Motion is swept against the boxes between sampled frames, but a fast
moving obstacle can cross an agent between frames. If an obstacle moves over
an agent, it attempts to escape rather than teleporting. Use up to 128 mesh
obstacles per frame.

In box mode, hits use expanded axis-aligned XY rectangles and may
therefore trigger above or below the visible object. They do not perform
rigid-body physics; use Independent Actions for death animation. A fast moving hit
object can pass across an agent between sampled frames without a hit.
Explosions are radial XY tests rather than mesh-volume tests. Unfractured
airborne corpses retain the simple ballistic motion without rigid contact;
fractured pieces use the GPU rigid solver. Fracture is optional; additional
explosion effects are not generated.
Scatter uses the mesh's animated XY bounding box rather than its actual volume;
the chosen direction remains fixed for each agent and can be blocked by
obstacles. It does not search for a globally reachable exit.

The simulation compares each agent with all others, so cost is quadratic. GPU
readback and Blender keyframing happen per frame. Limits are 2,000 agents,
2,000 frames, and 1,000,000 agent-frames. High counts can be slow or use
substantial memory. Up to 32 groups and 1,024 total path points are supported.
The engine requires a real GPU compute adapter and reports
errors rather than silently switching to a CPU simulation.
