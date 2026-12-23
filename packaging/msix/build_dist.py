"""Compile into a fresh workspace with no DLL search paths from other products."""

import argparse
import os
from pathlib import Path
import subprocess
import sys


def build(output: Path, epoch: int) -> None:
    if sys.platform != "win32" or not 0 < epoch < 2**32:
        raise ValueError("Expected Windows and a valid source timestamp")
    root = Path(__file__).resolve().parents[2]
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    system = Path(os.environ["SystemRoot"])
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("PYTHON", "PYINSTALLER"))}
    env.update(
        PATH=os.pathsep.join(map(str, [
            Path(sys.executable).parent, Path(sys.base_prefix), Path(sys.base_prefix) / "DLLs",
            system / "System32", system,
        ])),
        PYTHONPATH=str(root),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="123",
        PYTHONUTF8="1",
        PYINSTALLER_CONFIG_DIR=str(output / "cache"),
        SOURCE_DATE_EPOCH=str(epoch),
    )
    subprocess.run([
        sys.executable, "-B", "-m", "PyInstaller",
        "--workpath", str(output / "work"), "--distpath", str(output / "dist"), "sellbird.spec",
    ], cwd=root, env=env, check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--epoch", required=True, type=int, help="Git commit time in Unix seconds")
    args = parser.parse_args()
    build(args.output, args.epoch)
