"""Live fixed-layout physics demo. macOS: .venv/bin/python -m env.demo"""
import time
from threading import Event

import mujoco
import glfw
from contextlib import contextmanager
import numpy as np

from env import TabletopEnv


@contextmanager
def live_view(env, key):
    if not glfw.init():
        raise RuntimeError("Cannot initialize GLFW")
    try:
        window = glfw.create_window(1100, 760, "LIBERO Panda | P: Pause | R: Reset camera | Esc: Exit", None, None)
        if not window:
            raise RuntimeError("Cannot create window")
        glfw.make_context_current(window)
        glfw.swap_interval(1)
        cam = mujoco.MjvCamera()
        opt = mujoco.MjvOption()
        opt.geomgroup[0] = 0
        scene = mujoco.MjvScene(env.model, maxgeom=3000)
        ctx = mujoco.MjrContext(env.model, mujoco.mjtFontScale.mjFONTSCALE_150)

        def reset_cam():
            cam.lookat[:] = [-.22, .05, 1.12]
            cam.distance, cam.azimuth, cam.elevation = 1.38, 112, -26

        def keyboard(w, k, scan, action, mods):
            if action == glfw.PRESS:
                if k == glfw.KEY_ESCAPE:
                    glfw.set_window_should_close(w, True)
                elif k == glfw.KEY_R:
                    reset_cam()
                else:
                    key(k)

        last = list(glfw.get_cursor_pos(window))

        def drag(w, x, y):
            dx, dy = x-last[0], y-last[1]
            last[:] = x,y
            if glfw.get_mouse_button(w, glfw.MOUSE_BUTTON_LEFT):
                cam.azimuth -= dx*.35
                cam.elevation = np.clip(cam.elevation-dy*.3, -89, 0)

        def zoom(w, x, y):
            cam.distance = np.clip(cam.distance*np.exp(-.08*y), .25, 4.)

        def draw():
            width, height = glfw.get_framebuffer_size(window)
            mujoco.mjv_updateScene(env.model, env.data, opt, None, cam,
                                   mujoco.mjtCatBit.mjCAT_ALL, scene)
            mujoco.mjr_render(mujoco.MjrRect(0,0,width,height), scene, ctx)
            glfw.swap_buffers(window)
            glfw.poll_events()

        reset_cam()
        glfw.set_key_callback(window, keyboard)
        glfw.set_cursor_pos_callback(window, drag)
        glfw.set_scroll_callback(window, zoom)
        try:
            yield draw, lambda: not glfw.window_should_close(window)
        finally:
            ctx.free()
            glfw.destroy_window(window)
    finally:
        glfw.terminate()


def main():
    env = TabletopEnv("configs/scene.json", controller="OSC_POSE")
    paused = Event()

    def key(code):
        if code == ord("P"):
            paused.clear() if paused.is_set() else paused.set()

    try:
        env.reset(0, layout="fixed")
        with live_view(env, key) as (draw, running):
            tcp = env.data.site("gripper0_grip_site")

            def tick(action=None):
                start = time.monotonic()
                if not running():
                    raise InterruptedError
                if action is not None:
                    env.step(action)
                draw()
                time.sleep(max(0, .05 - (time.monotonic()-start)))
                while paused.is_set() and running():
                    draw()
                    time.sleep(.04)

            print("Fixed layout physics demo | P: pause/resume | close window to exit", flush=True)
            while running():
                env.reset(0, layout="fixed")
                for _ in range(24):
                    tick()
                # Scripted targets for the fixed test fixture only.
                for target, grip, steps in [
                    ((-.11,-.075,1.02), -1, 150),
                    ((-.11,-.075,.925), -1, 150),
                    (None, 1, 24),
                    ((-.11,-.075,1.045), 1, 150),
                    ((-.085,.205,1.035), 1, 150),
                    (None, -1, 24),
                    ((-.085,.205,1.15), -1, 150),
                ]:
                    for _ in range(steps):
                        error = target - tcp.xpos if target else np.zeros(3)
                        if target and np.linalg.norm(error) < .005:
                            break
                        tick([*np.clip(error/.05, -.42, .42), 0, 0, 0, grip])
                print("Cycle complete", flush=True)
                for _ in range(45):
                    tick()
    except InterruptedError:
        pass
    finally:
        env.close()


if __name__ == "__main__":
    main()
