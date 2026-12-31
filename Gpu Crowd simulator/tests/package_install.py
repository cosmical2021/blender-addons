import os

import addon_utils
import bpy


archive = os.environ["CROWD_ADDON_ZIP"]
result = bpy.ops.preferences.addon_install(filepath=archive, overwrite=False)
assert result == {"FINISHED"}, result
module = addon_utils.enable("crowd_gpu_addon", default_set=False, persistent=False)
assert module is not None
engine = module._engine_path(bpy.context.scene.gpu_crowd)
assert os.path.isfile(engine), engine
assert os.path.dirname(engine) == os.path.dirname(module.__file__)
addon_utils.disable("crowd_gpu_addon")
print("Packaged add-on installed and enabled:", engine)
