"""Install pinned simulator assets into the active virtual environment."""
from pathlib import Path
import subprocess
import sys

REV = "8f1084e3132a39270c3a13ebe37270a43ece2a01"
URL = "https://github.com/Lifelong-Robot-Learning/LIBERO.git"


def main():
    if sys.prefix == sys.base_prefix or sys.version_info[:2] != (3, 11):
        raise SystemExit("Please activate a Python 3.11 virtual environment.")
    root = Path(sys.prefix) / "LIBERO"
    if not root.exists():
        subprocess.run(["git", "init", str(root)], check=True)
        subprocess.run(["git", "-C", str(root), "remote", "add", "origin", URL], check=True)
    cmd = ["git", "-C", str(root)]
    if sys.platform == "win32":
        cmd.extend(["-c", "core.longpaths=true"])
    if not (root / ".git").exists():
        raise SystemExit(f"Expected a Git checkout at {root}")
    head = subprocess.run(cmd + ["rev-parse", "--verify", "--quiet", "HEAD"],
                          capture_output=True, text=True).stdout.strip()
    if not head:
        subprocess.run(cmd + ["fetch", "--depth=1", "origin", REV], check=True)
        subprocess.run(cmd + ["checkout", "--detach", REV], check=True)
    elif head != REV:
        raise SystemExit(f"Different LIBERO checkout at {root}. Use a fresh venv.")
    subprocess.run([sys.executable, str(Path(__file__).with_name("prepare_libero.py")),
                    str(root)], check=True)
    print("LIBERO ready", REV)


if __name__ == "__main__":
    main()
