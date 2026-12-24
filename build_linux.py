"""
ODF Linux Build Script
Produces a single ODF.AppImage and a tarball for distribution.
No Python installation required on the target machine.

Usage:
    python build_linux.py
    python build_linux.py --deb
"""

import os
import subprocess
import sys
import shutil
import stat
import urllib.request
import tarfile


def build_appimage(installer_only=False):
    print("=" * 60)
    print("  ODF - Linux Build Script")
    print("  Building frozen Linux application")
    print("=" * 60)

    # ── 0. Clean previous builds ─────────────────────────────────
    for path in ([] if installer_only else ["dist", "build", "ODF.spec", "AppDir"]):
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
    for pkg in ["fastembed", "ttkbootstrap", "watchdog", "platformdirs", "faster_whisper"]:
        try:
            __import__(pkg)
            print(f"{pkg} found.")
        except ImportError:
            requirement = "faster-whisper" if pkg == "faster_whisper" else pkg
            print(f"Installing {requirement}...")
            subprocess.check_call([sys.executable, "-m", "pip", "install", requirement])

    # ── 3. PyInstaller command (--onedir for AppImage) ──────────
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

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--add-data", "docs/TERMS.md:docs",
        "--add-data", "docs/PRIVACY.md:docs",
        "--hidden-import", "pystray._xorg",
        "--noconfirm",
        "--onedir",
        "--name", "ODF",
        "--clean",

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

        "--exclude-module", "matplotlib",
        "--exclude-module", "scipy",
        "--exclude-module", "PyQt5",
        "--exclude-module", "PyQt6",
        "--exclude-module", "wx",
        "--exclude-module", "IPython",
        "--exclude-module", "notebook",
        "--exclude-module", "pytest",


        "main.py",
    ] + icon_args

    print("\nRunning PyInstaller...\n")
    print(" ".join(cmd))
    print()
    subprocess.check_call(cmd)

    if installer_only:
        return

    # ── 4. Create AppDir structure ───────────────────────────────
    print("\nCreating AppDir structure...")
    appdir = "AppDir"
    os.makedirs(os.path.join(appdir, "usr", "bin"), exist_ok=True)
    os.makedirs(os.path.join(appdir, "usr", "share", "applications"), exist_ok=True)
    os.makedirs(os.path.join(appdir, "usr", "share", "icons", "hicolor", "256x256", "apps"), exist_ok=True)

    # Copy PyInstaller output to AppDir/usr/bin
    dist_folder = os.path.join("dist", "ODF")
    for item in os.listdir(dist_folder):
        src = os.path.join(dist_folder, item)
        dst = os.path.join(appdir, "usr", "bin", item)
        if os.path.isdir(src):
            shutil.copytree(src, dst)
        else:
            shutil.copy2(src, dst)

    # Create AppRun (entry point)
    apprun_content = """#!/bin/sh
HERE="$(dirname "$(readlink -f "$0")")"
export LD_LIBRARY_PATH="$HERE/usr/bin:$LD_LIBRARY_PATH"
export PATH="$HERE/usr/bin:$PATH"
export PYTHONPATH="$HERE/usr/bin:$PYTHONPATH"

# Handle model cache directory
export ODF_MODELS_DIR="${XDG_CACHE_HOME:-$HOME/.cache}/ODF/models"
mkdir -p "$ODF_MODELS_DIR"

exec "$HERE/usr/bin/ODF" "$@"
"""
    apprun_path = os.path.join(appdir, "AppRun")
    with open(apprun_path, "w") as f:
        f.write(apprun_content)
    os.chmod(apprun_path, 0o755)

    # Create .desktop file
    desktop_content = """[Desktop Entry]
Type=Application
Name=ODF
Comment=Offline Document Finder - AI-powered semantic search for local documents
Exec=ODF
Icon=ODF
Terminal=false
Categories=Utility;Office;
StartupNotify=true
"""
    desktop_path = os.path.join(appdir, "usr", "share", "applications", "ODF.desktop")
    with open(desktop_path, "w") as f:
        f.write(desktop_content)

    shutil.copy2(desktop_path, os.path.join(appdir, "ODF.desktop"))

    # Copy icon if exists
    for ico in icon_candidates:
        if os.path.exists(ico):
            png_candidate = ico.replace(".ico", ".png")
            if os.path.exists(png_candidate):
                shutil.copy2(png_candidate, os.path.join(appdir, "usr", "share", "icons", "hicolor", "256x256", "apps", "ODF.png"))
            break

    # Create a simple PNG icon if none exists
    icon_png = os.path.join(appdir, "usr", "share", "icons", "hicolor", "256x256", "apps", "ODF.png")
    if not os.path.exists(icon_png):
        try:
            from PIL import Image
            if os.path.exists(icon_candidates[0]):
                img = Image.open(icon_candidates[0])
                img.save(icon_png)
            else:
                img = Image.new('RGBA', (256, 256), (66, 133, 244, 255))
                img.save(icon_png)
        except Exception:
            pass

    # Also place icon at AppDir root for appimagetool
    if os.path.exists(icon_png):
        shutil.copy2(icon_png, os.path.join(appdir, "ODF.png"))

    # ── 5. Download appimagetool ────────────────────────────────
    print("Downloading appimagetool...")
    appimagetool_url = "https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage"
    appimagetool_path = os.path.abspath("appimagetool.AppImage")
    urllib.request.urlretrieve(appimagetool_url, appimagetool_path)
    os.chmod(appimagetool_path, 0o755)

    # ── 6. Build AppImage ───────────────────────────────────────
    print("\nBuilding AppImage...")
    env = os.environ.copy()
    env["ARCH"] = "x86_64"
    env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    subprocess.check_call([appimagetool_path, appdir, "dist/ODF.AppImage"], env=env)

    # ── 7. Create tarball distribution ──────────────────────────
    print("\nCreating distribution tarball...")
    tarball_path = "dist/odf-linux.tar.gz"
    with tarfile.open(tarball_path, "w:gz") as tar:
        # AppImage
        tar.add("dist/ODF.AppImage", arcname="ODF.AppImage")
        # Uninstall script
        tar.add("uninstall.sh", arcname="uninstall.sh")
        # License
        if os.path.exists("LICENSE"):
            tar.add("LICENSE", arcname="LICENSE")
        # README
        if os.path.exists("README.md"):
            tar.add("README.md", arcname="README.md")

    # ── 8. Generate SHA256SUMS ──────────────────────────────────
    print("Generating checksums...")
    import hashlib
    sums_path = "dist/SHA256SUMS.txt"
    with open(sums_path, "w") as f:
        for filename in ["ODF.AppImage", "odf-linux.tar.gz"]:
            filepath = os.path.join("dist", filename)
            if os.path.exists(filepath):
                with open(filepath, "rb") as bf:
                    sha256 = hashlib.sha256(bf.read()).hexdigest()
                f.write(f"{sha256}  {filename}\n")

    # ── 9. Cleanup ──────────────────────────────────────────────
    os.remove(appimagetool_path)
    shutil.rmtree(appdir)
    shutil.rmtree("dist/ODF")
    if os.path.exists("ODF.spec"):
        os.remove("ODF.spec")

    # ── 10. Done ────────────────────────────────────────────────
    appimage_path = "dist/ODF.AppImage"
    if os.path.exists(appimage_path):
        size_mb = os.path.getsize(appimage_path) / (1024 * 1024)
        tarball_size = os.path.getsize(tarball_path) / (1024 * 1024)
        print(f"\n{'=' * 60}")
        print(f"  BUILD SUCCESSFUL")
        print(f"  AppImage: dist/ODF.AppImage ({size_mb:.1f} MB)")
        print(f"  Tarball:  dist/odf-linux.tar.gz ({tarball_size:.1f} MB)")
        print(f"  Checksums: dist/SHA256SUMS.txt")
        print(f"{'=' * 60}")
        print("\nDistribution files ready in dist/:")
        print("  1. ODF.AppImage - Single file, run with: chmod +x ODF.AppImage && ./ODF.AppImage")
        print("  2. odf-linux.tar.gz - Contains AppImage + uninstall.sh + LICENSE + README")
        print("  3. SHA256SUMS.txt - Checksums for verification")
        print("\nUpload all three to GitHub Releases.")
    else:
        print("\nBuild may have failed — check output above.")
        sys.exit(1)


if __name__ == "__main__":
    if "--installer" in sys.argv or "--deb" in sys.argv:
        import tempfile
        from pathlib import Path
        project = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            for name in ("main.py", "search_engine", "ui", "utils", "docs", "ODF_Logo.ico"):
                os.symlink(project / name, name)
            build_appimage(installer_only=True)
            if "--deb" in sys.argv:
                from package_deb import build_deb
                build_deb(Path("dist/ODF"))
            if "--installer" in sys.argv:
                subprocess.check_call(["bash", str(project / "package_linux.sh"), "dist/ODF", sys.executable])
        import hashlib
        import platform
        artifacts = [project / "dist" / name for name in
                     (f"ODF-linux-{platform.machine()}.run", "odf-amd64.deb")]
        with (project / "dist" / "SHA256SUMS.txt").open("w") as sums:
            for artifact in artifacts:
                if artifact.exists():
                    with artifact.open("rb") as package:
                        digest = hashlib.file_digest(package, "sha256").hexdigest()
                    sums.write(f"{digest}  {artifact.name}\n")
    else:
        build_appimage()
