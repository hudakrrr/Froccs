"""
Portable Windows programs: no installer, just a folder with the program and its
files, or a single .exe.

The program is copied to C:\\Portable\\<name> of its environment. So removing,
restore points and exporting work like for installed programs, settings the
program keeps next to itself are kept, and the user's original isn't touched.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from . import core
from .i18n import _
from .paths import DATA_DIR, HOME

FOLDER = "Portable"
MOST = 30                       # programs offered from one folder


@dataclass
class Contents:
    size: int = 0
    files: int = 0
    programs: list = field(default_factory=list)      # .exe files, the likely main one first


def _plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def _rank(source: Path, exe: Path, size: int) -> tuple:
    """Likely main program first: not a helper, near the top, named like the folder."""
    name, folder = _plain(exe.stem), _plain(source.name)
    alike = bool(name) and (name in folder or folder in name)
    return (bool(core._SKIP.search(exe.name)), len(exe.relative_to(source).parts),
            not alike, -size, str(exe))


def look(source: Path) -> Contents:
    """What would be copied. Raises InstallError if this can't be a program."""
    if source.is_file():
        if source.suffix.lower() != ".exe":
            raise core.InstallError(_("That's not a Windows program (.exe)."))
        return Contents(source.stat().st_size, 1, [source])
    real = source.resolve()
    if HOME.resolve().is_relative_to(real) or DATA_DIR.resolve().is_relative_to(real):
        raise core.InstallError(_("Choose the program's own folder, not one with everything in it."))
    out, exes = Contents(), {}
    for folder, _dirs, files in os.walk(source):
        for f in files:
            p = Path(folder, f)
            try:
                size = p.lstat().st_size
            except OSError:
                continue
            out.size += size
            out.files += 1
            if p.suffix.lower() == ".exe" and p.is_file():
                exes[p] = size
    if not exes:
        raise core.InstallError(_("There's no Windows program (.exe) in this folder."))
    out.programs = sorted(exes, key=lambda p: _rank(source, p, exes[p]))[:MOST]
    return out


def _target(app: core.App, source: Path) -> Path:
    """A free folder name Windows accepts too."""
    name = source.stem if source.is_file() else source.name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f\s]+', " ", name).strip(" .") or "Program"
    base = core.drive_c(app.prefix) / FOLDER
    out, n = base / name, 2
    while out.exists():
        out, n = base / f"{name} {n}", n + 1
    return out


def add(app: core.App, source: Path, progress: core.Progress) -> list[Path]:
    """Copy the program into the app's environment; returns its programs there."""
    found = look(source)
    if shutil.disk_usage(app.prefix).free < found.size:
        raise core.InstallError(_("Not enough free disk space to copy the program."))
    progress(_("Copying the program ({size} MB)").format(size=max(1, found.size >> 20)), 0.75)
    dest = _target(app, source)
    try:
        if source.is_file():
            dest.mkdir(parents=True)
            core.copy_tree(source, dest / source.name)
            made = [dest / source.name]
        else:
            core.copy_tree(source, dest)
            made = [dest / p.relative_to(source) for p in found.programs]
        # from a CD or a read-only share: the program must be able to save here
        subprocess.run(["chmod", "-R", "u+rwX", str(dest)], check=False)
    except (OSError, subprocess.CalledProcessError) as e:
        shutil.rmtree(dest, ignore_errors=True)
        raise core.InstallError(_("The program couldn't be copied: {error}").format(error=e)) from e
    return made
