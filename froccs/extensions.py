"""
Extensions: support for one big program, kept out of Fröccs itself.

An extension is a .froccsext file (a zip) that is unpacked to
~/.local/share/froccs/extensions/<id>/. Only extension.json is required:

    extension.json   {"id", "name", "version", "description", "author",
                      "min_froccs", "options": [{"key", "title", "subtitle",
                      "default"}]}
    recipes/*.json   program settings, same format as Fröccs' own recipes
    payload/         big files a recipe names (an installer, a Proton build);
                     whatever isn't here is downloaded instead
    lang/hu.json     translations {English: Hungarian}
    code/__init__.py optional hooks:
        on_launch(app, options)   before each start of one of its programs; may
                                  return {variable: value} for this start only
        command(args) -> int      `froccs ext <id> <args>`
        health() -> [(status, title, detail, fix)]

"options" are switches shown in the program's Settings. An app belongs to the
extension that has its recipe. The hooks run with the user's own rights, so
the window asks before adding an extension.
"""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import sys
import tempfile
import traceback
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import __version__, i18n
from .i18n import _
from .paths import EXTENSION_DIR

MANIFEST = "extension.json"


class ExtensionError(RuntimeError):
    pass


@dataclass
class Extension:
    id: str
    name: str
    version: str
    path: Path
    description: str = ""
    author: str = ""
    min_froccs: str = ""
    options: list = field(default_factory=list)

    @property
    def recipe_dir(self) -> Path:
        return self.path / "recipes"

    @property
    def payload_dir(self) -> Path:
        return self.path / "payload"

    def option(self, app, key: str) -> bool:
        default = next((o.get("default", False) for o in self.options if o["key"] == key), False)
        return bool(app.options.get(key, default))


def _numbers(version: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", version))


def _parse(text: str, path: Path) -> Extension:
    try:
        data = json.loads(text)
        known = {k: v for k, v in data.items()
                 if k in Extension.__dataclass_fields__ and k != "path"}
        ext = Extension(path=path, **known)
        if not all(isinstance(o["key"], str) and isinstance(o["title"], str)
                   for o in ext.options):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError) as e:
        raise ExtensionError(_("This isn't a valid Fröccs extension.")) from e
    if not isinstance(ext.id, str) or not re.fullmatch(r"[a-z0-9][a-z0-9-]*", ext.id):
        raise ExtensionError(_("This isn't a valid Fröccs extension."))
    return ext


def load_all() -> list[Extension]:
    out = []
    for f in sorted(EXTENSION_DIR.glob(f"*/{MANIFEST}")):
        if f.parent.name.startswith("."):
            continue                                   # half-unpacked
        try:
            ext = _parse(f.read_text(), f.parent)
        except (OSError, ExtensionError):
            continue
        for lang in (f.parent / "lang").glob("*.json"):
            try:
                i18n.add(lang.stem, json.loads(lang.read_text()))
            except (OSError, ValueError):
                pass
        out.append(ext)
    return out


def get(ext_id: str) -> Optional[Extension]:
    return next((e for e in load_all() if e.id == ext_id), None)


def for_app(app) -> Optional[Extension]:
    """The extension whose recipe the app was installed with."""
    if not app.recipe:
        return None
    return next((e for e in load_all() if (e.recipe_dir / f"{app.recipe}.json").is_file()), None)


# ----------------------------------------------------------- add / remove --

def read(file: Path) -> Extension:
    """What's in a .froccsext file, without installing it."""
    try:
        with zipfile.ZipFile(file) as z:
            ext = _parse(z.read(MANIFEST).decode(), file)
            for name in z.namelist():               # its description, translated
                if m := re.fullmatch(r"lang/(\w+)\.json", name):
                    try:
                        i18n.add(m.group(1), json.loads(z.read(name)))
                    except (ValueError, AttributeError):
                        pass
    except (OSError, KeyError, UnicodeDecodeError, zipfile.BadZipFile) as e:
        raise ExtensionError(_("This isn't a valid Fröccs extension.")) from e
    if _numbers(ext.min_froccs) > _numbers(__version__):
        raise ExtensionError(_("{name} needs Fröccs {version} or newer.").format(
            name=ext.name, version=ext.min_froccs))
    return ext


def install(file: Path, progress: Callable[[str, float], None] = lambda *_a: None) -> Extension:
    """Add an extension, or replace it with another version."""
    ext = read(file)
    EXTENSION_DIR.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix=".new-", dir=EXTENSION_DIR))
    try:
        with zipfile.ZipFile(file) as z:
            items = z.infolist()
            total = sum(i.file_size for i in items) or 1
            if shutil.disk_usage(EXTENSION_DIR).free < total:
                raise ExtensionError(_("Not enough free disk space for the extension."))
            done = 0
            for item in items:
                target = (tmp / item.filename).resolve()
                if not target.is_relative_to(tmp.resolve()):
                    raise ExtensionError(_("This isn't a valid Fröccs extension."))
                z.extract(item, tmp)
                done += item.file_size
                progress(_("Adding {name}").format(name=ext.name), done / total)
        dest, old = EXTENSION_DIR / ext.id, EXTENSION_DIR / f".old-{ext.id}"
        shutil.rmtree(old, ignore_errors=True)
        if dest.exists():
            dest.rename(old)
        tmp.rename(dest)
        dest.chmod(0o755)
        shutil.rmtree(old, ignore_errors=True)
    except (OSError, zipfile.BadZipFile) as e:
        raise ExtensionError(str(e)) from e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    _modules.pop(ext.id, None)
    return get(ext.id)


def remove(ext_id: str) -> None:
    """Programs installed with it stay, only their extras stop working."""
    if ext := get(ext_id):
        shutil.rmtree(ext.path, ignore_errors=True)
        _modules.pop(ext_id, None)


# ------------------------------------------------------------------ hooks --

_modules: dict = {}


def _module(ext: Extension):
    if ext.id in _modules:
        return _modules[ext.id]
    init = ext.path / "code" / "__init__.py"
    module = None
    if init.is_file():
        name = "froccs_ext_" + ext.id.replace("-", "_")
        for old in [m for m in sys.modules if m == name or m.startswith(name + ".")]:
            del sys.modules[old]
        spec = importlib.util.spec_from_file_location(
            name, init, submodule_search_locations=[str(init.parent)])
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
    _modules[ext.id] = module
    return module


def on_launch(app) -> dict[str, str]:
    """Environment variables from the program's extension, for this start.
    A broken extension must never keep a program from starting."""
    ext = for_app(app)
    if not ext:
        return {}
    try:
        hook = getattr(_module(ext), "on_launch", None)
        if hook:
            env = hook(app, {o["key"]: ext.option(app, o["key"]) for o in ext.options})
            return {str(k): str(v) for k, v in (env or {}).items()}
    except Exception:
        app.log_file.parent.mkdir(parents=True, exist_ok=True)
        with open(app.log_file, "a") as f:
            f.write(f"Extension {ext.id}:\n{traceback.format_exc()}")
    return {}


def health() -> list[tuple]:
    out = []
    for ext in load_all():
        try:
            hook = getattr(_module(ext), "health", None)
            out += hook() if hook else []
        except Exception as e:
            out.append(("warn", ext.name, str(e), ""))
    return out


def command(ext_id: str, args: list[str]) -> int:
    ext = get(ext_id)
    hook = getattr(_module(ext), "command", None) if ext else None
    if not hook:
        print(f"No extension command: {ext_id}")
        return 1
    return hook(args) or 0
