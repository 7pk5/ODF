"""Package the frozen Linux application for apt, without the source checkout."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from PIL import Image


PROJECT = Path(__file__).resolve().parent


def build_deb(bundle):
    if subprocess.check_output(["dpkg", "--print-architecture"], text=True).strip() != "amd64":
        raise RuntimeError("The Linux release currently targets amd64")
    version = re.search(r'^APP_VERSION = "([0-9.]+)"', (PROJECT / "main.py").read_text(), re.M)[1]
    output = PROJECT / "dist" / "odf-amd64.deb"
    output.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp) / "package"
        app = root / "opt/odf"
        app.mkdir(parents=True)
        shutil.copy2(bundle / "ODF", app / "ODF")
        # PyInstaller already embeds Python modules. Drop redundant source copies
        # collected alongside third-party assets by --collect-all.
        shutil.copytree(bundle / "_internal", app / "_internal", symlinks=True,
                        ignore=shutil.ignore_patterns("*.py", "*.pyi", "*.pyc", "*.pyx",
                                                      "*.ipynb", "*.cpp", "*.h", "__pycache__"))
        docs = app / "_internal/docs"
        for item in docs.iterdir():
            if item.name not in ("TERMS.md", "PRIVACY.md"):
                item.unlink()
        (root / "usr/bin").mkdir(parents=True)
        (root / "usr/bin/odf").symlink_to("../../opt/odf/ODF")
        share = root / "usr/share"
        for directory in ("applications", "doc/odf", "icons/hicolor/256x256/apps"):
            (share / directory).mkdir(parents=True)
        shutil.copyfile(PROJECT / "LICENSE", share / "doc/odf/copyright")
        with Image.open(PROJECT / "ODF_Logo.ico") as icon:
            icon.resize((256, 256)).save(share / "icons/hicolor/256x256/apps/odf.png")
        (share / "applications/odf.desktop").write_text("""[Desktop Entry]
Type=Application
Name=ODF — Offline Document Finder
Comment=Search local documents
Exec=/usr/bin/odf
Icon=odf
Terminal=false
Categories=Utility;
""")
        for path in root.rglob("*"):
            if not path.is_symlink():
                path.chmod(0o755 if path.is_dir() or os.access(path, os.X_OK) else 0o644)
        size = subprocess.check_output(["du", "-sk", root], text=True).split()[0]
        (root / "DEBIAN").mkdir()
        (root / "DEBIAN/control").write_text(f"""Package: odf
Version: {version}-1
Architecture: amd64
Maintainer: ODF maintainers <7pk5@users.noreply.github.com>
Section: utils
Priority: optional
Installed-Size: {size}
Depends: libc6 (>= 2.39), libstdc++6, libx11-6, libxext6, libxrender1, libxft2, libfontconfig1, xdg-utils
Description: Offline Document Finder
 Search local PDF, DOCX and text files with semantic and keyword retrieval.
""")
        artifact = Path(tmp) / output.name
        subprocess.run(["dpkg-deb", "--root-owner-group", "-Zgzip", "-z3",
                        "--build", root, artifact], check=True)
        artifact.replace(output)
    print(output)
