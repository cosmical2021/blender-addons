bl_info = {
    "name": "Background Render Tracker",
    "author": "Assistant",
    "version": (1, 0, 0),
    "blender": (3, 0, 0),
    "location": "3D Viewport > Sidebar > Render Tab",
    "description": "Launches a background render in a new terminal window and syncs frame progress to the Blender viewport.",
    "warning": "",
    "doc_url": "",
    "category": "Render",
}

import bpy
import subprocess
import os
import tempfile
from bpy.app.handlers import persistent

STATUS_FILE = os.path.join(tempfile.gettempdir(), "blender_bg_render_status.txt")

class RenderState:
    process = None

def update_timeline_timer():
    """Timer running in main Blender instance to track frame from file."""
    scene = bpy.context.scene

    if os.path.exists(STATUS_FILE):
        try:
            with open(STATUS_FILE, "r") as f:
                content = f.read().strip()
                if content.isdigit():
                    latest_frame = int(content)
                    if scene.bg_render_track_frame and scene.frame_current != latest_frame:
                        scene.frame_set(latest_frame)
                        for window in bpy.context.window_manager.windows:
                            for area in window.screen.areas:
                                if area.type in {'TIME', 'DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'VIEW_3D'}:
                                    area.tag_redraw()
        except Exception:
            pass

    # Check process completion
    if RenderState.process is not None and RenderState.process.poll() is not None:
        print("✅ Background render finished.")
        RenderState.process = None
        scene.bg_render_is_running = False
        cleanup_status_file()
        return None

    if RenderState.process is None:
        scene.bg_render_is_running = False
        cleanup_status_file()
        return None

    return 0.1


def cleanup_status_file():
    if os.path.exists(STATUS_FILE):
        try:
            os.remove(STATUS_FILE)
        except Exception:
            pass


@persistent
def reset_render_state_on_load(dummy):
    """Resets the scene state when opening a blend file."""
    RenderState.process = None
    if bpy.context.scene:
        bpy.context.scene.bg_render_is_running = False


# --- OPERATORS ---

class RENDER_OT_start_background(bpy.types.Operator):
    """Start Background Render"""
    bl_idname = "render.bg_start"
    bl_label = "Start Rendering"

    def execute(self, context):
        if not bpy.data.is_saved:
            self.report({'ERROR'}, "Save your .blend file first!")
            return {'CANCELLED'}

        if RenderState.process is not None:
            self.report({'WARNING'}, "Render is already running!")
            return {'CANCELLED'}

        bpy.ops.wm.save_mainfile()
        cleanup_status_file()

        scene = context.scene
        blend_file = bpy.data.filepath
        blender_bin = bpy.app.binary_path
        abs_output = bpy.path.abspath(scene.render.filepath)

        status_path_escaped = STATUS_FILE.replace('\\', '/')
        bg_python_script = (
            "import bpy\n"
            "def update_status(scene):\n"
            f"    with open('{status_path_escaped}', 'w') as f:\n"
            "        f.write(str(scene.frame_current))\n"
            "bpy.app.handlers.render_pre.append(update_status)\n"
        )

        cmd = [
            blender_bin,
            "-b", blend_file,
            "--python-expr", bg_python_script,
            "-o", abs_output,
            "-s", str(scene.frame_start),
            "-e", str(scene.frame_end),
            "-a"
        ]

        # Launch process in visible terminal window based on OS
        if os.name == 'nt':
            RenderState.process = subprocess.Popen(cmd, creationflags=subprocess.CREATE_NEW_CONSOLE)
        elif os.uname().sysname == 'Darwin':
            cmd_str = " ".join([f'"{c}"' for c in cmd])
            RenderState.process = subprocess.Popen(["osascript", "-e", f'tell application "Terminal" to do script "{cmd_str}"'])
        else:
            RenderState.process = subprocess.Popen(["x-terminal-emulator", "-e"] + cmd)

        scene.bg_render_is_running = True
        if not bpy.app.timers.is_registered(update_timeline_timer):
            bpy.app.timers.register(update_timeline_timer)

        self.report({'INFO'}, "Background render started in separate terminal.")
        return {'FINISHED'}


class RENDER_OT_stop_background(bpy.types.Operator):
    """Stop Background Render"""
    bl_idname = "render.bg_stop"
    bl_label = "Stop Rendering"

    def execute(self, context):
        # Force terminate process if it exists
        if RenderState.process is not None:
            try:
                RenderState.process.terminate()
            except Exception:
                pass
            RenderState.process = None

        # Always reset property and clean status file, even if process was None
        context.scene.bg_render_is_running = False
        cleanup_status_file()

        self.report({'INFO'}, "Background render state reset.")
        return {'FINISHED'}


# --- PANEL UI ---

class RENDER_PT_bg_control_panel(bpy.types.Panel):
    """UI Panel in 3D Viewport Sidebar"""
    bl_label = "Background Render Control"
    bl_idname = "RENDER_PT_bg_control_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Render'

    def draw(self, context):
        layout = self.layout
        scene = context.scene

        col = layout.column(align=True)

        if not scene.bg_render_is_running:
            col.operator("render.bg_start", icon='PLAY', text="Start Rendering")
        else:
            col.operator("render.bg_stop", icon='CANCEL', text="Stop Rendering")

        layout.separator()
        layout.prop(scene, "bg_render_track_frame", text="Track Current Frame", icon='TIME')


# --- REGISTER / UNREGISTER ---

def register():
    bpy.utils.register_class(RENDER_OT_start_background)
    bpy.utils.register_class(RENDER_OT_stop_background)
    bpy.utils.register_class(RENDER_PT_bg_control_panel)

    bpy.types.Scene.bg_render_track_frame = bpy.props.BoolProperty(
        name="Track Current Frame",
        description="Update timeline current frame to match background render frame",
        default=True
    )
    bpy.types.Scene.bg_render_is_running = bpy.props.BoolProperty(
        name="Is Rendering",
        default=False
    )
    
    if reset_render_state_on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(reset_render_state_on_load)

def unregister():
    bpy.utils.unregister_class(RENDER_OT_start_background)
    bpy.utils.unregister_class(RENDER_OT_stop_background)
    bpy.utils.unregister_class(RENDER_PT_bg_control_panel)

    del bpy.types.Scene.bg_render_track_frame
    del bpy.types.Scene.bg_render_is_running

    if reset_render_state_on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(reset_render_state_on_load)

if __name__ == "__main__":
    register()