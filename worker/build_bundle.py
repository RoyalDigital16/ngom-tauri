"""Freeze the Ngom Python AI worker with PyInstaller (--onedir) into src-tauri/resources/ngom-worker."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
WORKER_DIR = ROOT_DIR / "worker"
RESOURCES_DIR = ROOT_DIR / "src-tauri" / "resources"
DIST_DIR = WORKER_DIR / "dist_bundle"
BUILD_DIR = WORKER_DIR / "build_bundle"

COLLECT_PACKAGES = [
    "app",
    "fastapi",
    "uvicorn",
    "starlette",
    "pydantic",
    "faster_whisper",
    "ctranslate2",
    "demucs",
    "neutts",
    "kokoro_onnx",
    "onnxruntime",
    "pyannote.audio",
    "speechbrain",
    "torchaudio",
    "torch",
    "llama_cpp",
    "yt_dlp",
    "yt_dlp_ejs",
    "num2words",
    "phonemizer",
    "sentry_sdk",
    "pysrt",
    "webvtt",
    "soundfile",
    "pydub",
    "pyrubberband",
]

PRUNE_DIR_NAMES = {"include", "test", "tests", "__pycache__", "caffe2"}
PRUNE_SUFFIXES = {".a", ".lib", ".pdb", ".h", ".hpp", ".cuh"}


def prune_bundle(bundle_dir: Path) -> None:
    removed_bytes = 0
    for root, dirs, files in os.walk(bundle_dir, topdown=True):
        root_path = Path(root)
        keep_dirs = []
        for d in dirs:
            d_path = root_path / d
            if d in PRUNE_DIR_NAMES and "app" not in d_path.parts[-2:]:
                for f in d_path.rglob("*"):
                    if f.is_file():
                        removed_bytes += f.stat().st_size
                shutil.rmtree(d_path, ignore_errors=True)
            else:
                keep_dirs.append(d)
        dirs[:] = keep_dirs

        for f in files:
            f_path = root_path / f
            if f_path.suffix.lower() in PRUNE_SUFFIXES:
                try:
                    removed_bytes += f_path.stat().st_size
                    f_path.unlink()
                except OSError:
                    pass
    print(f"Pruned {removed_bytes / (1024 * 1024):.1f} MB of unused headers/static libs/tests")


def dir_size_mb(path: Path) -> float:
    if not path.exists():
        return 0.0
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file() and not f.is_symlink())
    return total / (1024 * 1024)


def main() -> None:
    RESOURCES_DIR.mkdir(parents=True, exist_ok=True)
    target_worker_dir = RESOURCES_DIR / "ngom-worker"
    if target_worker_dir.exists():
        shutil.rmtree(target_worker_dir)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir",
        "--name",
        "ngom-worker",
        "--distpath",
        str(DIST_DIR),
        "--workpath",
        str(BUILD_DIR),
        "--specpath",
        str(BUILD_DIR),
        "--paths",
        str(WORKER_DIR),
    ]
    for pkg in COLLECT_PACKAGES:
        cmd += ["--collect-all", pkg]
    cmd.append(str(WORKER_DIR / "ngom_worker_entry.py"))

    print("Running PyInstaller:", " ".join(cmd[:10]), "...")
    subprocess.run(cmd, cwd=str(WORKER_DIR), check=True)

    built_dir = DIST_DIR / "ngom-worker"
    if not built_dir.exists():
        raise FileNotFoundError(f"Expected PyInstaller output at {built_dir}")

    prune_bundle(built_dir)
    shutil.copytree(built_dir, target_worker_dir)
    print(f"Bundled ngom-worker: {dir_size_mb(target_worker_dir):.1f} MB")
    print(f"Total resources/models: {dir_size_mb(RESOURCES_DIR / 'models'):.1f} MB")
    print(f"Total resources/bin: {dir_size_mb(RESOURCES_DIR / 'bin'):.1f} MB")
    print(f"Total resources: {dir_size_mb(RESOURCES_DIR):.1f} MB")


if __name__ == "__main__":
    main()
