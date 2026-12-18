"""Save the two configured scene camera views for inspection."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image
from env import TabletopEnv


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", type=Path, default=Path("configs/scene.json"))
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    out = Path("runs/course")
    if args.config != Path("configs/scene.json") or args.seed:
        out = out / f"{args.config.stem}-{args.seed}"
    print(out)
    out.mkdir(parents=True, exist_ok=True)
    env = TabletopEnv(args.config)
    try:
        env.reset(args.seed)
        print(env.physics_params)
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
