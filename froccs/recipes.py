"""
Recipes: known-good settings for specific programs (like Lutris install scripts).

Each recipe is a small JSON file in froccs/recipes/. Fröccs matches the
installer's file name against "match" (a regular expression) and copies the
settings into the new app, where they stay editable in Settings. Extensions
bring recipes of their own (see extensions.py).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from . import extensions

RECIPE_DIR = Path(__file__).resolve().parent / "recipes"


@dataclass
class Recipe:
    id: str
    name: str
    match: str
    dotnet: bool = False
    graphics: str = "dxvk"
    verbs: list = field(default_factory=list)
    dll_overrides: dict = field(default_factory=dict)
    registry: list = field(default_factory=list)   # [key, name, type, data]
    env: dict = field(default_factory=dict)
    file_types: list = field(default_factory=list)
    protocols: list = field(default_factory=list)  # login links to catch from the start
    files: dict = field(default_factory=dict)       # settings files, see core.write_program_files
    winver: str = ""                                # Windows version to report: win10 | win11
    main_exe: str = ""                              # the program to start, e.g. "Fusion360.exe"
    settings: dict = field(default_factory=dict)    # other per-app settings (core.App fields)
    # The vendor's full installer, if it works better than the small web one:
    # {"url", "file", "match" (its file name), "args", "name", "size_mb"}
    installer: dict = field(default_factory=dict)
    # A Proton build made for this program, used only for it:
    # {"name", "file", "url", "sha256", "size_mb"}
    proton: dict = field(default_factory=dict)
    notes: str = ""
    warning: str = ""
    source: str = ""
    folder: Path = RECIPE_DIR                       # where the recipe came from

    def payload(self, name: str) -> Optional[Path]:
        """A big file that came inside the extension, if it did."""
        f = self.folder.parent / "payload" / name
        return f if f.is_file() else None

    def prepare(self, app, progress, stop=None, archive: Optional[Path] = None) -> None:
        """Get the recipe's own Proton build and pin the app to it. `archive`
        is a copy the user has, for when it can't be downloaded."""
        if self.proton:
            from . import proton
            app.proton = proton.add_build(self.proton,
                                          archive or self.payload(self.proton["file"]),
                                          progress, stop)

    def is_full_installer(self, path: Path) -> bool:
        pattern = self.installer.get("match")
        return bool(pattern and re.search(pattern, re.sub(r"[_\-.+]+", " ", path.name), re.I))

    def app_settings(self) -> dict:
        """Keyword arguments for core.App()."""
        return {"dll_overrides": dict(self.dll_overrides), "env": dict(self.env),
                "file_types": [{"ext": e, "shortcut": -1} for e in self.file_types],
                "recipe": self.id, **self.settings}

    def install_options(self, installer: Path) -> dict:
        """Keyword arguments for core.install()."""
        return {"extra_verbs": tuple(self.verbs),
                "reg_edits": tuple(tuple(e) for e in self.registry),
                "winver": self.winver, "main_exe": self.main_exe, "files": self.files,
                "installer_args": self.installer_args(installer)}

    def installer_args(self, path: Path) -> tuple:
        return tuple(self.installer.get("args", ())) if self.is_full_installer(path) else ()


def load_all() -> list[Recipe]:
    """Fröccs' own recipes; an extension's one with the same id replaces it."""
    files = {f.stem: f for d in (RECIPE_DIR, *(e.recipe_dir for e in extensions.load_all()))
             for f in d.glob("*.json")}
    out = []
    for _stem, f in sorted(files.items()):
        try:
            data = json.loads(f.read_text())
        except (OSError, json.JSONDecodeError):
            continue
        known = set(Recipe.__dataclass_fields__) - {"id", "folder"}
        out.append(Recipe(id=f.stem, folder=f.parent,
                          **{k: v for k, v in data.items() if k in known}))
    return out


def get(recipe_id: str) -> Optional[Recipe]:
    return next((r for r in load_all() if r.id == recipe_id), None)


def find(*names: str) -> Optional[Recipe]:
    """First recipe whose pattern matches any of the given names."""
    text = " ".join(n for n in names if n)
    text = re.sub(r"[_\-.]+", " ", text)
    for r in load_all():
        if re.search(r.match, text, re.I):
            return r
    return None
