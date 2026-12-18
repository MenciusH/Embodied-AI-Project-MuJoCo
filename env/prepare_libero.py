"""Configure a local checkout without importing the graphics stack during setup."""
import json
import os
from pathlib import Path
import shutil
import sys
import sysconfig


def prepare_windows(site):
    # robosuite 1.4.1 loads this explicit DLL path before its first environment.
    utils = site / "robosuite" / "utils"
    source = site / "mujoco" / "mujoco.dll"
    if not source.is_file() or not utils.is_dir():
        raise SystemExit("Install requirements.txt in this Python 3.11 venv first.")
    target = utils / source.name
    if not target.exists():
        with source.open("rb") as src, target.open("xb") as dst:
            shutil.copyfileobj(src, dst)
    elif target.read_bytes() != source.read_bytes():
        raise SystemExit("Different mujoco.dll in robosuite/utils. Use a fresh venv.")
    # robosuite's default GPU flag forces EGL, which it rejects on Windows.
    macros = utils.parent / "macros_private.py"
    if not macros.exists():
        with macros.open("x", encoding="utf-8") as f:
            f.write("MUJOCO_GPU_RENDERING = False\n")
    else:
        print("Keeping", macros, "- check MUJOCO_GPU_RENDERING = False on Windows.")


def configure(root, site, prefix):
    package = root / "libero/libero"
    if not (package / "envs/env_wrapper.py").is_file():
        raise SystemExit("Expected a LIBERO checkout with libero/libero/envs/env_wrapper.py")
    cfg = prefix / "libero_config"
    cfg.mkdir(exist_ok=True)
    locations = {"benchmark_root": package, "bddl_files": package / "bddl_files",
                 "init_states": package / "init_files", "assets": package / "assets",
                 "datasets": cfg}
    # ASCII escapes also work when LIBERO reads YAML using the Windows locale.
    payload = {key: value.as_posix() for key, value in locations.items()}
    (cfg / "config.yaml").write_text(json.dumps(payload, ensure_ascii=True), encoding="utf-8")
    # Python 3.11 reads .pth with the system encoding. Keep the normal venv entry
    # relative (ASCII), even when its parent directory contains Chinese characters.
    try:
        entry = os.path.relpath(root, site)
    except ValueError:  # Different drives on Windows, custom checkout only.
        entry = str(root)
    (site / "libero_checkout.pth").write_text(entry + "\n", encoding="locale")


if __name__ == "__main__":
    if sys.prefix == sys.base_prefix or len(sys.argv) != 2:
        raise SystemExit("Use a virtual environment and pass a LIBERO checkout")
    site = Path(sysconfig.get_path("purelib"))
    if sys.platform == "win32":
        prepare_windows(site)
    configure(Path(sys.argv[1]).resolve(), site, Path(sys.prefix))
