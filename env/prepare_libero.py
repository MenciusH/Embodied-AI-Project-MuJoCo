"""Run once using the active venv: python env/prepare_libero.py <LIBERO repo>."""
import json
from pathlib import Path
import sys
import sysconfig

if __name__ == "__main__":
    root = Path(sys.argv[1]).resolve()
    package = root / "libero/libero"
    if not (package / "envs/env_wrapper.py").is_file() or sys.prefix == sys.base_prefix:
        raise SystemExit("Use a virtual environment and pass a LIBERO checkout")
    cfg = Path(sys.prefix) / "libero_config"
    cfg.mkdir(exist_ok=True)
    locations = {"benchmark_root":package, "bddl_files":package/"bddl_files",
                 "init_states":package/"init_files", "assets":package/"assets",
                 "datasets":cfg}
    (cfg / "config.yaml").write_text(json.dumps({k:str(v) for k,v in locations.items()}))
    (Path(sysconfig.get_path("purelib"))/"libero_checkout.pth").write_text(str(root)+"\n")
