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

    shutil.copytree(built_dir, target_worker_dir)
    print(f"Bundled ngom-worker into {target_worker_dir}")


if __name__ == "__main__":
    main()
