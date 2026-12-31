import json
import math
import os
import subprocess
import sys
import tempfile
from copy import deepcopy
from types import SimpleNamespace

import bpy
from mathutils import Vector


ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import crowd_gpu_addon as addon


def engine_run(payload, directory):
    source = os.path.join(directory, "input.json")
    target = os.path.join(directory, "output.json")
    with open(source, "w", encoding="utf-8") as file:
        json.dump(payload, file)
    result = subprocess.run(
        [addon._engine_path(bpy.context.scene.gpu_crowd), source, target],
        capture_output=True, text=True, encoding="utf-8", errors="replace", check=False,
    )
    if result.returncode:
        return result, None
    with open(target, encoding="utf-8") as file:
        return result, json.load(file)


addon.register()
scene = bpy.context.scene
area = next(area for area in bpy.context.screen.areas if area.type == "VIEW_3D")
region = next(region for region in area.regions if region.type == "WINDOW")
brush = SimpleNamespace(_area=area, _region=region, _region_3d=area.spaces.active.region_3d,
                        _points=[], _full=False, _surface=None, report=lambda *_args: None)
with bpy.context.temp_override(area=area, region=region):
    for offset in (-100, 100):
        event = SimpleNamespace(mouse_x=region.x + region.width // 2 + offset,
                                mouse_y=region.y + region.height // 2)
        addon.GPUCROWD_OT_paint_path._sample(brush, bpy.context, event)
assert len(brush._points) == 2 and all(abs(point.z) < 1e-5 for point in brush._points)
with tempfile.TemporaryDirectory(prefix="crowd_gpu_test_") as folder:
    payload = {
        "points": [[0.0, 0.0], [10.0, 0.0]],
        "agents": [{"position": [0.0, 0.0], "lateral": 0.0}],
        "frames": 30, "dt": 1.0 / 24.0, "speed": 2.0,
        "acceleration": 10.0, "radius": 0.3, "separation": 2.0, "cyclic": False,
    }
    result, output = engine_run(payload, folder)
    assert result.returncode == 0, result.stderr
    assert len(output["frames"]) == 30
    assert output["frames"][-1][0][0] > 1.0, output
    assert "Cpu" not in output["adapter"], output["adapter"]
    _, repeat = engine_run(payload, folder)
    assert output["frames"] == repeat["frames"]
    invalid_payload = deepcopy(payload)
    invalid_payload["scatter"] = [[0.0, 0.0, 1.0, 1.0]]
    invalid, _ = engine_run(invalid_payload, folder)
    assert invalid.returncode != 0 and "Scatter" in invalid.stderr
    invalid_payload = deepcopy(payload)
    invalid_payload["gravity"] = 0.0
    invalid, _ = engine_run(invalid_payload, folder)
    assert invalid.returncode != 0 and "Gravity" in invalid.stderr
    invalid_payload = deepcopy(payload)
    invalid_payload["explosions"] = [{"frame": 30, "position": [0.0, 0.0], "radius": 1.0,
                                      "strength": 1.0, "speed": 1.0, "upward": 1.0, "falloff": 1.0}]
    invalid, _ = engine_run(invalid_payload, folder)
    assert invalid.returncode != 0 and "explosion" in invalid.stderr
    routed = deepcopy(payload)
    routed.update({"points": [[0.0, 0.0], [6.0, 0.0]], "frames": 480,
                   "radius": 0.15, "grid_routing": True, "grid_cell": 0.25,
                   "grid_margin": 4.0, "grid_limit": 100000})
    walls = [[1.0, -2.0, 1.5, 2.0], [-1.5, 1.5, 1.5, 2.0], [-1.5, -2.0, 1.5, -1.5]]
    routed["obstacles"] = [walls] * routed["frames"]
    result, maze = engine_run(routed, folder)
    assert result.returncode == 0, result.stderr
    positions = [frame[0] for frame in maze["frames"]]
    assert min(p[0] for p in positions) < -1.5
    assert positions[-1][0] > 4.0, positions[-1]
    assert not any(b[0] - 0.149 < p[0] < b[2] + 0.149 and
                   b[1] - 0.149 < p[1] < b[3] + 0.149 for p in positions for b in walls)
    invalid_grid = deepcopy(routed)
    invalid_grid["grid_limit"] = 100
    invalid, _ = engine_run(invalid_grid, folder)
    assert invalid.returncode != 0 and "Grid Cell Limit" in invalid.stderr
    routed["frames"] = 180
    routed["obstacles"] = [[[1.0, -20.0, 1.3, 20.0]]] * 50 + [[]] * 130
    result, doorway = engine_run(routed, folder)
    assert result.returncode == 0, result.stderr
    assert doorway["frames"][49][0][0] < 0.8
    assert doorway["frames"][-1][0][0] > 2.0
    routed["obstacles"] = [[[5.8, -1.0, 6.2, 1.0]]] * routed["frames"]
    result, blocked_goal = engine_run(routed, folder)
    assert result.returncode == 0, result.stderr
    assert blocked_goal["frames"][-1][0][0] < 0.1
    routed["points"] = [[0.0, 0.0], [2.0, 0.0], [6.0, 0.0]]
    routed["obstacles"] = [[[1.7, -0.8, 2.3, 0.8]]] * routed["frames"]
    result, skipped = engine_run(routed, folder)
    assert result.returncode == 0, result.stderr
    assert skipped["frames"][-1][0][0] > 4.0
    routed["points"] = [[0.0, 0.0], [6.0, 0.0]]
    routed["agents"] = [{"position": [0.0, -0.5], "lateral": 0.5},
                         {"position": [0.0, 0.5], "lateral": -0.5}]
    routed["obstacles"] = [[[2.0, -1.0, 2.5, 1.0]]] * routed["frames"]
    routed["hits"] = [[[20.0, 20.0, 21.0, 21.0]]] * routed["frames"]
    routed["explosions"] = [{"frame": 10, "position": [30.0, 30.0], "radius": 1.0,
                             "strength": 1.0, "speed": 1.0, "upward": 1.0, "falloff": 1.0}]
    result, combined = engine_run(routed, folder)
    assert result.returncode == 0, result.stderr
    assert all(agent[0] > 3.0 and agent[4] == 0 for agent in combined["frames"][-1])

    switching = deepcopy(payload)
    switching.update({
        "points": [[0.0, 0.0], [10.0, 0.0]],
        "routes": [{"points": [[0.0, 2.0], [10.0, 2.0]], "cyclic": False}],
        "agents": [{"position": [0.0, 1.4], "lateral": 0.0, "route": 0, "switch_group": 0}],
        "switch_groups": [{"routes": [0, 1], "nearest_paths": 1, "radius": 3.0, "interval_frames": 20}],
        "grid_routing": True, "grid_cell": 0.25, "grid_margin": 3.0, "grid_limit": 100000,
        "radius": 0.15, "frames": 100,
    })
    result, switched_route = engine_run(switching, folder)
    assert result.returncode == 0, result.stderr
    trajectory = [frame[0] for frame in switched_route["frames"]]
    assert trajectory[-1][1] > 1.8 and trajectory[-1][0] > 2.0, trajectory[-1]
    assert all(math.hypot(b[0] - a[0], b[1] - a[1]) <= switching["speed"] * switching["dt"] + 1e-4
               for a, b in zip(trajectory, trajectory[1:]))
    _, switched_repeat = engine_run(switching, folder)
    assert switched_route["frames"] == switched_repeat["frames"]
    blocked_switch = deepcopy(switching)
    blocked_switch["routes"][0]["points"] = [[0.0, 6.0], [10.0, 6.0]]
    blocked_switch["agents"][0]["position"] = [0.0, 3.5]
    blocked_switch["switch_groups"][0]["radius"] = 6.0
    blocked_switch["frames"] = 140
    blocked_switch["obstacles"] = [[[-20.0, 4.5, 20.0, 4.7]]] * blocked_switch["frames"]
    result, reachable_route = engine_run(blocked_switch, folder)
    assert result.returncode == 0, result.stderr
    assert reachable_route["frames"][-1][0][1] < 0.3, reachable_route["frames"][-1]
    detour_switch = deepcopy(switching)
    detour_switch["points"] = [[0.0, -5.0], [10.0, -5.0]]
    detour_switch["agents"][0]["position"] = [0.0, 0.0]
    detour_switch["switch_groups"][0]["radius"] = 6.0
    detour_switch["frames"] = 220
    detour_wall = [-1.0, 0.8, 1.0, 1.1]
    detour_switch["obstacles"] = [[detour_wall]] * detour_switch["frames"]
    result, switched_detour = engine_run(detour_switch, folder)
    assert result.returncode == 0, result.stderr
    trajectory = [frame[0] for frame in switched_detour["frames"]]
    assert trajectory[-1][0] > 4.0 and trajectory[-1][1] > 1.8, trajectory[-1]
    assert not any(detour_wall[0] - 0.149 < p[0] < detour_wall[2] + 0.149
                   and detour_wall[1] - 0.149 < p[1] < detour_wall[3] + 0.149 for p in trajectory)
    assert all(math.hypot(b[0] - a[0], b[1] - a[1]) <= detour_switch["speed"] * detour_switch["dt"] + 1e-4
               for a, b in zip(trajectory, trajectory[1:]))
    no_candidate = deepcopy(switching)
    no_candidate["switch_groups"][0]["radius"] = 0.1
    result, no_candidate_output = engine_run(no_candidate, folder)
    assert result.returncode == 0, result.stderr
    no_candidate["switch_groups"] = []
    no_candidate["agents"][0].pop("switch_group")
    result, original_route = engine_run(no_candidate, folder)
    assert result.returncode == 0, result.stderr
    assert no_candidate_output["frames"] == original_route["frames"]
    repeated_switch = deepcopy(switching)
    repeated_switch["agents"][0]["position"] = [0.0, 0.0]
    repeated_switch["switch_groups"][0].update({"nearest_paths": 2, "interval_frames": 20})
    repeated_switch["seed"] = 0
    result, changing = engine_run(repeated_switch, folder)
    assert result.returncode == 0, result.stderr
    _, changing_repeat = engine_run(repeated_switch, folder)
    assert changing["frames"] == changing_repeat["frames"]
    assert changing["frames"][40][0][1] < 0.05 and changing["frames"][90][0][1] > 0.5
    separate_groups = deepcopy(switching)
    separate_groups["routes"].extend([
        {"points": [[0.0, 10.0], [10.0, 10.0]], "cyclic": False},
        {"points": [[0.0, 12.0], [10.0, 12.0]], "cyclic": False},
    ])
    separate_groups["agents"].append({"position": [0.0, 11.4], "lateral": 0.0,
                                      "route": 2, "switch_group": 1})
    separate_groups["switch_groups"].append(
        {"routes": [2, 3], "nearest_paths": 1, "radius": 3.0, "interval_frames": 20})
    result, group_output = engine_run(separate_groups, folder)
    assert result.returncode == 0, result.stderr
    assert group_output["frames"][-1][0][1] > 1.8
    assert group_output["frames"][-1][1][1] > 11.8
    invalid_switch = deepcopy(switching)
    invalid_switch["grid_routing"] = False
    invalid, _ = engine_run(invalid_switch, folder)
    assert invalid.returncode != 0 and "switching" in invalid.stderr.lower()
    invalid_switch = deepcopy(switching)
    invalid_switch["switch_groups"][0]["routes"] = [0, 0]
    invalid, _ = engine_run(invalid_switch, folder)
    assert invalid.returncode != 0 and "switching" in invalid.stderr.lower()
    scattering_switch = deepcopy(switching)
    scattering_switch.update({"frames": 10, "scatter_probability": 1.0,
                               "scatter": [[-5.0, -5.0, 5.0, 5.0]] * 10})
    result, scattering_with_switch = engine_run(scattering_switch, folder)
    assert result.returncode == 0, result.stderr
    scattering_switch["switch_groups"] = []
    scattering_switch["agents"][0].pop("switch_group")
    result, scattering_without_switch = engine_run(scattering_switch, folder)
    assert result.returncode == 0, result.stderr
    assert scattering_with_switch["frames"] == scattering_without_switch["frames"]

    terrain_case = deepcopy(payload)
    terrain_case.update({"points": [[0.0, 0.0], [6.0, 0.0]], "frames": 220,
                         "radius": 0.15, "grid_routing": True, "grid_cell": 0.25,
                         "grid_margin": 3.0, "grid_limit": 100000})
    spec = addon._engine_json(addon._engine_path(scene.gpu_crowd), terrain_case, "--grid-spec")
    def terrain_values(predicate):
        return [predicate(spec["origin"][0] + (x + 0.5) * spec["cell"],
                          spec["origin"][1] + (y + 0.5) * spec["cell"])
                for y in range(spec["height"]) for x in range(spec["width"])]
    terrain_case["terrain"] = dict(spec, weights=terrain_values(
        lambda x, y: -1.0 if 2.0 < x < 3.0 and abs(y) < 0.6 else 0.0),
        heights=terrain_values(lambda _x, _y: 0.0), max_gradient=1.0)
    result, terrain_detour = engine_run(terrain_case, folder)
    assert result.returncode == 0, result.stderr
    trajectory = [frame[0] for frame in terrain_detour["frames"]]
    assert trajectory[-1][0] > 5.0, trajectory[-1]
    assert max(abs(p[1]) for p in trajectory) > 0.6
    assert not any(1.86 < p[0] < 3.14 and abs(p[1]) < 0.74 for p in trajectory)
    terrain_case["terrain"]["weights"] = terrain_values(lambda _x, _y: 0.0)
    terrain_case["terrain"]["heights"] = terrain_values(
        lambda x, y: 2.0 if 2.0 < x < 3.0 and abs(y) < 0.6 else 0.0)
    result, cliff_detour = engine_run(terrain_case, folder)
    assert result.returncode == 0, result.stderr
    trajectory = [frame[0] for frame in cliff_detour["frames"]]
    assert trajectory[-1][0] > 5.0, trajectory[-1]
    assert max(abs(p[1]) for p in trajectory) > 0.6
    assert not any(2.0 < p[0] < 3.0 and abs(p[1]) < 0.6 for p in trajectory)
    invalid_terrain = deepcopy(terrain_case)
    invalid_terrain["terrain"]["weights"].pop()
    invalid, _ = engine_run(invalid_terrain, folder)
    assert invalid.returncode != 0 and "terrain" in invalid.stderr.lower()
    invalid_terrain = deepcopy(terrain_case)
    invalid_terrain["terrain"]["heights"].pop()
    invalid, _ = engine_run(invalid_terrain, folder)
    assert invalid.returncode != 0 and "terrain" in invalid.stderr.lower()
    invalid_terrain = deepcopy(terrain_case)
    invalid_terrain["terrain"]["origin"][0] += 1.0
    invalid, _ = engine_run(invalid_terrain, folder)
    assert invalid.returncode != 0 and "match" in invalid.stderr.lower()
    invalid_terrain = deepcopy(terrain_case)
    invalid_terrain["grid_routing"] = False
    invalid, _ = engine_run(invalid_terrain, folder)
    assert invalid.returncode != 0 and "terrain" in invalid.stderr.lower()
    terrain_case["terrain"]["weights"] = terrain_values(
        lambda x, y: 1.0 if 1.5 < x < 4.5 and abs(y) < 1.0 else 0.0)
    terrain_case["terrain"]["heights"] = terrain_values(lambda _x, _y: 0.0)
    terrain_case["slope_cost"] = 0.0
    result, unweighted = engine_run(terrain_case, folder)
    assert result.returncode == 0, result.stderr
    terrain_case["slope_cost"] = 30.0
    result, weighted = engine_run(terrain_case, folder)
    assert result.returncode == 0, result.stderr
    assert max(abs(frame[0][1]) for frame in weighted["frames"]) > 1.0
    assert max(abs(frame[0][1]) for frame in unweighted["frames"]) < 0.5
    assert weighted["frames"][-1][0][0] > 5.0
    slope_speed = deepcopy(terrain_case)
    slope_speed.update({"frames": 60, "slope_cost": 0.0, "slope_slow": 0.0})
    slope_speed["terrain"]["weights"] = terrain_values(lambda _x, _y: 1.0)
    result, fast_slope = engine_run(slope_speed, folder)
    assert result.returncode == 0, result.stderr
    slope_speed["slope_slow"] = 0.75
    result, slow_slope = engine_run(slope_speed, folder)
    assert result.returncode == 0, result.stderr
    assert slow_slope["frames"][-1][0][0] < fast_slope["frames"][-1][0][0] * 0.4
    invalid_terrain = deepcopy(slope_speed)
    invalid_terrain["slope_slow"] = 1.0
    invalid, _ = engine_run(invalid_terrain, folder)
    assert invalid.returncode != 0 and "terrain" in invalid.stderr.lower()
    crossing = deepcopy(terrain_case)
    crossing.update({"frames": 3, "dt": 1.0, "speed": 3.0, "acceleration": 10.0,
                     "radius": 0.05, "scatter_probability": 1.0, "seed": 0,
                     "scatter": [[-5.0, -5.0, 5.0, 5.0]] * 3})
    crossing.pop("terrain")
    spec = addon._engine_json(addon._engine_path(scene.gpu_crowd), crossing, "--grid-spec")
    random_value = (2891336453 * 1) & 0xFFFFFFFF
    random_value = (((random_value >> ((random_value >> 28) + 4)) ^ random_value)
                    * 277803737) & 0xFFFFFFFF
    random_value = (random_value >> 22) ^ random_value
    direction = (math.cos((random_value % 6283) * 0.001), math.sin((random_value % 6283) * 0.001))
    crossing["terrain"] = dict(spec, weights=terrain_values(
        lambda x, y: -1.0 if 0.7 < x * direction[0] + y * direction[1] < 1.1 else 0.0),
        heights=terrain_values(lambda _x, _y: 0.0), max_gradient=1.0)
    result, stopped = engine_run(crossing, folder)
    assert result.returncode == 0, result.stderr
    assert all(p[0] * direction[0] + p[1] * direction[1] < 0.7
               for frame in stopped["frames"] for p in frame)
    crossing["terrain"]["weights"] = terrain_values(lambda _x, _y: 0.0)
    crossing["terrain"]["heights"] = terrain_values(
        lambda x, y: 3.0 if x * direction[0] + y * direction[1] > 0.9 else 0.0)
    result, stopped_by_cliff = engine_run(crossing, folder)
    assert result.returncode == 0, result.stderr
    assert all(p[0] * direction[0] + p[1] * direction[1] < 0.9
               for frame in stopped_by_cliff["frames"] for p in frame)
    crossing.pop("terrain")
    result, crossed = engine_run(crossing, folder)
    assert result.returncode == 0, result.stderr
    assert crossed["frames"][1][0][0] * direction[0] + crossed["frames"][1][0][1] * direction[1] > 1.1

    payload["agents"] = [{"position": [0.0, float(i) * 5.0], "lateral": -float(i) * 5.0}
                         for i in range(130)]
    _, many = engine_run(payload, folder)
    assert many["frames"][-1][0][0] > 1.0 and many["frames"][-1][-1][0] > 1.0
    payload["agents"] = [{"position": [0.0, 0.0], "lateral": 0.0}]
    payload["routes"] = [{"points": [[0.0, 10.0], [0.0, 20.0]], "cyclic": False}]
    payload["agents"].append({"position": [0.0, 10.0], "lateral": 0.0, "route": 1})
    result, grouped = engine_run(payload, folder)
    assert result.returncode == 0, result.stderr
    assert grouped["frames"][-1][0][0] > 1.0 and grouped["frames"][-1][1][1] > 11.0
    payload["routes"] = []
    payload["agents"].pop()
    payload["scatter"] = [[-0.5, -0.5, 0.5, 0.5]] * payload["frames"]
    payload["scatter_probability"] = 1.0
    payload["seed"] = 7
    result, scattered = engine_run(payload, folder)
    assert result.returncode == 0, result.stderr
    assert abs(scattered["frames"][5][0][1]) > 0.01
    payload["scatter_probability"] = 0.0
    _, unscattered = engine_run(payload, folder)
    assert abs(unscattered["frames"][5][0][1]) < 0.00001
    payload["scatter"] = []
    payload["attractor"] = {"position": [0.0, 2.0], "radius": 5.0, "strength": 2.0, "power": 1.0}
    _, attracted = engine_run(payload, folder)
    assert attracted["frames"][-1][0][1] > 0.1
    payload["repeller"] = payload.pop("attractor")
    _, repelled = engine_run(payload, folder)
    assert repelled["frames"][-1][0][1] < -0.1
    payload.pop("repeller")
    payload["agents"].append({"position": [0.0, 0.0], "lateral": 0.0})
    _, separated = engine_run(payload, folder)
    assert separated["frames"][1][0][0] != separated["frames"][1][1][0]
    payload["agents"] = [{"position": [0.0, -0.8], "lateral": -0.8},
                         {"position": [0.0, 0.8], "lateral": 0.8}]
    _, without_flock = engine_run(payload, folder)
    payload["cohesion"] = 1.0
    _, with_flock = engine_run(payload, folder)
    assert abs(with_flock["frames"][-1][0][1]) < abs(without_flock["frames"][-1][0][1])
    payload["cohesion"] = 0.0
    payload["agents"] = [{"position": [0.0, 0.0], "lateral": 0.0}]
    payload["frames"] = 180
    payload["radius"] = 0.2
    payload["obstacles"] = [[[2.0, -0.8, 3.0, 0.8]]] * payload["frames"]
    result, avoided = engine_run(payload, folder)
    assert result.returncode == 0, result.stderr
    positions = [frame[0] for frame in avoided["frames"]]
    assert positions[-1][0] > 4.0, positions[-1]
    assert not any(1.8001 < p[0] < 3.1999 and -0.9999 < p[1] < 0.9999 for p in positions)
    payload["obstacles"] = []
    payload["frames"] = 100
    payload["hits"] = [[[2.0, -0.8, 3.0, 0.8]]] * payload["frames"]
    result, hit = engine_run(payload, folder)
    assert result.returncode == 0, result.stderr
    positions = [frame[0] for frame in hit["frames"]]
    death = next(i for i, p in enumerate(positions) if p[4] == 1)
    assert death > 0 and positions[death][0] > 1.7
    assert all(p[4] == 1 and p[:2] == positions[death][:2] for p in positions[death:])
    payload["hits"] = [[[0.0, -0.1, 0.1, 0.1]]] * payload["frames"]
    _, initial_hit = engine_run(payload, folder)
    assert initial_hit["frames"][0][0][4] == 1
    assert initial_hit["frames"][-1][0][0] == 0
    payload["hits"] = []
    blast = {"frame": 10, "position": [-1.0, 0.0], "radius": 4.0, "strength": 1.0,
             "speed": 3.0, "upward": 4.0, "falloff": 1.0}
    payload["explosions"] = [blast]
    result, exploded = engine_run(payload, folder)
    assert result.returncode == 0, result.stderr
    trajectory = [frame[0] for frame in exploded["frames"]]
    assert trajectory[9][4] == 0 and trajectory[10][4] == 1
    assert max(p[5] for p in trajectory) > 0.2
    assert trajectory[-1][5] == 0 and trajectory[-1][0] > trajectory[10][0]
    blast["frame"] = 0
    _, initial_blast = engine_run(payload, folder)
    assert initial_blast["frames"][0][0][4] == 1
    assert initial_blast["frames"][1][0][5] > 0
    second_blast = dict(blast, frame=30, radius=100.0)
    payload["explosions"].append(second_blast)
    _, rethrown = engine_run(payload, folder)
    assert rethrown["frames"][31][0][5] > initial_blast["frames"][31][0][5]
    payload["explosions"] = []
    payload["radius"] = 0.3
    payload["points"] = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
    payload["cyclic"] = True
    payload["frames"] = 120
    _, looped = engine_run(payload, folder)
    positions = [frame[0] for frame in looped["frames"]]
    assert max(p[0] for p in positions) > 0.7
    assert max(p[1] for p in positions) > 0.7
    assert min(p[1] for p in positions[50:]) < 0.3
    payload["cyclic"] = False
    payload["points"][1] = payload["points"][0]
    invalid, _ = engine_run(payload, folder)
    assert invalid.returncode != 0 and "identical" in invalid.stderr

    source = bpy.data.collections.new("Test Source")
    scene.collection.children.link(source)
    mesh = bpy.data.meshes.new("Test Unit Mesh")
    mesh.from_pydata([(0, 0, 0), (0.1, 0, 0), (0, 0.1, 0)], [], [(0, 1, 2)])
    unit = bpy.data.objects.new("Test Unit", mesh)
    source.objects.link(unit)

    curve = bpy.data.curves.new("Test Path", "CURVE")
    curve.dimensions = "3D"
    spline = curve.splines.new("POLY")
    spline.points.add(1)
    spline.points[0].co = (0, 0, 0, 1)
    spline.points[1].co = (10, 0, 0, 1)
    path = bpy.data.objects.new("Test Path", curve)
    scene.collection.objects.link(path)

    ground_mesh = bpy.data.meshes.new("Test Ground Mesh")
    ground_mesh.from_pydata([(-20, -20, 2), (20, -20, 2), (20, 20, 2), (-20, 20, 2)],
                            [], [(0, 1, 2, 3)])
    ground = bpy.data.objects.new("Test Ground", ground_mesh)
    scene.collection.objects.link(ground)
    bpy.context.view_layer.update()
    scene.gpu_crowd.ground = ground
    brush._points = []
    brush._surface = ground
    with bpy.context.temp_override(area=area, region=region):
        for offset in (-100, 100):
            event = SimpleNamespace(mouse_x=region.x + region.width // 2 + offset,
                                    mouse_y=region.y + region.height // 2)
            addon.GPUCROWD_OT_paint_path._sample(brush, bpy.context, event)
    assert len(brush._points) == 2 and all(abs(point.z - 2) < 1e-5 for point in brush._points)
    try:
        addon._ground_sampler(ground, bpy.context.evaluated_depsgraph_get())(100, 100)
        raise AssertionError("Missing ground was accepted")
    except ValueError as error:
        assert "left the Ground" in str(error)

    settings = scene.gpu_crowd
    settings.source = source
    settings.path = path
    settings.paint_closed = True
    modal_brush = SimpleNamespace(_points=[Vector((0, 0, 0)), Vector((2, 0, 0)), Vector((2, 2, 0))],
                                  _strokes=[], _closed=True, _multiple=False, group_index=-1,
                                  _finish=lambda: None, report=lambda *_args: None)
    result = addon.GPUCROWD_OT_paint_path.modal(
        modal_brush, bpy.context, SimpleNamespace(type="RET", value="PRESS"))
    assert result == {"FINISHED"} and settings.path != path and settings.path.data.splines[0].use_cyclic_u
    bpy.data.objects.remove(settings.path, do_unlink=True)
    settings.path = path
    painted = addon._create_painted_path(scene, [Vector((0, 0, 0)), Vector((2, 0, 0)),
                                                Vector((2, 2, 0))], True)
    points, cyclic = addon._path_points(painted)
    assert cyclic and len(points) == 3 and settings.path == path
    bpy.data.objects.remove(painted, do_unlink=True)
    alternate_ground = bpy.data.objects.new("Alternate Paint Surface", ground_mesh)
    scene.collection.objects.link(alternate_ground)
    alternate_ground.location.z = 2
    bpy.context.view_layer.update()
    brush._surface = alternate_ground
    brush._points = []
    with bpy.context.temp_override(area=area, region=region):
        for offset in (-100, 100):
            event = SimpleNamespace(mouse_x=region.x + region.width // 2 + offset,
                                    mouse_y=region.y + region.height // 2)
            addon.GPUCROWD_OT_paint_path._sample(brush, bpy.context, event)
    assert len(brush._points) == 2 and all(abs(point.z - 4) < 1e-5 for point in brush._points)
    bpy.data.objects.remove(alternate_ground, do_unlink=True)
    strokes = [[Vector((0, 0, 0)), Vector((2, 0, 0))],
               [Vector((0, 1, 0)), Vector((2, 1, 0))]]
    modal_brush = SimpleNamespace(_points=[], _strokes=strokes, _closed=False, _multiple=True,
                                  group_index=-1, _finish=lambda: None, report=lambda *_args: None)
    result = addon.GPUCROWD_OT_paint_path.modal(
        modal_brush, bpy.context, SimpleNamespace(type="RET", value="PRESS"))
    assert result == {"FINISHED"} and settings.path == path and len(settings.extra_paths) == 2
    painted_paths = [entry.object for entry in settings.extra_paths]
    assert bpy.ops.gpu_crowd.use_path(group_index=-1, index=0) == {"FINISHED"}
    assert settings.path == painted_paths[0]
    assert bpy.ops.gpu_crowd.remove_path(group_index=-1, index=0) == {"FINISHED"}
    assert bpy.data.objects.get(painted_paths[0].name) == painted_paths[0]
    assert bpy.ops.gpu_crowd.remove_path(group_index=-1, index=0) == {"FINISHED"}
    settings.path = path
    modal_events = SimpleNamespace(_points=list(strokes[0]), _strokes=[], _closed=False,
                                   _multiple=True, _full=False, _drawing=True, _area=area,
                                   _finish=lambda: None, report=lambda *_args: None)
    assert addon.GPUCROWD_OT_paint_path.modal(
        modal_events, bpy.context, SimpleNamespace(type="LEFTMOUSE", value="RELEASE")) == {"RUNNING_MODAL"}
    assert len(modal_events._strokes) == 1 and not modal_events._points
    assert addon.GPUCROWD_OT_paint_path.modal(
        modal_events, bpy.context, SimpleNamespace(type="BACK_SPACE", value="PRESS")) == {"RUNNING_MODAL"}
    assert not modal_events._strokes
    before_objects = set(bpy.data.objects)
    assert addon.GPUCROWD_OT_paint_path.modal(
        modal_events, bpy.context, SimpleNamespace(type="ESC", value="PRESS")) == {"CANCELLED"}
    assert set(bpy.data.objects) == before_objects
    settings.paint_projection = "SURFACE"
    settings.paint_surface = None
    messages = []
    stub = SimpleNamespace(group_index=-1, report=lambda _level, message: messages.append(message))
    assert addon.GPUCROWD_OT_paint_path.invoke(stub, bpy.context, None) == {"CANCELLED"}
    assert any("Projection Surface" in message for message in messages)
    settings.paint_projection = "AUTO"
    for painted_path in painted_paths:
        curve_data = painted_path.data
        bpy.data.objects.remove(painted_path, do_unlink=True)
        bpy.data.curves.remove(curve_data)
    assert bpy.ops.gpu_crowd.add_group() == {"FINISHED"}
    group = settings.groups[0]
    created = addon._commit_painted_paths(scene, group, strokes, False, True)
    assert group.path == created[0] and group.extra_paths[0].object == created[1]
    assert bpy.ops.gpu_crowd.remove_group(index=0) == {"FINISHED"}
    for painted_path in created:
        curve_data = painted_path.data
        bpy.data.objects.remove(painted_path, do_unlink=True)
        bpy.data.curves.remove(curve_data)
    before_objects = set(bpy.data.objects)
    before_curves = set(bpy.data.curves)
    try:
        addon._commit_painted_paths(scene, settings, [strokes[0], [Vector((0, 0, 0))]], False, True)
        raise AssertionError("Invalid multi-stroke path was accepted")
    except ValueError:
        assert set(bpy.data.objects) == before_objects and settings.path == path and not settings.extra_paths
    original_create = addon._create_painted_path
    calls = []
    def failing_create(*args):
        if calls:
            raise RuntimeError("Simulated path creation failure")
        calls.append(True)
        return original_create(*args)
    addon._create_painted_path = failing_create
    try:
        try:
            addon._commit_painted_paths(scene, settings, strokes, False, True)
            raise AssertionError("Path creation failure was ignored")
        except RuntimeError:
            assert (set(bpy.data.objects) == before_objects and set(bpy.data.curves) == before_curves
                    and settings.path == path and not settings.extra_paths)
    finally:
        addon._create_painted_path = original_create
    settings.ground = ground
    settings.count = 2
    settings.columns = 2
    settings.end_frame = 30
    settings.grid_routing = True
    settings.grid_terrain = True
    terrain_payload, _, terrain_output, terrain_heights, _, _, _ = addon._prepare_simulation(bpy.context, settings)
    assert all(value == 0.0 for value in terrain_payload["terrain"]["weights"])
    assert abs(terrain_heights[-1][0] - 2.0) < 1e-5 and terrain_output["frames"][-1][0][0] > 0.5
    settings.ground = None
    try:
        addon._prepare_simulation(bpy.context, settings)
        raise AssertionError("Terrain routing without ground was accepted")
    except ValueError as error:
        assert "requires" in str(error)
    settings.ground = ground
    ground.scale = (0.1, 0.1, 1)
    bpy.context.view_layer.update()
    sample_payload, _ = addon._input(settings, scene, bpy.context.evaluated_depsgraph_get())
    limited = addon._terrain_grid(addon._engine_path(settings), sample_payload, settings,
                                  bpy.context.evaluated_depsgraph_get())
    assert -1.0 in limited["weights"] and 0.0 in limited["weights"]
    ground.scale = (2, 2, 1)
    ground.rotation_euler.y = math.radians(50)
    bpy.context.view_layer.update()
    steep = addon._terrain_grid(addon._engine_path(settings), sample_payload, settings,
                                bpy.context.evaluated_depsgraph_get())
    assert all(value == -1.0 for value in steep["weights"])
    settings.max_slope = math.radians(60)
    gentle = addon._terrain_grid(addon._engine_path(settings), sample_payload, settings,
                                 bpy.context.evaluated_depsgraph_get())
    assert all(0.7 < value < 0.8 for value in gentle["weights"])
    ground.rotation_euler.y = math.radians(30)
    settings.max_slope = math.radians(45)
    settings.terrain_align = 1.0
    bpy.context.view_layer.update()
    slope_payload, slope_info, slope_output, slope_heights, slope_normals, slope_targets, slope_states = \
        addon._prepare_simulation(bpy.context, settings)
    assert slope_output["frames"][-1][0][0] > 0.5
    assert slope_heights[-1][0] < slope_heights[0][0] - 0.1
    slope_poses = list(addon._agent_poses(settings, slope_payload, slope_output, slope_heights,
                                          slope_normals, slope_targets, slope_states, 0, slope_info[0]))
    up = slope_poses[-1][1].to_matrix() @ Vector((0, 0, 1))
    assert up.dot(slope_normals[-1][0]) > 0.9999
    before = set(bpy.data.collections)
    addon._bake(bpy.context, settings)
    slope_bake = next(collection for collection in bpy.data.collections if collection not in before)
    slope_baked_obj = slope_bake.objects[0]
    addon._build_preview(bpy.context, settings)
    slope_preview_obj = settings.preview_collection.objects[0]
    for frame_number in (1, 15, 30):
        scene.frame_set(frame_number)
        assert slope_baked_obj.rotation_euler.to_quaternion().rotation_difference(
            slope_preview_obj.rotation_euler.to_quaternion()).angle < 0.0001
    addon._clear_preview(scene)
    for obj in list(slope_bake.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    bpy.data.collections.remove(slope_bake)
    ground.rotation_euler.y = 0
    ground.scale = (1, 1, 1)
    settings.max_slope = math.radians(45)
    settings.terrain_align = 0.0
    bpy.context.view_layer.update()
    settings.formation = "WEDGE"
    assert addon._formation_slots(settings) == [(0, 0), (-settings.spacing, -settings.spacing)]
    settings.formation = "LINE"
    assert addon._formation_slots(settings)[1][1] == -settings.spacing
    settings.formation = "RING"
    assert len(addon._formation_slots(settings)) == 2
    settings.formation = "CUSTOM"
    settings.formation_mesh = unit
    assert len(addon._formation_slots(settings)) == 2
    settings.formation = "GRID"
    obstacle_collection = bpy.data.collections.new("Test Obstacles")
    scene.collection.children.link(obstacle_collection)
    obstacle_mesh = bpy.data.meshes.new("Test Obstacle Mesh")
    obstacle_mesh.from_pydata([(-0.5, -0.5, 0), (0.5, -0.5, 0),
                              (0.5, 0.5, 0), (-0.5, 0.5, 0)],
                             [], [(0, 1, 2, 3)])
    obstacle = bpy.data.objects.new("Test Obstacle", obstacle_mesh)
    obstacle_collection.objects.link(obstacle)
    obstacle.location = (2.5, 3.0, 0)
    obstacle.keyframe_insert(data_path="location", frame=1)
    obstacle.location.y = 0.0
    obstacle.keyframe_insert(data_path="location", frame=30)
    settings.obstacles = obstacle_collection
    settings.scatter = obstacle
    scene.frame_set(12, subframe=0.25)
    snapshots, hits, targets, explosions, scatter, state_frames = addon._volume_frames(bpy.context, settings)
    assert len(snapshots) == 30
    assert hits == [] and targets == [] and explosions == [] and state_frames == []
    assert abs(snapshots[0][0][1] - 2.5) < 0.001
    assert abs(snapshots[-1][0][1] + 0.5) < 0.001
    assert len(scatter) == 30 and abs(scatter[0][1] - 2.5) < 0.001
    assert scene.frame_current == 12 and abs(scene.frame_subframe - 0.25) < 0.001
    settings.obstacles = None
    settings.scatter = None
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    baked = bpy.data.collections["GPU Crowd Bake"]
    assert len(baked.objects) == 2
    obj = baked.objects[0]
    scene.frame_set(1)
    x_start = obj.location.x
    assert abs(obj.location.z - 2.0) < 0.0001
    scene.frame_set(30)
    assert obj.location.x > x_start + 0.5
    assert obj.instance_collection == source
    assert math.isfinite(obj.rotation_euler.z)
    assert bpy.ops.gpu_crowd.preview() == {"FINISHED"}
    preview_collection = settings.preview_collection
    preview_obj = preview_collection.objects[0]
    assert preview_collection.hide_render and preview_obj.animation_data is None
    for frame_number in (1, 15, 30, 1):
        scene.frame_set(frame_number)
        assert (preview_obj.location - obj.location).length < 0.0001
        assert abs(preview_obj.rotation_euler.z - obj.rotation_euler.z) < 0.0001
    settings.grid_terrain = False
    settings.grid_routing = False
    settings.path = None
    try:
        addon._build_preview(bpy.context, settings)
        raise AssertionError("Invalid preview was accepted")
    except ValueError:
        assert settings.preview_collection == preview_collection
    settings.path = path
    assert bpy.ops.gpu_crowd.preview() == {"FINISHED"}
    assert settings.preview_collection != preview_collection
    preview_collection = settings.preview_collection
    foreign = bpy.data.objects.new("Do Not Delete", None)
    preview_collection.objects.link(foreign)
    try:
        addon._clear_preview(scene)
        raise AssertionError("Preview with foreign data was deleted")
    except ValueError:
        assert bpy.data.objects.get("Do Not Delete") == foreign
    preview_collection.objects.unlink(foreign)
    bpy.data.objects.remove(foreign, do_unlink=True)
    assert bpy.ops.gpu_crowd.clear_preview() == {"FINISHED"}
    assert settings.preview_collection is None and bpy.data.collections.get("GPU Crowd Bake") == baked
    settings.count = 1
    settings.columns = 1
    settings.end_frame = 100
    settings.hits = obstacle_collection
    settings.fall_frames = 5
    settings.hop_height = 0.3
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    dead_obj = bpy.data.collections["GPU Crowd Bake.001"].objects[0]
    scene.frame_set(20)
    assert dead_obj.location.z > 2.1
    scene.frame_set(100)
    assert 1.0 < dead_obj.location.x < 3.5
    assert abs(dead_obj.rotation_euler.x - math.pi / 2) < 0.001
    for name in ("Test Idle", "Test Run", "Test Dead"):
        scene.collection.children.link(bpy.data.collections.new(name))
    settings.idle_source = bpy.data.collections["Test Idle"]
    settings.run_source = bpy.data.collections["Test Run"]
    settings.dead_source = bpy.data.collections["Test Dead"]
    settings.run_speed = 0.4
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    switched = bpy.data.collections["GPU Crowd Bake.002"]
    root = next(obj for obj in switched.objects if obj.parent is None)
    visuals = {obj.instance_collection.name: obj for obj in switched.objects if obj.parent == root}
    scene.frame_set(1)
    assert not visuals["Test Idle"].hide_viewport
    assert visuals["Test Run"].hide_viewport and visuals["Test Dead"].hide_viewport
    scene.frame_set(20)
    assert not visuals["Test Run"].hide_viewport
    assert visuals["Test Idle"].hide_viewport and visuals["Test Dead"].hide_viewport
    scene.frame_set(100)
    assert not visuals["Test Dead"].hide_viewport and visuals["Test Run"].hide_viewport
    assert abs(root.rotation_euler.x) < 0.001
    assert bpy.ops.gpu_crowd.preview() == {"FINISHED"}
    preview_collection = settings.preview_collection
    preview_root = next(item for item in preview_collection.objects if item.parent is None)
    preview_visuals = {item.instance_collection.name: item for item in preview_collection.objects
                       if item.parent == preview_root}
    for frame_number in (1, 20, 100, 1):
        scene.frame_set(frame_number)
        assert (preview_root.location - root.location).length < 0.0001
        assert abs(preview_root.rotation_euler.x - root.rotation_euler.x) < 0.0001
        assert all(preview_visuals[name].hide_viewport == visuals[name].hide_viewport
                   for name in ("Test Idle", "Test Run", "Test Dead"))
    assert bpy.ops.gpu_crowd.clear_preview() == {"FINISHED"}
    second_source = bpy.data.collections.new("Test Second Source")
    scene.collection.children.link(second_source)
    second_curve = bpy.data.curves.new("Test Second Path", "CURVE")
    second_curve.dimensions = "3D"
    second_spline = second_curve.splines.new("POLY")
    second_spline.points.add(1)
    second_spline.points[0].co = (0, 10, 3, 1)
    second_spline.points[1].co = (0, 20, 3, 1)
    second_path = bpy.data.objects.new("Test Second Path", second_curve)
    scene.collection.objects.link(second_path)
    settings.idle_source = settings.run_source = settings.dead_source = None
    settings.ground = None
    settings.hits = None
    settings.hop_height = 0
    settings.end_frame = 30
    look_target = bpy.data.objects.new("Test Look Target", None)
    scene.collection.objects.link(look_target)
    look_target.location = (0, 20, 0)
    look_target.keyframe_insert(data_path="location", frame=1)
    look_target.location.y = 15
    look_target.keyframe_insert(data_path="location", frame=30)
    settings.look_target = look_target
    settings.look_distance = 100
    settings.look_turn_speed = 100
    assert bpy.ops.gpu_crowd.add_group() == {"FINISHED"}
    group = settings.groups[0]
    group.source = second_source
    group.path = second_path
    group.count = group.columns = 1
    bpy.context.view_layer.update()
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    grouped = bpy.data.collections["GPU Crowd Bake.003"]
    group_objects = {obj.instance_collection.name: obj for obj in grouped.objects}
    scene.frame_set(30)
    assert group_objects["Test Source"].location.x > 0.5
    assert group_objects["Test Second Source"].location.y > 10.5
    assert abs(group_objects["Test Second Source"].location.z - 3.0) < 0.001
    assert group_objects["Test Source"].rotation_euler.z > -1.0
    assert bpy.ops.gpu_crowd.remove_group(index=0) == {"FINISHED"}
    settings.look_target = None
    settings.end_frame = 100
    settings.blast_object = look_target
    settings.blast_frame = 10
    settings.blast_radius = 30
    settings.blast_falloff = 0
    assert bpy.ops.gpu_crowd.add_blast() == {"FINISHED"}
    extra_blast = settings.blasts[0]
    extra_blast.center = look_target
    extra_blast.frame = 40
    extra_blast.radius = 30
    extra_blast.falloff = 0
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    blasted_obj = bpy.data.collections["GPU Crowd Bake.004"].objects[0]
    scene.frame_set(9)
    assert abs(blasted_obj.location.z) < 0.001
    scene.frame_set(11)
    assert blasted_obj.location.z > 0.05
    scene.frame_set(39)
    assert abs(blasted_obj.location.z) < 0.001
    scene.frame_set(41)
    assert blasted_obj.location.z > 0.05
    scene.frame_set(100)
    assert abs(blasted_obj.location.z) < 0.001
    assert bpy.ops.gpu_crowd.remove_blast(index=0) == {"FINISHED"}
    settings.blast_object = None
    settings.end_frame = 50
    scatter_obj = bpy.data.objects.new("Test Scatter", obstacle_mesh)
    scene.collection.objects.link(scatter_obj)
    settings.scatter = scatter_obj
    settings.scatter_probability = 100
    settings.seed = 7
    bpy.context.view_layer.update()
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    scattered_obj = bpy.data.collections["GPU Crowd Bake.005"].objects[0]
    scene.frame_set(10)
    assert abs(scattered_obj.location.y) > 0.02
    settings.scatter = None
    settings.grid_routing = True
    settings.grid_cell = 0.25
    settings.grid_margin = 4
    settings.radius = 0.15
    settings.speed = 2
    settings.acceleration = 10
    settings.end_frame = 400
    maze_collection = bpy.data.collections.new("Test Maze")
    scene.collection.children.link(maze_collection)
    for index, (x0, y0, x1, y1) in enumerate(walls):
        wall_mesh = bpy.data.meshes.new(f"Test Wall Mesh {index}")
        wall_mesh.from_pydata([(x0, y0, 0), (x1, y0, 0), (x1, y1, 0), (x0, y1, 0)],
                              [], [(0, 1, 2, 3)])
        maze_collection.objects.link(bpy.data.objects.new(f"Test Wall {index}", wall_mesh))
    settings.obstacles = maze_collection
    bpy.context.view_layer.update()
    assert bpy.ops.gpu_crowd.bake() == {"FINISHED"}
    routed_obj = bpy.data.collections["GPU Crowd Bake.006"].objects[0]
    scene.frame_set(400)
    assert routed_obj.location.x > 5.0
    assert bpy.ops.gpu_crowd.preview() == {"FINISHED"}
    routed_preview = settings.preview_collection.objects[0]
    for frame_number in (1, 120, 400, 1):
        scene.frame_set(frame_number)
        assert (routed_preview.location - routed_obj.location).length < 0.0001
    assert bpy.ops.gpu_crowd.clear_preview() == {"FINISHED"}
    settings.obstacles = None
    alternate_curve = bpy.data.curves.new("Switching Alternate", "CURVE")
    alternate_curve.dimensions = "3D"
    alternate_spline = alternate_curve.splines.new("POLY")
    alternate_spline.points.add(1)
    alternate_spline.points[0].co = (0, 2, 0, 1)
    alternate_spline.points[1].co = (10, 2, 0, 1)
    alternate_path = bpy.data.objects.new("Switching Alternate", alternate_curve)
    scene.collection.objects.link(alternate_path)
    settings.extra_paths.add().object = alternate_path
    settings.switch_paths = True
    settings.nearest_paths = 2
    settings.path_radius = 5
    settings.switch_interval = 100
    settings.seed = 2
    settings.end_frame = 100
    switch_payload, _ = addon._input(settings, scene, bpy.context.evaluated_depsgraph_get())
    assert switch_payload["switch_groups"][0]["routes"] == [0, 1]
    before = set(bpy.data.collections)
    addon._bake(bpy.context, settings)
    switched_bake = next(collection for collection in bpy.data.collections if collection not in before)
    switched_bake_name = switched_bake.name
    switched_baked_obj = switched_bake.objects[0]
    addon._build_preview(bpy.context, settings)
    switched_preview_obj = settings.preview_collection.objects[0]
    for frame_number in (1, 25, 100, 1):
        scene.frame_set(frame_number)
        assert (switched_preview_obj.location - switched_baked_obj.location).length < 0.0001
    scene.frame_set(100)
    assert switched_baked_obj.location.y > 1.8 and switched_baked_obj.location.x > 3.0
    addon._clear_preview(scene)
    settings.grid_routing = False
    try:
        addon._input(settings, scene, bpy.context.evaluated_depsgraph_get())
        raise AssertionError("Switching without grid routing was accepted")
    except ValueError as error:
        assert "requires Grid Routing" in str(error)
    settings.switch_paths = False
    settings.seed = 7
    settings.end_frame = 50

    animated_source = bpy.data.collections.new("Independent Action Source")
    scene.collection.children.link(animated_source)
    animated_parent = bpy.data.objects.new("Action Parent", None)
    animated_source.objects.link(animated_parent)
    animated_mesh = mesh.copy()
    animated_unit = bpy.data.objects.new("Animated Unit", animated_mesh)
    animated_unit["independent_test"] = True
    animated_source.objects.link(animated_unit)
    animated_unit.parent = animated_parent
    animated_unit.shape_key_add(name="Basis")
    smile = animated_unit.shape_key_add(name="Smile")
    smile.value = 0.0
    smile.keyframe_insert(data_path="value", frame=1)
    smile.value = 1.0
    smile.keyframe_insert(data_path="value", frame=13)
    animated_unit.location.x = 0.0
    animated_unit.keyframe_insert(data_path="location", index=0, frame=1)
    animated_unit.location.x = 2.0
    animated_unit.keyframe_insert(data_path="location", index=0, frame=13)
    walk_action = animated_unit.animation_data.action
    walk_slot = animated_unit.animation_data.action_slot
    animated_unit.animation_data_clear()
    animated_unit.animation_data_create().action = bpy.data.actions.new("Independent Dead Action")
    animated_unit.location.z = 0.0
    animated_unit.keyframe_insert(data_path="location", index=2, frame=1)
    animated_unit.location.z = 3.0
    animated_unit.keyframe_insert(data_path="location", index=2, frame=11)
    dead_action = animated_unit.animation_data.action
    animated_unit.animation_data_clear()
    animated_unit.animation_data_create().action = walk_action
    animated_unit.animation_data.action_slot = walk_slot
    walk_action_name = walk_action.name
    settings.source = animated_source
    settings.count = settings.columns = 2
    settings.independent_animation = True
    settings.animation_phase = 1.0
    settings.walk_action = walk_action
    settings.walk_target = animated_unit
    settings.walk_slot = walk_slot.identifier
    settings.dead_action = dead_action
    settings.dead_target = animated_unit
    settings.idle_speed = 0.0
    settings.run_speed = 10.0
    before = set(bpy.data.collections)
    addon._bake(bpy.context, settings)
    independent_bake = next(collection for collection in bpy.data.collections if collection not in before)
    independent_bake_name = independent_bake.name
    addon._build_preview(bpy.context, settings)

    def active_characters(collection):
        return sorted((item for item in collection.objects
                       if item.get("independent_test") and not item.hide_viewport),
                      key=lambda item: item.parent.parent.name)

    for frame_number in (1, 10, 20, 1):
        scene.frame_set(frame_number)
        bpy.context.view_layer.update()
        baked_chars = active_characters(independent_bake)
        preview_chars = active_characters(settings.preview_collection)
        assert len(baked_chars) == len(preview_chars) == 2
        depsgraph = bpy.context.evaluated_depsgraph_get()
        baked_x = [item.evaluated_get(depsgraph).location.x for item in baked_chars]
        preview_x = [item.evaluated_get(depsgraph).location.x for item in preview_chars]
        assert all(abs(a - b) < 0.001 for a, b in zip(baked_x, preview_x)), (baked_x, preview_x)
        assert abs(baked_x[0] - baked_x[1]) > 0.01, baked_x
        baked_shapes = [item.data.shape_keys.key_blocks["Smile"].value for item in baked_chars]
        preview_shapes = [item.data.shape_keys.key_blocks["Smile"].value for item in preview_chars]
        assert all(abs(a - b) < 0.001 for a, b in zip(baked_shapes, preview_shapes)), (baked_shapes, preview_shapes)
        assert abs(baked_shapes[0] - baked_shapes[1]) > 0.01, baked_shapes
        assert all(item.data != animated_mesh for item in baked_chars + preview_chars)
    phase_frames = addon._animation_phase(settings, 0) * 12.0
    crossing_frame = next(index for index in range(1, 25)
                          if int((index + phase_frames) // 12) != int((index + 1 + phase_frames) // 12))
    scene.frame_set(settings.start_frame + crossing_frame, subframe=0.5)
    bpy.context.view_layer.update()
    baked_char = active_characters(independent_bake)[0]
    curve = addon._validate_action(walk_action, walk_slot, animated_unit)[0]
    expected_time = 1.0 + ((crossing_frame + 0.5 + phase_frames) % 12.0)
    actual_x = baked_char.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.x
    assert abs(actual_x - curve.evaluate(expected_time)) < 0.001, (actual_x, expected_time)
    assert animated_unit.animation_data.action == walk_action
    assert not animated_unit.animation_data.nla_tracks
    kept_preview = settings.preview_collection
    settings.walk_target = unit
    try:
        addon._build_preview(bpy.context, settings)
        raise AssertionError("Action target outside the source collection was accepted")
    except ValueError as error:
        assert "Action Target" in str(error) and settings.preview_collection == kept_preview
    settings.walk_target = animated_unit
    settings.walk_slot = "not-a-slot"
    try:
        addon._build_preview(bpy.context, settings)
        raise AssertionError("Invalid action slot was accepted")
    except ValueError as error:
        assert "OBJECT slot" in str(error) and settings.preview_collection == kept_preview
    settings.walk_slot = walk_slot.identifier
    track = animated_unit.animation_data.nla_tracks.new()
    try:
        addon._build_preview(bpy.context, settings)
        raise AssertionError("Source NLA was accepted")
    except ValueError as error:
        assert "NLA" in str(error) and settings.preview_collection == kept_preview
    animated_unit.animation_data.nla_tracks.remove(track)
    meshes_before = set(bpy.data.meshes)
    settings.dead_target = unit
    try:
        addon._build_preview(bpy.context, settings)
        raise AssertionError("Invalid death action target was accepted")
    except ValueError as error:
        assert "Action Target" in str(error) and settings.preview_collection == kept_preview
        assert set(bpy.data.meshes) == meshes_before
    settings.dead_target = animated_unit
    negative_collection = bpy.data.collections.new("Negative Action Source")
    scene.collection.children.link(negative_collection)
    negative_object = bpy.data.objects.new("Negative Action Object", None)
    negative_collection.objects.link(negative_object)
    negative_object.location.x = 0
    negative_object.keyframe_insert(data_path="location", index=0, frame=-20)
    negative_object.location.x = 1
    negative_object.keyframe_insert(data_path="location", index=0, frame=-10)
    negative_action = negative_object.animation_data.action
    temp_collection = bpy.data.collections.new("Negative Action Test")
    scene.collection.children.link(temp_collection)
    temp_root = bpy.data.objects.new("Negative Action Root", None)
    temp_collection.objects.link(temp_root)
    temp_objects = []
    temp_data = []
    _, temp_clocks, _, _ = addon._private_visual(
        temp_collection, temp_objects, temp_data, temp_root, negative_collection,
        negative_action, negative_object, settings, None)
    assert temp_clocks[0][1].action_frame_start == -20 and temp_clocks[0][1].action_frame_end == -10
    for item in temp_objects:
        bpy.data.objects.remove(item, do_unlink=True)
    bpy.data.objects.remove(temp_root, do_unlink=True)
    bpy.data.objects.remove(negative_object, do_unlink=True)
    bpy.data.collections.remove(temp_collection)
    bpy.data.collections.remove(negative_collection)
    bpy.data.actions.remove(negative_action)
    preview_mesh_names = {item.data.name for item in settings.preview_collection.objects
                          if item.type == "MESH" and item.get("independent_test")}
    shared_mesh = next(item.data for item in settings.preview_collection.objects
                       if item.type == "MESH" and item.get("independent_test"))
    shared_name = shared_mesh.name
    sharing_object = bpy.data.objects.new("Shared Preview Mesh", shared_mesh)
    scene.collection.objects.link(sharing_object)
    addon._clear_preview(scene)
    assert bpy.data.meshes.get(shared_name) == shared_mesh
    assert all(bpy.data.meshes.get(name) is None for name in preview_mesh_names if name != shared_name)
    bpy.data.objects.remove(sharing_object, do_unlink=True)
    bpy.data.meshes.remove(shared_mesh)
    settings.count = settings.columns = 1
    settings.end_frame = 100
    settings.hits = obstacle_collection
    _, _, death_output, _, _, _, _ = addon._prepare_simulation(bpy.context, settings)
    death_index = next(i for i, frame in enumerate(death_output["frames"]) if frame[0][4] == 1)
    assert death_index + 12 < settings.end_frame
    before = set(bpy.data.collections)
    addon._bake(bpy.context, settings)
    action_death_bake = next(collection for collection in bpy.data.collections if collection not in before)
    action_death_bake_name = action_death_bake.name
    addon._build_preview(bpy.context, settings)
    for frame_number in (death_index + 1, death_index + 6, death_index + 16, death_index + 1):
        scene.frame_set(frame_number)
        bpy.context.view_layer.update()
        baked_char = active_characters(action_death_bake)[0]
        preview_char = active_characters(settings.preview_collection)[0]
        depsgraph = bpy.context.evaluated_depsgraph_get()
        baked_z = baked_char.evaluated_get(depsgraph).location.z
        preview_z = preview_char.evaluated_get(depsgraph).location.z
        assert abs(baked_z - preview_z) < 0.001, (frame_number, baked_z, preview_z)
        if frame_number == death_index + 1:
            assert abs(baked_z) < 0.001
        if frame_number == death_index + 16:
            assert abs(baked_z - 3.0) < 0.001
            assert abs(baked_char.parent.parent.rotation_euler.x) < 0.001
    addon._clear_preview(scene)
    rig_source = bpy.data.collections.new("Independent Rig Source")
    scene.collection.children.link(rig_source)
    armature = bpy.data.armatures.new("Independent Rig Data")
    rig = bpy.data.objects.new("Independent Rig", armature)
    rig_source.objects.link(rig)
    bpy.ops.object.select_all(action="DESELECT")
    rig.select_set(True)
    bpy.context.view_layer.objects.active = rig
    bpy.ops.object.mode_set(mode="EDIT")
    bone = armature.edit_bones.new("Test Bone")
    bone.head = (0, 0, 0)
    bone.tail = (0, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
    rig.pose.bones["Test Bone"].location.x = 0.0
    rig.pose.bones["Test Bone"].keyframe_insert(data_path="location", index=0, frame=1)
    rig.pose.bones["Test Bone"].location.x = 1.0
    rig.pose.bones["Test Bone"].keyframe_insert(data_path="location", index=0, frame=13)
    rig_action = rig.animation_data.action
    rig_mesh = bpy.data.objects.new("Independent Rig Mesh", mesh)
    rig_source.objects.link(rig_mesh)
    rig_mesh.parent = rig
    modifier = rig_mesh.modifiers.new("Rig", "ARMATURE")
    modifier.object = rig
    settings.source = rig_source
    settings.hits = None
    settings.end_frame = 20
    settings.walk_action = rig_action
    settings.walk_target = rig
    settings.walk_slot = rig.animation_data.action_slot.identifier
    settings.dead_action = None
    settings.dead_target = None
    before = set(bpy.data.collections)
    addon._bake(bpy.context, settings)
    rig_bake = next(collection for collection in bpy.data.collections if collection not in before)
    for copied_mesh in (item for item in rig_bake.objects if item.type == "MESH"):
        assert copied_mesh.parent.type == "ARMATURE"
        assert copied_mesh.modifiers["Rig"].object == copied_mesh.parent
        assert copied_mesh.parent != rig
    scene.frame_set(10)
    bpy.context.view_layer.update()
    active_rig = next(item for item in rig_bake.objects
                      if item.type == "ARMATURE" and not item.hide_viewport)
    assert abs(active_rig.evaluated_get(bpy.context.evaluated_depsgraph_get())
               .pose.bones["Test Bone"].location.x) > 0.01
    settings.source = animated_source
    settings.walk_action = walk_action
    settings.walk_target = animated_unit
    settings.walk_slot = walk_slot.identifier
    settings.animation_phase = 0.0
    settings.end_frame = 40
    trigger_a = bpy.data.objects.new("Custom Trigger A", None)
    trigger_b = bpy.data.objects.new("Custom Trigger B", None)
    scene.collection.objects.link(trigger_a)
    trigger_collection = bpy.data.collections.new("Custom Triggers")
    scene.collection.children.link(trigger_collection)
    trigger_collection.objects.link(trigger_b)
    trigger_b.location.x = 0
    trigger_b.keyframe_insert(data_path="location", frame=1)
    trigger_b.location.x = 1000
    trigger_b.keyframe_insert(data_path="location", frame=16)
    addon._set_interpolation(trigger_b, "CONSTANT")
    assert bpy.ops.gpu_crowd.add_state() == {"FINISHED"}
    assert bpy.ops.gpu_crowd.add_state() == {"FINISHED"}
    first, second = settings.custom_states
    first.label = "Alert"
    first.action = dead_action
    first.action_target = animated_unit
    first.loop = False
    first.rate = 2.0
    first.trigger_object = trigger_a
    first.trigger_distance = 100
    first.priority = 1
    second.label = "Other"
    second.action = walk_action
    second.action_target = animated_unit
    second.trigger_collection = trigger_collection
    second.trigger_distance = 10
    second.priority = 2
    for frame_number, value in ((1, 1), (6, 0), (20, 2), (25, 0)):
        settings.state_override = value
        settings.keyframe_insert(data_path="state_override", frame=frame_number)
    addon._set_interpolation(scene, "CONSTANT")
    before = set(bpy.data.collections)
    addon._bake(bpy.context, settings)
    custom_bake = next(collection for collection in bpy.data.collections if collection not in before)
    custom_bake_name = custom_bake.name
    addon._build_preview(bpy.context, settings)
    for frame_number, expected in ((1, dead_action), (5, dead_action), (6, walk_action),
                                   (16, dead_action), (20, walk_action), (25, dead_action),
                                   (40, dead_action), (1, dead_action)):
        scene.frame_set(frame_number)
        bpy.context.view_layer.update()
        baked_char = active_characters(custom_bake)[0]
        preview_char = active_characters(settings.preview_collection)[0]
        baked_strip = baked_char.animation_data.nla_tracks[0].strips[0]
        preview_strip = preview_char.animation_data.nla_tracks[0].strips[0]
        assert baked_strip.action == preview_strip.action == expected, frame_number
        depsgraph = bpy.context.evaluated_depsgraph_get()
        assert (baked_char.evaluated_get(depsgraph).location
                - preview_char.evaluated_get(depsgraph).location).length < 0.001
        if frame_number in (1, 16, 25):
            assert abs(baked_char.evaluated_get(depsgraph).location.z) < 0.001
        if frame_number == 5:
            assert baked_char.evaluated_get(depsgraph).location.z > 2.0
        if frame_number == 40:
            assert abs(baked_char.evaluated_get(depsgraph).location.z - 3.0) < 0.001
    synthetic = {"frames": [[[0.0, 0.0, 0.0, 0.0, 0, 0.0]]]}
    triggers = [(0, 1.0, 0.0, 0.0, 2.0, 1), (1, 0.5, 0.0, 0.0, 2.0, 1)]
    args = (settings, {"dt": 1 / 24}, synthetic, None, None, [])
    assert next(addon._agent_poses(*args, [(0, triggers)], 0, (animated_source, 0.0, 0.0)))[3] == "CUSTOM:1"
    triggers[1] = (1, 1.0, 0.0, 0.0, 2.0, 1)
    assert next(addon._agent_poses(*args, [(0, triggers)], 0, (animated_source, 0.0, 0.0)))[3] == "CUSTOM:0"
    synthetic["frames"][0][0][4] = 1
    assert next(addon._agent_poses(*args, [(2, triggers)], 0, (animated_source, 0.0, 0.0)))[3] == "DEAD"
    kept_preview = settings.preview_collection
    settings.state_override = 3
    settings.keyframe_insert(data_path="state_override", frame=35)
    try:
        addon._build_preview(bpy.context, settings)
        raise AssertionError("Invalid animation override was accepted")
    except ValueError as error:
        assert "Override Slot" in str(error) and settings.preview_collection == kept_preview
    settings.keyframe_delete(data_path="state_override", frame=35)
    addon._clear_preview(scene)
    settings.independent_animation = False
    settings.source = source
    settings.count = settings.columns = 1
    settings.hits = None
    settings.end_frame = 50
    settings.walk_action = settings.dead_action = None
    settings.walk_target = settings.dead_target = None
    settings.walk_slot = ""
    assert bpy.ops.gpu_crowd.preview() == {"FINISHED"}
    blend = os.path.join(folder, "baked.blend")
    bpy.ops.wm.save_as_mainfile(filepath=blend)
    bpy.ops.wm.open_mainfile(filepath=blend)
    scene = bpy.context.scene
    assert scene.gpu_crowd.extra_paths[0].object.name == "Switching Alternate"
    scene.frame_set(100)
    assert bpy.data.collections[switched_bake_name].objects[0].location.y > 1.8
    assert scene.gpu_crowd.preview_collection is not None
    assert scene.as_pointer() not in addon._PREVIEWS
    assert bpy.ops.gpu_crowd.clear_preview() == {"FINISHED"}
    obj = bpy.data.collections["GPU Crowd Bake"].objects[0]
    scene.frame_set(1)
    x_start = obj.location.x
    scene.frame_set(30)
    assert obj.location.x > x_start + 0.5
    assert abs(obj.location.z - 2.0) < 0.0001
    switched = bpy.data.collections["GPU Crowd Bake.002"]
    dead_visual = next(obj for obj in switched.objects
                       if obj.instance_collection and obj.instance_collection.name == "Test Dead")
    scene.frame_set(100)
    assert not dead_visual.hide_viewport
    scene.frame_set(1)
    assert dead_visual.hide_viewport
    independent_bake = bpy.data.collections[independent_bake_name]
    scene.frame_set(10)
    bpy.context.view_layer.update()
    baked_chars = active_characters(independent_bake)
    assert len(baked_chars) == 2
    depsgraph = bpy.context.evaluated_depsgraph_get()
    reloaded_x = [item.evaluated_get(depsgraph).location.x for item in baked_chars]
    assert abs(reloaded_x[0] - reloaded_x[1]) > 0.01
    scene.frame_set(death_index + 16)
    bpy.context.view_layer.update()
    death_char = active_characters(bpy.data.collections[action_death_bake_name])[0]
    assert abs(death_char.evaluated_get(bpy.context.evaluated_depsgraph_get()).location.z - 3.0) < 0.001
    scene.frame_set(6)
    bpy.context.view_layer.update()
    custom_char = active_characters(bpy.data.collections[custom_bake_name])[0]
    assert custom_char.animation_data.nla_tracks[0].strips[0].action.name == walk_action_name
    print("GPU and Blender integration checks passed")
