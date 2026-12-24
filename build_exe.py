"""
ODF Build Script
Produces a single ODF.exe that anyone can double-click and run.
No Python installation required on the target machine.

Usage:
    python build_exe.py
"""

import os
import subprocess
import sys
import shutil
import hashlib


def build_exe():
    print("=" * 60)
    print("  ODF - Build Script")
    print("  Output: dist/ODF/ODF.exe + dist/ODF-win64.zip")
    print("=" * 60)

    # ── 0. Clean previous builds ─────────────────────────────────
    for path in ["dist", "build", "ODF.spec"]:
        if os.path.exists(path):
            if os.path.isdir(path):
                shutil.rmtree(path)
            else:
                os.remove(path)
            print(f"Cleaned: {path}")

    # ── 1. Ensure PyInstaller is installed ───────────────────────
    try:
        import PyInstaller
        print(f"PyInstaller found: {PyInstaller.__version__}")
    except ImportError:
        print("Installing PyInstaller...")
        subprocess.check_call([sys.executable, "-m", "pip", "install", "pyinstaller"])

    # ── 2. Ensure dependencies are installed ─────────────────────
    for pkg in ["fastembed", "ttkbootstrap", "watchdog", "platformdirs", "faster_whisper", "sounddevice"]:
        try:
            __import__(pkg)
            print(f"{pkg} found.")
        except ImportError:
            requirement = "faster-whisper" if pkg == "faster_whisper" else pkg
            print(f"Installing {requirement}...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", requirement])

    # ── 3. (Model is downloaded on first launch by the end user) ──
    #       The AI model is NOT bundled in the EXE — this keeps the
    #       distribution small (~70 MB vs ~200 MB). On first launch,
    #       FastEmbed downloads the model (~130 MB) once to
    #       %APPDATA%\ODF\models\ and reuses it on every subsequent run.

    # ── 4. Resolve icon path (optional) ──────────────────────────
    icon_args = []
    icon_candidates = [
        os.path.join(os.path.dirname(__file__), "ODF_Logo.ico"),
        os.path.join(os.path.dirname(__file__), "icon.ico"),
    ]
    for ico in icon_candidates:
        if os.path.exists(ico):
            icon_args = ["--icon", ico]
            print(f"Using icon: {ico}")
            break
    if not icon_args:
        print("No icon file found — building without icon. (Add ODF_Logo.ico to project root to include one.)")

    # ── 5. PyInstaller command ────────────────────────────────────
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--add-data", "docs/TERMS.md:docs",
        "--add-data", "docs/PRIVACY.md:docs",
        "--hidden-import", "pystray._win32",
        "--noconfirm",
        "--onedir",            # Folder distribution — no extraction on every launch
        "--windowed",          # No console window
        "--name", "ODF",
        "--clean",

        # Collect all files for packages that use dynamic loading
        "--collect-all", "chromadb",
        "--collect-all", "fastembed",
        "--collect-all", "onnxruntime",
        "--collect-all", "tokenizers",
        "--collect-all", "huggingface_hub",
        "--collect-all", "customtkinter",
        "--collect-all", "pdfminer",
        "--collect-all", "ttkbootstrap",
        "--collect-all", "watchdog",
        "--collect-all", "platformdirs",
        "--collect-all", "faster_whisper",
        "--collect-all", "ctranslate2",
        "--collect-all", "av",
        "--collect-all", "sounddevice",

        # Hidden imports that PyInstaller may miss
        "--hidden-import", "PIL._tkinter_finder",
        "--hidden-import", "fastembed",
        "--hidden-import", "fastembed.common",
        "--hidden-import", "fastembed.text",
        "--hidden-import", "fastembed.text.text_embedding",
        "--hidden-import", "pdfminer.high_level",
        "--hidden-import", "pdfminer.layout",
        "--hidden-import", "docx",
        "--hidden-import", "keyboard",
        "--hidden-import", "chromadb.migrations",
        "--hidden-import", "sqlite3",
        "--hidden-import", "ttkbootstrap",
        "--hidden-import", "watchdog",
        "--hidden-import", "platformdirs",

        # Exclude heavy packages that are not used
        "--exclude-module", "matplotlib",
        "--exclude-module", "scipy",
        "--exclude-module", "PyQt5",
        "--exclude-module", "PyQt6",
        "--exclude-module", "wx",
        "--exclude-module", "IPython",
        "--exclude-module", "notebook",
        "--exclude-module", "pytest",

        # Entry point
        "main.py",
    ] + icon_args

    print("\nRunning PyInstaller...\n")
    print(" ".join(cmd))
    print()
    subprocess.check_call(cmd)

    # ── 6. Create ZIP distribution ───────────────────────────────
    print("\nCreating distribution ZIP...")
    import zipfile
    zip_path = "dist/ODF-win64.zip"
    folder_path = os.path.join("dist", "ODF")
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(folder_path):
            for file in files:
                filepath = os.path.join(root, file)
                arcname = os.path.relpath(filepath, "dist")
                zf.write(filepath, arcname)

        # Add uninstall.bat
        if os.path.exists("uninstall.bat"):
            zf.write("uninstall.bat", "uninstall.bat")

        # Add LICENSE
        if os.path.exists("LICENSE"):
            zf.write("LICENSE", "LICENSE")

        # Add README
        if os.path.exists("README.md"):
            zf.write("README.md", "README.md")

    # ── 7. Generate SHA256SUMS ──────────────────────────────────
    print("Generating checksums...")
    sums_path = "dist/SHA256SUMS.txt"
    with open(sums_path, "w") as f:
        for filename in ["ODF-win64.zip"]:
            filepath = os.path.join("dist", filename)
            if os.path.exists(filepath):
                with open(filepath, "rb") as bf:
                    sha256 = hashlib.sha256(bf.read()).hexdigest()
                f.write(f"{sha256}  {filename}\n")

    # ── 8. Done ───────────────────────────────────────────────────
    exe_path = os.path.join("dist", "ODF", "ODF.exe")
    if os.path.exists(exe_path):
        folder_mb = sum(
            os.path.getsize(os.path.join(dp, f))
            for dp, _, filenames in os.walk(folder_path)
            for f in filenames
        ) / (1024 * 1024)
        zip_mb = os.path.getsize(zip_path) / (1024 * 1024)
        print(f"\n{'=' * 60}")
        print(f"  BUILD SUCCESSFUL")
        print(f"  Folder : dist/ODF/ ({folder_mb:.1f} MB)")
        print(f"  EXE    : dist/ODF/ODF.exe")
        print(f"  ZIP    : dist/ODF-win64.zip ({zip_mb:.1f} MB)")
        print(f"  Checksums: dist/SHA256SUMS.txt")
        print(f"{'=' * 60}")
        print("\nDistribution files ready in dist/:")
        print("  1. ODF-win64.zip - Contains ODF.exe folder + uninstall.bat + LICENSE + README")
        print("  2. SHA256SUMS.txt - Checksums for verification")
        print("\nUpload both to GitHub Releases.")
    else:
        print("\nBuild may have failed — check output above.")


if __name__ == "__main__":
    build_exe()
