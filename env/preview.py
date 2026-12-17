"""Save the two configured scene camera views for inspection."""
from pathlib import Path
import numpy as np
from PIL import Image
from env import TabletopEnv


def main():
    out = Path("runs/course")
    out.mkdir(parents=True, exist_ok=True)
    env = TabletopEnv("configs/scene.json")
    try:
        for name in env.cameras:
            rgb = env.render(name)
            depth = env.render(name, depth=True)
            Image.fromarray(rgb).save(out / f"{name}.png")
            np.save(out / f"{name}.npy", depth)
            print(name, rgb.shape, depth.min(), depth.max())
    finally:
        env.close()


if __name__ == "__main__":
    main()
