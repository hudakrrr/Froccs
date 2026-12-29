"""
Proton versions: which ones are installed, which one an app uses, downloads.

Builds live in ~/.local/share/Steam/compatibilitytools.d (Steam and umu
look there too). An app either follows "latest" (newest installed GE-Proton)
or is pinned to one exact build, so an update can't break a working setup.

Valve's own Proton builds (Proton 10.0, Proton - Experimental...) that Steam
installed into its libraries can be pinned too: umu runs them the same way.
GE-Proton is Valve's Proton plus extra fixes, so it's the better default, but
now and then a game works only on Valve's build. Those belong to Steam, so we
never delete them.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path
from typing import Callable, Optional

from .i18n import _
from .paths import COMPAT_TOOLS, HOME


class DownloadError(RuntimeError):
    """Something couldn't be downloaded. The user may have the file already,
    so the caller can offer to pick it (see gui.AddDialog._ask_download)."""


GE_API = "https://api.github.com/repos/GloriousEggroll/proton-ge-custom/releases/latest"


def _version_key(name: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", name)]


STEAM_ROOTS = (HOME / ".local" / "share" / "Steam", HOME / ".steam" / "steam",
               HOME / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam")


def _steam_libraries() -> list[Path]:
    """Every Steam library folder (the main one + extra drives from libraryfolders.vdf)."""
    libs: list[Path] = []
    for root in STEAM_ROOTS:
        if not (root / "steamapps").is_dir():
            continue
        libs.append(root)
        try:
            vdf = (root / "steamapps" / "libraryfolders.vdf").read_text(errors="replace")
        except OSError:
            continue
        libs += [Path(m.replace("\\\\", "\\")) for m in re.findall(r'"path"\s+"([^"]+)"', vdf)]
    out, seen = [], set()
    for lib in libs:
        try:
            real = lib.resolve()
        except OSError:
            continue
        if real not in seen:
            seen.add(real)
            out.append(lib)
    return out


def steam_builds() -> dict[str, Path]:
    """{name: folder} of Valve's Proton builds installed through Steam."""
    out: dict[str, Path] = {}
    for lib in _steam_libraries():
        common = lib / "steamapps" / "common"
        try:
            dirs = sorted(common.iterdir())
        except OSError:
            continue
        for d in dirs:
            if d.name.startswith("Proton") and (d / "proton").exists():
                out.setdefault(d.name, d)
    return out


def _local_builds() -> list[str]:
    if not COMPAT_TOOLS.is_dir():
        return []
    return [p.name for p in COMPAT_TOOLS.iterdir() if (p / "proton").exists()]


def installed() -> list[str]:
    """Names of installed Proton builds: GE-Proton newest first, then the others,
    then Valve's builds from Steam."""
    local = _local_builds()
    local.sort(key=lambda n: (n.startswith("GE-Proton"), _version_key(n)), reverse=True)
    steam = sorted((n for n in steam_builds() if n not in local),
                   key=lambda n: ("Experimental" in n, _version_key(n)), reverse=True)
    return local + steam


def is_steam_build(name: str) -> bool:
    """True for Valve builds Steam manages (we only list and use them)."""
    return bool(name) and not (COMPAT_TOOLS / name / "proton").exists() \
        and name in steam_builds()


def label(name: str) -> str:
    return f"{name} (Steam)" if is_steam_build(name) else name


def path_of(name: str) -> Optional[Path]:
    if not name:
        return None
    if (COMPAT_TOOLS / name / "proton").exists():
        return COMPAT_TOOLS / name
    return steam_builds().get(name)


def newest_ge() -> Optional[str]:
    # Only the official names (GE-Proton11-16): builds an extension brought for
    # one program are used only where they are pinned.
    ge = sorted((n for n in _local_builds() if re.match(r"GE-Proton\d+-\d+", n)),
                key=_version_key, reverse=True)
    return ge[0] if ge else None


def resolve(pinned: str = "") -> str:
    """
    Value for PROTONPATH. A pinned build that still exists wins. Otherwise the
    newest local GE-Proton. Only when none is installed yet do we pass
    'GE-Proton', which makes umu download the newest one (needs internet).
    """
    path = path_of(pinned)
    if path:
        return str(path)
    ge = newest_ge()
    return str(COMPAT_TOOLS / ge) if ge else "GE-Proton"


def effective_name(pinned: str = "") -> str:
    p = resolve(pinned)
    return Path(p).name if "/" in p else p


def latest_release() -> dict:
    """{'name', 'url', 'sha_url', 'size'} of the newest GE-Proton on GitHub."""
    req = urllib.request.Request(GE_API, headers={"Accept": "application/vnd.github+json",
                                                  "User-Agent": "Fröccs"})
    with urllib.request.urlopen(req, timeout=20) as r:
        data = json.load(r)
    tar = next(a for a in data["assets"] if a["name"].endswith(".tar.gz"))
    sha = next((a for a in data["assets"] if a["name"].endswith(".sha512sum")), None)
    return {"name": data["tag_name"], "url": tar["browser_download_url"],
            "sha_url": sha["browser_download_url"] if sha else None,
            "size": tar["size"]}


def _fetch(url: str, dest: Path, digest, size: int, progress, stop=None) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Fröccs"})
    try:
        source = urllib.request.urlopen(req, timeout=60)
    except OSError as e:
        raise DownloadError(_("Download failed: {error}").format(
            error=getattr(e, "reason", e))) from e
    with source as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or size or 0)
        done = 0
        while True:
            try:
                chunk = r.read(1 << 20)
            except OSError as e:
                raise DownloadError(_("Download failed: {error}").format(error=e)) from e
            if not chunk:
                break
            if stop is not None and stop.is_set():
                raise RuntimeError(_("Download cancelled"))
            f.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                progress(f"{done >> 20} / {total >> 20} MB", 0.9 * done / total)
        if r.headers.get("Content-Length") and done != total:
            raise DownloadError(_("The download was cut off. Please try again."))


def _unpack(archive: Path, name: str, tmp: Path) -> None:
    with tarfile.open(archive) as t:
        if hasattr(tarfile, "tar_filter"):
            t.extractall(tmp / "x", filter="tar")   # blocks unsafe paths
        else:                                       # older Python: check by hand
            root = (tmp / "x").resolve()
            for m in t.getmembers():
                if not (root / m.name).resolve().is_relative_to(root):
                    raise RuntimeError(f"Unsafe path in archive: {m.name}")
            t.extractall(tmp / "x")
    top = next((tmp / "x").iterdir())
    if not (top / "proton").is_file():
        raise RuntimeError("No Proton build in the archive.")
    shutil.move(str(top), COMPAT_TOOLS / name)


def download(release: dict, progress: Callable[[str, float], None]) -> str:
    """Download + verify + unpack a GE-Proton release. Returns its name."""
    COMPAT_TOOLS.mkdir(parents=True, exist_ok=True)
    if (COMPAT_TOOLS / release["name"] / "proton").exists():
        return release["name"]
    with tempfile.TemporaryDirectory(dir=COMPAT_TOOLS.parent) as tmp:
        tmp = Path(tmp)
        archive = tmp / "proton.tar.gz"
        h = hashlib.sha512()
        _fetch(release["url"], archive, h, release.get("size") or 0, progress)
        if release.get("sha_url"):
            req = urllib.request.Request(release["sha_url"], headers={"User-Agent": "Fröccs"})
            with urllib.request.urlopen(req, timeout=20) as r:
                expected = r.read().decode().split()[0]
            if expected.lower() != h.hexdigest():
                raise RuntimeError("Download is damaged (checksum mismatch). Try again.")
        progress("Unpacking", 0.92)
        _unpack(archive, release["name"], tmp)
    progress("Done", 1.0)
    return release["name"]


def add_build(info: dict, archive: Optional[Path], progress: Callable[[str, float], None],
              stop=None) -> str:
    """The Proton build an extension brings for its program: from `archive`
    (inside the extension, or picked by the user) or its download address. The checksum in the
    recipe must match either way. Returns its name."""
    name = info["name"]
    if not re.fullmatch(r"[\w.-]+", name) or name.startswith("."):
        raise RuntimeError("Bad Proton name")
    if (COMPAT_TOOLS / name / "proton").exists():
        return name
    COMPAT_TOOLS.mkdir(parents=True, exist_ok=True)

    def show(text, frac):
        progress(_("Getting the program's own Proton version") + "\n" + text, frac)

    with tempfile.TemporaryDirectory(dir=COMPAT_TOOLS.parent) as tmp:
        tmp = Path(tmp)
        h = hashlib.sha256()
        show("", 0.0)
        if archive:
            try:
                with open(archive, "rb") as f:
                    while chunk := f.read(1 << 20):
                        h.update(chunk)
            except OSError as e:
                raise DownloadError(str(e)) from e
            if h.hexdigest() != info["sha256"].lower():
                raise DownloadError(_("{file} isn't the right file, or it's damaged. "
                                      "{wanted} is needed.").format(
                                          file=archive.name, wanted=info["file"]))
        else:
            archive = tmp / "proton.tar.gz"
            _fetch(info["url"], archive, h, info.get("size_mb", 0) << 20, show, stop)
        if h.hexdigest() != info["sha256"].lower():
            raise DownloadError(_("The Proton version is damaged (checksum mismatch). Try again."))
        show(_("Unpacking"), 0.92)
        _unpack(archive, name, tmp)
    return name


def remove(name: str) -> None:
    target = COMPAT_TOOLS / name
    if target.parent == COMPAT_TOOLS and target.is_dir():
        shutil.rmtree(target)
