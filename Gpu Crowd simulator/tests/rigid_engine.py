import json
import math
import os
import subprocess
import time
import tempfile
from copy import deepcopy

import bpy
from mathutils import Quaternion, Vector


ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PACKAGED = os.path.join(ROOT, "crowd_gpu_addon", "crowd-gpu-engine.exe")
ENGINE = PACKAGED if os.path.isfile(PACKAGED) else os.path.join(ROOT, "target", "release", "crowd-gpu-engine.exe")
TEMPORARY = tempfile.TemporaryDirectory(prefix="rust_rigid_engine_")
WORK = TEMPORARY.name


def run_engine(name, payload):
    source = os.path.join(WORK, name + ".input.json")
    target = os.path.join(WORK, name + ".output.json")
    with open(source, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, allow_nan=False)
    result = subprocess.run(
        [ENGINE, "--rigid", source, target],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if result.returncode:
        os.remove(source)
        raise AssertionError("{} failed: {}".format(name, result.stderr))
    with open(target, encoding="utf-8") as stream:
        output = json.load(stream)
    os.remove(source)
    os.remove(target)
    assert len(output["frames"]) == payload["frames"]
    assert all(len(frame) == len(payload["bodies"]) for frame in output["frames"])
    assert all(len(body) == 13 for frame in output["frames"] for body in frame)
    assert "Cpu" not in output["adapter"], output["adapter"]
    return output


def run_expect_error(name, payload, expected):
    source = os.path.join(WORK, name + ".input.json")
    target = os.path.join(WORK, name + ".output.json")
    with open(source, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, allow_nan=False)
    result = subprocess.run(
        [ENGINE, "--rigid", source, target],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if os.path.exists(source):
        os.remove(source)
    if os.path.exists(target):
        os.remove(target)
    assert result.returncode != 0
    assert expected in result.stderr, result.stderr


def body(position, velocity=(0.0, 0.0, 0.0), extents=(0.5, 0.5, 0.5),
         rotation=(0.0, 0.0, 0.0, 1.0), angular=(0.0, 0.0, 0.0), mass=1.0,
         start=0, end=2 ** 32 - 1):
    return {
        "position": list(position),
        "rotation": list(rotation),
        "velocity": list(velocity),
        "angular_velocity": list(angular),
        "half_extents": list(extents),
        "mass": mass,
        "start": start,
        "end": end,
    }


def plane(z, size=10.0):
    return [
        [[-size, -size, z], [size, -size, z], [size, size, z]],
        [[-size, -size, z], [size, size, z], [-size, size, z]],
    ]


def mesh_snapshot(z, previous=None):
    value = {"triangles": plane(z)}
    if previous is not None:
        value["previous"] = plane(previous)
    return [value]


def vertical_support(frame, extents):
    quaternion = frame[3:7]
    rotation = Quaternion((quaternion[3], quaternion[0], quaternion[1], quaternion[2]))
    axes = (Vector((1.0, 0.0, 0.0)), Vector((0.0, 1.0, 0.0)), Vector((0.0, 0.0, 1.0)))
    return sum(abs((rotation @ axis).z) * extent for axis, extent in zip(axes, extents))


def kinetic_energy(state, initial):
    mass = initial["mass"]
    x, y, z = initial["half_extents"]
    inertia = Vector((mass * (y * y + z * z) / 3.0,
                      mass * (x * x + z * z) / 3.0,
                      mass * (x * x + y * y) / 3.0))
    q = state[3:7]
    rotation = Quaternion((q[3], q[0], q[1], q[2]))
    local_angular = rotation.conjugated() @ Vector(state[10:13])
    return 0.5 * mass * sum(v * v for v in state[7:10]) + 0.5 * sum(
        inertia[i] * local_angular[i] ** 2 for i in range(3))


def main():
    assert os.path.isfile(ENGINE), "Build target\\release\\crowd-gpu-engine.exe first"

    dropped = {
        "frames": 96,
        "dt": 1.0 / 60.0,
        "gravity": 9.81,
        "substeps": 4,
        "iterations": 5,
        "restitution": 0.45,
        "friction": 0.6,
        "floor": 0.0,
        "bodies": [body((0.0, 0.0, 2.0), extents=(0.5, 0.3, 0.4),
                        rotation=(0.0, 0.0, 0.38268343, 0.9238795))],
    }
    dropped_output = run_engine("drop", dropped)
    assert min(frame[0][2] - vertical_support(frame[0], (0.5, 0.3, 0.4))
               for frame in dropped_output["frames"]) >= -0.02
    assert max(frame[0][2] for frame in dropped_output["frames"]) > 0.7
    assert max(abs(frame[0][9]) for frame in dropped_output["frames"]) > 0.01

    tilted = deepcopy(dropped)
    tilted.pop("floor")
    tilted["bodies"][0]["position"] = [1.0, -1.0, 2.0]
    tilt = Quaternion(Vector((1.0, 1.0, 0.0)).normalized(), 0.45)
    tilted["bodies"][0]["rotation"] = [tilt.x, tilt.y, tilt.z, tilt.w]
    tilted["colliders"] = [mesh_snapshot(0.0) for _ in range(tilted["frames"])]
    tilted_output = run_engine("tilted-mesh-ground-drop", tilted)
    assert max(math.sqrt(sum(v * v for v in frame[0][10:13]))
               for frame in tilted_output["frames"]) > 0.1
    assert min(frame[0][2] - vertical_support(frame[0], (0.5, 0.3, 0.4))
               for frame in tilted_output["frames"]) >= -0.02

    pair = {
        "frames": 60,
        "dt": 1.0 / 60.0,
        "gravity": 0.0,
        "substeps": 4,
        "iterations": 5,
        "restitution": 0.2,
        "friction": 0.7,
        "bodies": [
            body((-1.0, 0.0, 0.0), velocity=(2.2, 0.0, 0.0),
                 extents=(0.5, 0.35, 0.3), rotation=(0.0, 0.0, 0.08, 0.9968)),
            body((1.0, 0.3, 0.0), velocity=(-1.2, 0.0, 0.0),
                 extents=(0.5, 0.35, 0.3), rotation=(0.0, 0.0, -0.12, 0.9928), mass=1.5),
        ],
    }
    pair_output = run_engine("pair", pair)
    assert max(math.sqrt(sum(v * v for v in frame[0][10:13]))
               + math.sqrt(sum(v * v for v in frame[1][10:13]))
               for frame in pair_output["frames"]) > 0.02
    assert pair_output["frames"][-1][0][7] < 2.2
    assert pair_output["frames"][-1][1][7] > -1.2

    momentum_pair = {
        "frames": 60, "dt": 1.0 / 60.0, "gravity": 0.0,
        "restitution": 0.4, "friction": 0.0,
        "bodies": [
            body((-1.0, 0.0, 0.0), velocity=(2.0, 0.0, 0.0)),
            body((1.0, 0.0, 0.0), velocity=(-1.0, 0.0, 0.0), mass=2.0),
        ],
    }
    momentum_output = run_engine("pair-momentum-energy", momentum_pair)
    initial_energy = sum(kinetic_energy(state, initial)
                         for state, initial in zip(momentum_output["frames"][0], momentum_pair["bodies"]))
    for frame in momentum_output["frames"]:
        momentum = [sum(state[7 + axis] * initial["mass"]
                        for state, initial in zip(frame, momentum_pair["bodies"]))
                    for axis in range(3)]
        assert max(abs(value) for value in momentum) < 2.0e-4, momentum
        energy = sum(kinetic_energy(state, initial)
                     for state, initial in zip(frame, momentum_pair["bodies"]))
        assert energy <= initial_energy * 1.001, (energy, initial_energy)
    assert momentum_output["frames"][-1][0][7] < 2.0

    shock = {
        "frames": 50,
        "dt": 1.0 / 60.0,
        "gravity": 9.81,
        "substeps": 4,
        "iterations": 4,
        "floor": 0.0,
        "bodies": [body((0.0, 0.0, 0.5), extents=(0.5, 0.5, 0.5))],
        "explosions": [{
            "frame": 35, "position": [0.0, 0.0], "radius": 4.0,
            "strength": 1.0, "speed": 2.0, "upward": 3.0, "falloff": 1.0,
        }],
    }
    shock_output = run_engine("shock", shock)
    assert abs(shock_output["frames"][34][0][2] - 0.5) < 0.04
    assert shock_output["frames"][35][0][9] > 2.0
    assert shock_output["frames"][35][0][9] < 3.5
    assert shock_output["frames"][36][0][2] > shock_output["frames"][35][0][2]

    mesh_shock = deepcopy(shock)
    mesh_shock.pop("floor")
    mesh_shock["bodies"][0]["position"] = [1.0, -1.0, 0.5]
    mesh_shock["explosions"][0]["position"] = [1.0, -1.0]
    mesh_shock["colliders"] = [mesh_snapshot(0.0) for _ in range(mesh_shock["frames"])]
    mesh_shock_output = run_engine("mesh-ground-later-shock", mesh_shock)
    assert abs(mesh_shock_output["frames"][34][0][2] - 0.5) < 0.04
    assert 2.0 < mesh_shock_output["frames"][35][0][9] < 3.5
    assert abs(mesh_shock_output["frames"][35][0][9] - shock_output["frames"][35][0][9]) < 0.25
    assert mesh_shock_output["frames"][36][0][2] > mesh_shock_output["frames"][35][0][2]

    high_drop = {
        "frames": 140, "dt": 1.0 / 24.0, "gravity": 9.81,
        "bodies": [body((0.0, 0.0, 100.0))],
        "floor": 0.0, "restitution": 0.0,
    }
    high_output = run_engine("high-drop-runtime-substeps", high_drop)
    assert min(frame[0][2] - vertical_support(frame[0], (0.5, 0.5, 0.5))
               for frame in high_output["frames"]) >= -0.02
    assert high_output["frames"][-1][0][2] < 2.0
    tiny_drop = deepcopy(high_drop)
    tiny_drop["bodies"][0]["half_extents"] = [0.005, 0.005, 0.005]
    run_expect_error("tiny-high-drop-runtime-bound", tiny_drop, "runtime swept-contact bound")

    spawned = {
        "frames": 6,
        "dt": 1.0 / 60.0,
        "gravity": 0.0,
        "substeps": 4,
        "iterations": 2,
        "bodies": [body((2.0, 0.0, 1.0), extents=(0.2, 0.2, 0.2), start=3, end=5)],
        "explosions": [{
            "frame": 3, "position": [0.0, 0.0], "radius": 4.0,
            "strength": 1.0, "speed": 1.0, "upward": 0.0, "falloff": 1.0,
        }],
    }
    spawned_output = run_engine("spawned-body", spawned)
    assert spawned_output["frames"][0][0][:3] == spawned_output["frames"][2][0][:3]
    assert 0.45 < spawned_output["frames"][3][0][7] < 0.55
    assert abs(spawned_output["frames"][4][0][7] - spawned_output["frames"][3][0][7]) < 1.0e-5
    assert spawned_output["frames"][5][0] == spawned_output["frames"][4][0]

    moving_platform = {
        "frames": 8,
        "dt": 1.0 / 60.0,
        "gravity": 0.0,
        "substeps": 4,
        "iterations": 4,
        "colliders": [mesh_snapshot(0.0)] + [mesh_snapshot(0.4, 0.0) for _ in range(7)],
        "bodies": [body((0.0, 0.0, 0.5), extents=(0.25, 0.25, 0.25))],
    }
    moving_output = run_engine("moving-platform", moving_platform)
    assert moving_output["frames"][0][0][2] <= 0.76
    assert moving_output["frames"][1][0][2] > 0.65
    assert moving_output["frames"][1][0][9] > 0.0

    repeat = run_engine("drop-repeat", dropped)
    maximum_difference = max(
        abs(a - b)
        for frame_a, frame_b in zip(dropped_output["frames"], repeat["frames"])
        for body_a, body_b in zip(frame_a, frame_b)
        for a, b in zip(body_a, body_b)
    )
    assert maximum_difference <= 2.0e-4, maximum_difference

    cut_pieces = {
        "frames": 8,
        "dt": 1.0 / 24.0,
        "gravity": 0.0,
        "substeps": 4,
        "iterations": 4,
        "restitution": 0.25,
        "friction": 0.4,
        "bodies": [
            body((0.12 * math.cos(2.0 * math.pi * index / 14.0),
                  0.12 * math.sin(2.0 * math.pi * index / 14.0), 1.0),
                 extents=(0.03, 0.035, 0.04), mass=0.5 + (index % 4) * 0.25)
            for index in range(14)
        ],
        "explosions": [{
            "frame": 2, "position": [0.0, 0.0], "radius": 1.0,
            "strength": 1.0, "speed": 10.0, "upward": 1.0, "falloff": 1.0,
        }],
    }
    cut_first = run_engine("small-cut-pieces", cut_pieces)
    cut_repeat = run_engine("small-cut-pieces-repeat", cut_pieces)
    cut_difference = max(
        abs(a - b)
        for frame_a, frame_b in zip(cut_first["frames"], cut_repeat["frames"])
        for body_a, body_b in zip(frame_a, frame_b)
        for a, b in zip(body_a, body_b)
    )
    assert cut_difference <= 2.0e-4, cut_difference

    count = 4096
    separated = {
        "frames": 3,
        "dt": 1.0 / 60.0,
        "gravity": 0.0,
        "substeps": 1,
        "iterations": 1,
        "bodies": [
            body((float(index % 64) * 1.5, float(index // 64) * 1.5, 2.0),
                 extents=(0.2, 0.2, 0.2))
            for index in range(count)
        ],
    }
    started = time.perf_counter()
    large_output = run_engine("large-4096", separated)
    elapsed = time.perf_counter() - started
    assert len(large_output["frames"][-1]) == count
    print("4096 separated-body spatial-hash solve: {:.3f}s".format(elapsed))
    assert elapsed < 30.0, "4096-body test exceeded 30 seconds"
    falling = deepcopy(separated)
    falling.update({
        "frames": 60, "gravity": 9.81, "substeps": 4, "iterations": 4,
        "colliders": [[{"triangles": plane(0.0, size=110.0)}] for _ in range(60)],
    })
    started = time.perf_counter()
    fallen_output = run_engine("falling-4096-mesh-ground", falling)
    falling_elapsed = time.perf_counter() - started
    assert min(state[2] - vertical_support(state, (0.2, 0.2, 0.2))
               for state in fallen_output["frames"][-1]) >= -0.01
    assert max(state[2] for state in fallen_output["frames"][-1]) < 1.0
    print("4096 falling bodies, mesh ground, 60 frames, 4 substeps/4 iterations: {:.3f}s".format(
        falling_elapsed))
    assert falling_elapsed < 30.0, "4096 falling-body mesh-ground test exceeded 30 seconds"
    dense = {
        "frames": 1,
        "dt": 1.0 / 60.0,
        "gravity": 0.0,
        "substeps": 1,
        "iterations": 1,
        "bodies": [body((0.0, 0.0, 1.0), extents=(0.1, 0.1, 0.1)) for _ in range(130)],
    }
    run_expect_error("dense-overflow", dense, "capacity exceeded")
    thin = {
        "frames": 3, "dt": 1.0 / 60.0, "gravity": 0.0,
        "bodies": [
            body((float(index % 12) * 0.12, float(index // 12) * 0.12, 2.0),
                 extents=(0.02, 0.02, 1.0))
            for index in range(144)
        ],
    }
    thin_output = run_engine("thin-separated-aabb-filter", thin)
    assert thin_output["frames"][0] == thin_output["frames"][-1]
    inactive = {
        "frames": 3, "dt": 1.0 / 60.0, "gravity": 0.0,
        "bodies": [body((0.0, 0.0, 1.0), start=1, end=2)]
        + [body((0.0, 0.0, 1.0), start=0, end=1) for _ in range(65)]
        + [body((0.0, 0.0, 1.0), start=2, end=3) for _ in range(65)],
    }
    inactive_output = run_engine("inactive-hash-bodies", inactive)
    assert inactive_output["frames"][1][0][:3] == [0.0, 0.0, 1.0]
    TEMPORARY.cleanup()
    print("Rigid GPU engine tests passed on {}".format(large_output["adapter"]))


if __name__ == "__main__":
    main()
