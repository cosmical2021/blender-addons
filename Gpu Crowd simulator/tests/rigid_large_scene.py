import json
import math
import os
import subprocess
import tempfile
import time

ROOT = os.environ.get("CROWD_ADDON_ROOT", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
packaged = os.path.join(ROOT, "crowd_gpu_addon", "crowd-gpu-engine.exe")
engine = packaged if os.path.isfile(packaged) else os.path.join(ROOT, "target", "release", "crowd-gpu-engine.exe")
count = 16384
ground = [[[-200, -200, 0], [200, -200, 0], [200, 200, 0]],
          [[-200, -200, 0], [200, 200, 0], [-200, 200, 0]]]
payload = {
    "frames": 24, "dt": 1 / 60, "gravity": 9.81, "substeps": 4, "iterations": 4,
    "colliders": [[{"triangles": ground, "previous": ground}]] * 24,
    "bodies": [{"position": [(i % 128) * 0.6, (i // 128) * 0.6, 0.21],
                "rotation": [0, 0, 0, 1], "velocity": [0, 0, 0],
                "angular_velocity": [0, 0, 0], "half_extents": [0.2, 0.2, 0.2], "mass": 1}
               for i in range(count)],
    "explosions": [{"frame": 12, "position": [0, 0], "radius": 500, "strength": 1,
                    "speed": 1, "upward": 1, "falloff": 0}],
}
with tempfile.TemporaryDirectory(prefix="rust_rigid_large_") as folder:
    source = os.path.join(folder, "input.json")
    target = os.path.join(folder, "output.json")
    with open(source, "w", encoding="utf-8") as stream:
        json.dump(payload, stream, allow_nan=False)
    started = time.perf_counter()
    result = subprocess.run([engine, "--rigid", source, target], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=120, check=False)
    assert result.returncode == 0, result.stderr
    with open(target, encoding="utf-8") as stream:
        output = json.load(stream)
    elapsed = time.perf_counter() - started
assert len(output["frames"]) == 24
assert all(len(frame) == count for frame in output["frames"])
assert all(len(body) == 13 and all(math.isfinite(v) for v in body)
           for frame in output["frames"] for body in frame)
assert min(body[2] for frame in output["frames"] for body in frame) >= 0.18
assert all(body[9] > 0.5 for body in output["frames"][12])
assert max(abs(body[0] - original["position"][0])
           for body, original in zip(output["frames"][-1], payload["bodies"])) > 0.05
assert elapsed < 60, f"16,384-body mesh contact scenario took {elapsed:.3f}s"
print(f"16,384 active GPU rigid bodies: mesh-ground contact and later shockwave, "
      f"24 frames in {elapsed:.3f}s on {output['adapter']}")
