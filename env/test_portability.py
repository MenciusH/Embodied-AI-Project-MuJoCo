"""Local regressions for path handling and isolated platform setup."""
import json
from pathlib import Path

import pytest
import yaml

from env import TabletopEnv
from env.prepare_libero import configure, prepare_windows


def test_checkout_in_unicode_directory(tmp_path):
    prefix = tmp_path / "课程 环境"
    packages = prefix / "Lib/site-packages"
    packages.mkdir(parents=True)
    root = prefix / "LIBERO"
    wrapper = root / "libero/libero/envs/env_wrapper.py"
    wrapper.parent.mkdir(parents=True)
    wrapper.touch()
    configure(root, packages, prefix)
    line = (packages / "libero_checkout.pth").read_text(encoding="ascii").strip()
    assert (packages / line).resolve() == root
    cfg = yaml.safe_load((prefix / "libero_config/config.yaml").read_text(encoding="ascii"))
    assert Path(cfg["assets"]) == root / "libero/libero/assets"


def test_windows_files_preserve_user_overrides(tmp_path):
    utils = tmp_path / "robosuite/utils"
    utils.mkdir(parents=True)
    dll = tmp_path / "mujoco/mujoco.dll"
    dll.parent.mkdir()
    dll.write_bytes(b"fixture")
    prepare_windows(tmp_path)
    macros = utils.parent / "macros_private.py"
    assert "MUJOCO_GPU_RENDERING = False" in macros.read_text(encoding="utf-8")
    assert (utils / dll.name).read_bytes() == b"fixture"
    macros.write_text("# custom", encoding="utf-8")
    prepare_windows(tmp_path)
    assert macros.read_text(encoding="utf-8") == "# custom"
    dll.write_bytes(b"different")
    with pytest.raises(SystemExit, match="Different mujoco.dll"):
        prepare_windows(tmp_path)
    assert (utils / dll.name).read_bytes() == b"fixture"


def test_unicode_config_and_texture_paths(tmp_path):
    base = Path(__file__).parents[1] / "configs/scene.json"
    config = tmp_path / "桌面 场景.json"
    text = base.read_text(encoding="utf-8")
    config.write_text(text, encoding="utf-8-sig")
    env = TabletopEnv(config)
    try:
        assert env.config == json.loads(text)
        from env.scene import texture_path
        image = tmp_path / "textures/木纹.png"
        image.parent.mkdir()
        image.touch()
        for name in (image.name, image.as_posix().replace("/", "\\")):
            assert texture_path(name, tmp_path) == image.resolve().as_posix()
    finally:
        env.close()
