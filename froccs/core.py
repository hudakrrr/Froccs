"""
Fröccs core - apps, settings, Windows environments, installing and launching.

How it works, from the basics:

* Wine translates Windows API calls into Linux ones. Proton is Valve's Wine
  build with extra parts (DXVK, VKD3D, fixes). We never call Wine directly:
  we call `umu-run`, which starts Proton inside Valve's Steam Runtime
  container - the same environment Steam uses, just without Steam.

* Every app gets its own *prefix*: a folder that looks like a fresh Windows
  install (drive_c + registry files). Apps can't break each other this way.

* Two ready-made *templates* are built once and copied for new apps:
  "base" (fonts, Visual C++, MSXML, GDI+) and "dotnet" (base + .NET 4.8).
  The installer analysis decides which one an app needs. On Fedora's Btrfs
  the copy is a reflink: instant and no extra disk space.
"""
from __future__ import annotations

import fcntl
import glob
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import time
import urllib.request
import uuid
import zlib
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from . import proton, registry
from .i18n import _
from .paths import (APP_ID, DATA_DIR, DB_FILE, DESKTOP_DIR, ICON_DIR, LAUNCHER,  # noqa: F401
                    LOG_DIR, PREFIX_DIR, SETTINGS_FILE, DOWNLOAD_DIR, SNAPSHOT_DIR, TEMPLATE_DIR,
                    drive_c, windows_user_dir, wine_root)

Progress = Callable[[str, float], None]

# ------------------------------------------------------------- templates --

TEMPLATES = {
    "base": ("corefonts", "vcrun2022", "msxml6", "gdiplus", "fontsmooth=rgb"),
    "dotnet": ("dotnet48",),            # built on top of a copy of "base"
}

VERB_NAMES = {
    "corefonts": "Microsoft core fonts",
    "vcrun2022": "Visual C++ runtime",
    "dotnet48": ".NET Framework 4.8 (slow, about 10 minutes)",
    "msxml6": "MSXML 6",
    "gdiplus": "GDI+",
    "mfc42": "MFC runtime",
    "fontsmooth=rgb": "font smoothing",
    "arial": "Arial font",
    "vcrun2005": "Visual C++ 2005 runtime",
    "vcrun2008": "Visual C++ 2008 runtime",
    "vcrun2013": "Visual C++ 2013 runtime",
}

DLL_MODES = {            # what the user picks -> WINEDLLOVERRIDES syntax
    "native,builtin": "n,b",
    "builtin,native": "b,n",
    "native": "n",
    "builtin": "b",
    "disabled": "",
}

# ------------------------------------------------------------- settings --

DEFAULT_SETTINGS = {
    "default_scale": 100,
    "view": "list",             # list | grid
    "nocow": False,             # Btrfs: no copy-on-write for prefixes
    "speed_mode": False,        # skip fsync during installs (libeatmydata)
    "auto_snapshots": True,     # restore point before running other programs
    "prebuild": True,           # build templates in the background
    "language": "auto",         # auto | en | hu
}


def load_settings() -> dict:
    s = dict(DEFAULT_SETTINGS)
    try:
        s.update(json.loads(SETTINGS_FILE.read_text()))
    except (FileNotFoundError, json.JSONDecodeError):
        pass
    return s


def save_settings(settings: dict) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(settings, indent=2))
    apply_nocow(settings.get("nocow", False))


def apply_nocow(enabled: bool) -> None:
    """
    Btrfs "copy-on-write" makes the many tiny save-now writes of installers
    slow. chattr +C on a folder makes NEW files inside it skip it (no
    compression and no cheap reflink copies from normal folders).
    """
    if not shutil.which("chattr"):
        return
    for d in (PREFIX_DIR, TEMPLATE_DIR, SNAPSHOT_DIR):
        d.mkdir(parents=True, exist_ok=True)
        subprocess.run(["chattr", "+C" if enabled else "-C", str(d)], capture_output=True)


# ----------------------------------------------------------------- apps --

@dataclass
class App:
    id: str
    name: str
    exe: str = ""                 # main program (Linux path inside the prefix)
    scale: int = 100              # percent
    dotnet: bool = False          # created from the .NET template
    graphics: str = "dxvk"        # dxvk (Vulkan) | wined3d (OpenGL)
    wayland: bool = False
    ntsync: bool = False
    debug: bool = False
    proton: str = ""              # "" = newest GE-Proton, else a pinned build
    args: str = ""                # extra launch arguments
    env: dict = field(default_factory=dict)
    launch_options_on: bool = True
    dll_overrides: dict = field(default_factory=dict)
    shortcuts: list = field(default_factory=list)   # extra menu entries [{name, exe, screen}]
    file_types: list = field(default_factory=list)  # [{ext, shortcut}] shortcut -1 = main
    file_types_removed: list = field(default_factory=list)
    protocols: list = field(default_factory=list)
    autostart: bool = False
    tray_window: bool = False     # Wine's little tray-icon window (GNOME has no tray)
    scale_auto: bool = False      # follow the screen's scaling at each start
    screen: str = ""              # keep windows on this screen ("DP-2"), "" = any
    gamemode: bool = False        # Feral GameMode while running
    mangohud: bool = False        # FPS/performance overlay
    fps_limit: int = 0            # 0 = no limit
    fullscreen_fix: bool = True   # promote "screen minus top bar" game windows to fullscreen
    gamescope: bool = False       # run inside Valve's Gamescope (always real fullscreen)
    match_resolution: bool = True  # write the screen's resolution into the game's settings
    fonts: list = field(default_factory=list)       # font files we installed
    share_home: bool = True       # Documents, Desktop... = your real folders
    drives: dict = field(default_factory=dict)      # {"d": "/path"}
    hide_z: bool = False
    com_ports: dict = field(default_factory=dict)   # {"COM1": "/dev/serial/by-id/..."}
    recipe: str = ""
    options: dict = field(default_factory=dict)     # switches of its extension
    versioned: bool = False       # updates put the program in a new folder
    patient: bool = False         # loads slowly: hold back GNOME's "not responding" question
    icon: str = ""
    profile: str = ""             # pre-0.3 field, only read for migration

    @property
    def prefix(self) -> Path:
        return PREFIX_DIR / self.id

    @property
    def desktop_file(self) -> Path:
        return DESKTOP_DIR / f"froccs-{self.id}.desktop"

    @property
    def log_file(self) -> Path:
        return LOG_DIR / f"{self.id}.log"

    def shortcut_exe(self, index: int) -> str:
        if index < 0 or index >= len(self.shortcuts):
            return self.exe
        return self.shortcuts[index]["exe"]


def _migrate(app: App) -> App:
    """Apps made by 0.1/0.2 had a 'profile' instead of separate settings."""
    if app.profile:
        if app.profile in ("autodesk", "plc"):
            app.dotnet = True
        if app.profile == "plc":
            app.graphics = "wined3d"
        app.profile = ""
    return app


def load_apps() -> list[App]:
    try:
        raw = json.loads(DB_FILE.read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return []
    known = App.__dataclass_fields__
    return [_migrate(App(**{k: v for k, v in item.items() if k in known})) for item in raw]


def save_apps(apps: list[App]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    tmp = DB_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps([asdict(a) for a in apps], indent=2))
    tmp.replace(DB_FILE)          # atomic: never a half-written file


def get_app(app_id: str) -> Optional[App]:
    app = next((a for a in load_apps() if a.id == app_id), None)
    return app or _installing_app(app_id)


# An app is only added to apps.json once it's installed. But a login link can
# arrive DURING the install (Autodesk's installer asks you to sign in), and it
# is handled by a separate `froccs url <id> <link>` process. So an app being
# installed is written down here, where get_app() finds it.

def _installing_file(app_id: str) -> Path:
    return DATA_DIR / "run" / f"installing-{app_id}.json"


def _installing_app(app_id: str) -> Optional[App]:
    try:
        item = json.loads(_installing_file(app_id).read_text())
    except (OSError, json.JSONDecodeError):
        return None
    app = App(**{k: v for k, v in item.items() if k in App.__dataclass_fields__})
    return app if app.prefix.is_dir() else None


def mark_installing(app: App) -> None:
    f = _installing_file(app.id)
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(asdict(app)))


def unmark_installing(app: App) -> None:
    _installing_file(app.id).unlink(missing_ok=True)


def upsert_app(app: App) -> None:
    apps = [a for a in load_apps() if a.id != app.id]
    apps.append(app)
    apps.sort(key=lambda a: a.name.lower())
    save_apps(apps)


def make_id(name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:32] or "app"
    return f"{slug}-{uuid.uuid4().hex[:6]}"


def guess_name(installer: Path) -> str:
    """'AutoCAD_2025_English_win_64bit_dlm.sd.exe' -> 'AutoCAD 2025'."""
    stem = re.sub(r"[_\-.]+", " ", installer.stem)
    year = r"(?:19|20)\d\d"
    junk = (r"\b(setup|install(er)?|x64|x86|win(64|32)?|64 ?bit|32 ?bit|en[ -]?us|"
            r"english|dlm|sd|full|offline|web|v?(?!" + year + r"\b)\d+(\s\d+)*)\b")
    name = re.sub(junk, " ", stem, flags=re.I)
    name = re.sub(r"\s+", " ", name).strip()
    return name or installer.stem


# ---------------------------------------------------------- dependencies --

def umu_path() -> Optional[str]:
    """umu-run from PATH, or the copy install.sh puts in ~/.local/bin."""
    local = Path.home() / ".local" / "bin" / "umu-run"
    return shutil.which("umu-run") or (str(local) if os.access(local, os.X_OK) else None)


def missing_dependencies() -> tuple[list[str], list[str]]:
    required = [] if umu_path() else ["umu-launcher"]
    optional = [] if (shutil.which("wrestool") and shutil.which("icotool")) else ["icoutils"]
    return required, optional


EATMYDATA = next(iter(sorted(
    p for d in ("/usr/lib64", "/usr/lib", "/usr/lib/x86_64-linux-gnu")
    for p in glob.glob(f"{d}/libeatmydata.so*"))), None)


def ntsync_available() -> bool:
    return os.path.exists("/dev/ntsync") and os.access("/dev/ntsync", os.R_OK | os.W_OK)


# Loads the kernel part now and at every start of the computer, unless the
# distribution already does the latter. Runs as root: nothing variable in here.
_NTSYNC_ON = """set -e
modprobe ntsync
grep -qsx ntsync /usr/lib/modules-load.d/*.conf /etc/modules-load.d/*.conf && exit 0
mkdir -p /etc/modules-load.d
echo ntsync > /etc/modules-load.d/ntsync.conf
"""


def enable_ntsync() -> bool:
    """Turn NTSYNC on in the kernel. The system asks for the password.
    False: the user closed that window. RuntimeError: it didn't work."""
    try:
        r = subprocess.run(["pkexec", "sh", "-c", _NTSYNC_ON], capture_output=True, text=True)
    except FileNotFoundError:
        raise RuntimeError("Couldn't ask for the password (pkexec is missing). The health "
                           "check has a command for the terminal.")
    if r.returncode == 126:
        return False
    for _i in range(20):                     # the device appears a moment later
        if ntsync_available():
            break
        time.sleep(0.1)
    if not ntsync_available():
        if r.returncode == 127:
            raise RuntimeError("The system didn't allow it: it needs an administrator's password.")
        raise RuntimeError("NTSYNC couldn't be turned on. It needs Linux 6.14 or newer, with "
                           "the ntsync kernel module.")
    if r.returncode:
        raise RuntimeError("NTSYNC is on, but only until the computer restarts.")
    return True


# -------------------------------------------------------- environment --

def dll_override_string(overrides: dict) -> str:
    parts = ["winemenubuilder.exe=d"]      # no duplicate menu entries from Wine
    for dll, mode in overrides.items():
        dll = dll.strip()
        if dll:
            parts.append(f"{dll}={DLL_MODES.get(mode, mode)}")
    return ";".join(parts)


def base_env(prefix: Path, pinned: str = "", verb: Optional[str] = None) -> dict:
    env = os.environ.copy()
    # Fröccs may have switched its own window to another language; programs
    # keep the system's language (i18n.apply_toolkit_language).
    if "FROCCS_SYSTEM_LANGUAGE" in env:
        original = env.pop("FROCCS_SYSTEM_LANGUAGE")
        if original:
            env["LANGUAGE"] = original
        else:
            env.pop("LANGUAGE", None)
    env.update({
        "WINEPREFIX": str(prefix),
        "GAMEID": "0",                 # no game-specific protonfixes
        "STORE": "none",
        "PROTONPATH": proton.resolve(pinned),
        "WINEDEBUG": "-all",           # Wine debug output costs CPU
        "WINEDLLOVERRIDES": dll_override_string({}),
    })
    if verb:
        # Proton's default 'waitforexitandrun' first waits for everything
        # already running in the prefix to exit. 'run' joins it right away -
        # needed e.g. so a login link reaches the running program.
        env["PROTON_VERB"] = verb
    return env


# Proton names every window "steam_app_<game id>" (its X11 WM_CLASS). With the
# same id for everything, GNOME can't tell programs apart and the dash shows a
# generic icon called "steam_app_0". So each program, and each extra menu entry,
# gets its own stable number. umu takes the trailing digits of GAMEID as the
# Steam app id. The numbers start at 1.9 billion, far above any real Steam game,
# so no game-specific Proton/umu fixes are applied by accident.
GAME_ID_BASE = 1_900_000_000


def game_id(app: App, shortcut: int = -1) -> int:
    return GAME_ID_BASE + (zlib.crc32(app.id.encode()) % 20_000_000) * 10 + (shortcut + 1) % 10


def window_class(app: App, shortcut: int = -1) -> str:
    return f"steam_app_{game_id(app, shortcut)}"


def app_env(app: App, verb: Optional[str] = None, launch: bool = False,
            shortcut: int = -1) -> dict:
    env = base_env(app.prefix, app.proton, verb)
    env["GAMEID"] = f"umu-{game_id(app, shortcut)}"
    env["WINEDLLOVERRIDES"] = dll_override_string(app.dll_overrides)
    if app.graphics == "wined3d":
        env["PROTON_USE_WINED3D"] = "1"
    if app.wayland and not use_gamescope(app):
        env["PROTON_ENABLE_WAYLAND"] = "1"
    # Xalia is Proton's gamepad helper for desktop programs (Steam Deck). On a
    # PC it only costs CPU and fills the log with exceptions.
    env["PROTON_USE_XALIA"] = "0"
    if app.ntsync and ntsync_available():
        env["PROTON_USE_NTSYNC"] = "1"
    if app.debug:
        env.pop("WINEDEBUG", None)
        env["PROTON_LOG"] = "1"
        env["PROTON_LOG_DIR"] = str(LOG_DIR / "debug")
        env["UMU_LOG"] = "debug"
        (LOG_DIR / "debug").mkdir(parents=True, exist_ok=True)
    if app.fps_limit > 0:
        env["DXVK_FRAME_RATE"] = str(app.fps_limit)       # DirectX 9-11
        env["VKD3D_FRAME_RATE"] = str(app.fps_limit)      # DirectX 12
    if launch and app.launch_options_on:
        env.update({k: str(v) for k, v in app.env.items()})
    return env


# ---------------------------------------------------- running processes --

def _run(args: list[str], env: dict, log: Path, cwd: Optional[Path] = None,
         stop=None) -> int:
    """Run `umu-run <args>` and wait (or until `stop` is set). Output -> log."""
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "a") as lf:
        lf.write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S')}  umu-run {' '.join(args)}\n")
        lf.flush()
        proc = subprocess.Popen([umu_path() or "umu-run", *args], env=env, cwd=cwd,
                                stdin=subprocess.DEVNULL, stdout=lf,
                                stderr=subprocess.STDOUT)
        while True:
            try:
                return proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                if stop is not None and stop.is_set():
                    return 0          # leave it running; the user said it's done


def prefix_pids(prefix: Path) -> list[int]:
    """
    PIDs of every process running inside this prefix. Installers often start
    a child and exit at once, so we look at all processes: each Wine process
    carries WINEPREFIX in its environment.
    """
    want = str(prefix).encode()
    me, pids = os.getpid(), []
    for entry in os.listdir("/proc"):
        if not entry.isdigit() or int(entry) == me:
            continue
        try:
            environ = Path(f"/proc/{entry}/environ").read_bytes()
        except OSError:
            continue
        for var in environ.split(b"\0"):
            if var.startswith(b"WINEPREFIX="):
                val = var[11:].rstrip(b"/")
                if val == want or val.startswith(want + b"/"):
                    pids.append(int(entry))
                break
    return pids


def is_running(app: App) -> bool:
    return bool(prefix_pids(app.prefix))


def wait_until_idle(prefix: Path, stop=None, poll: float = 2.0) -> None:
    """Wait until nothing runs in the prefix (or `stop`, a threading.Event)."""
    while prefix_pids(prefix):
        if stop is not None:
            if stop.wait(poll):
                return
        else:
            time.sleep(poll)


# Windows' own background processes. They keep running after an installer is
# done; .NET's optimiser (mscorsvw) alone can take many minutes.
BACKGROUND_EXES = {
    "services.exe", "winedevice.exe", "svchost.exe", "plugplay.exe", "rpcss.exe",
    "lsass.exe", "explorer.exe", "tabtip.exe", "wineboot.exe", "conhost.exe",
    "mscorsvw.exe", "ngen.exe", "umu.exe", "steam.exe", "xalia.exe",
}


def foreground_programs(prefix: Path) -> list[str]:
    """Names of the real programs running in the prefix, without Windows'
    background services and without umu/Proton's own Linux processes."""
    out = []
    for pid in prefix_pids(prefix):
        try:
            argv0 = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0]
        except OSError:
            continue
        name = re.split(r"[\\/]", argv0.decode(errors="replace"))[-1].lower()
        if name.endswith((".exe", ".tmp", ".msi")) and name not in BACKGROUND_EXES:
            out.append(name)
    return out


def shut_down_prefix(prefix: Path, timeout: float = 20) -> None:
    """End what's left in the prefix, like shutting Windows down. The
    wineserver holds the registry in memory and saves it on SIGTERM, so it is
    asked first; killing it right away would lose the last changes."""
    def wineservers() -> list[int]:
        out = []
        for pid in prefix_pids(prefix):
            try:
                if Path(f"/proc/{pid}/comm").read_text().strip() == "wineserver":
                    out.append(pid)
            except OSError:
                pass
        return out

    for pid in wineservers():
        try:
            os.kill(pid, signal.SIGTERM)
        except OSError:
            pass
    end = time.monotonic() + timeout
    while wineservers() and time.monotonic() < end:
        time.sleep(0.2)
    kill_prefix(prefix)


def kill_prefix(prefix: Path) -> int:
    pids = prefix_pids(prefix)
    for pid in pids:
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return len(pids)


def copy_tree(src: Path, dst: Path) -> None:
    """Reflink copy: instant and free on Btrfs/XFS, normal copy elsewhere."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    # resolve(): a template moved to another drive behind a link must be copied,
    # not the link, or the app would write into the template itself
    subprocess.run(["cp", "-a", "--reflink=auto", str(src.resolve()), str(dst)], check=True)


# --------------------------------------------------------------- scaling --

def apply_scale(app: App) -> None:
    """
    Windows' scaling = LogPixels: 96 = 100 %, 120 = 125 %, 144 = 150 %.

    Wine has stored it in two places over the years:
      HKCU\\Control Panel\\Desktop\\LogPixels   (per user, older Wine)
      HKCC\\Software\\Fonts\\LogPixels          (what winecfg writes, and what
                                              current Wine/Proton reads)
    HKCC (HKEY_CURRENT_CONFIG) isn't a real key but a link to
    HKLM\\System\\CurrentControlSet\\Hardware Profiles\\Current, which is itself a
    link. Editing system.reg by hand could create a broken duplicate there, so
    we let Wine's own regedit write both keys.

    The value can be higher than app.scale: see screens.x11_oversize.
    """
    from . import screens
    dpi = round(96 * screens.windows_percent(app) / 100)
    root = wine_root(app.prefix)
    user_reg = root / "user.reg"
    if user_reg.exists() and not is_running(app):
        registry.set_dword(user_reg, "Control Panel\\Desktop", "LogPixels", dpi)
    tmp = drive_c(app.prefix) / "windows" / "temp"
    tmp.mkdir(parents=True, exist_ok=True)
    reg_file = tmp / "froccs-dpi.reg"
    reg_file.write_text("REGEDIT4\r\n\r\n"
                        "[HKEY_CURRENT_USER\\Control Panel\\Desktop]\r\n"
                        f'"LogPixels"=dword:{dpi:08x}\r\n\r\n'
                        "[HKEY_CURRENT_CONFIG\\Software\\Fonts]\r\n"
                        f'"LogPixels"=dword:{dpi:08x}\r\n', encoding="ascii")
    _run(["regedit", "/S", r"C:\windows\temp\froccs-dpi.reg"],
         app_env(app, "run"), app.log_file)
    reg_file.unlink(missing_ok=True)


def read_scale(app: App) -> dict[str, Optional[int]]:
    """What the prefix's registry files say right now, for diagnostics."""
    root = wine_root(app.prefix)
    out: dict[str, Optional[int]] = {}
    for label, fname, pattern in (
            ("HKCU Control Panel\\Desktop", "user.reg", r"control panel\\desktop"),
            ("HKCC Software\\Fonts", "system.reg",
             r"system\\(currentcontrolset|controlset\d+)\\hardware profiles\\(current|\d+)"
             r"\\software\\fonts")):
        out[label] = None
        for key, values in registry.read_sections(root / fname).items():
            if re.fullmatch(pattern, key) and "logpixels" in values:
                m = re.match(r"dword:([0-9a-f]+)", values["logpixels"])
                if m:
                    out[label] = round(int(m.group(1), 16) * 100 / 96)
    return out


# -------------------------------------------------------- windows version --

def windows_major(prefix: Path) -> Optional[int]:
    """The Windows version programs see: 6 = Windows 7/8, 10 = Windows 10/11."""
    values = registry.get_values(wine_root(prefix) / "system.reg",
                                 "Software\\Microsoft\\Windows NT\\CurrentVersion")
    m = re.match(r"dword:([0-9a-f]+)", values.get("currentmajorversionnumber", ""))
    return int(m.group(1), 16) if m else None


def set_windows_version(prefix: Path, version: str, env: dict, log: Path) -> None:
    """version: win10, win11..."""
    _run(["winecfg", "/v", version], env, log)
    wait_until_idle(prefix)


# ---------------------------------------------------------- proton switch --

def settle_proton(app: App) -> None:
    """
    The first start with another Proton build updates the prefix's Windows
    files. With Microsoft's .NET installed, one step of that ("rundll32")
    stops at an error box and the program never starts. So run the update by
    itself first, with Wine's own mscoree.dll standing in for .NET's; the
    installed .NET isn't changed. Takes about 10 seconds, only after a switch.
    """
    if not app.dotnet or is_running(app):
        return
    build = Path(proton.resolve(app.proton)).name
    try:                                       # Proton notes its own folder here
        if f"/{build}/" in (app.prefix / "config_info").read_text():
            return
    except OSError:
        return
    env = app_env(app)
    env["WINEDLLOVERRIDES"] += ";mscoree=b"
    _run(["cmd", "/c", "exit", "0"], env, app.log_file,
         stop=_InstallerDone(app.prefix, quiet=60))
    shut_down_prefix(app.prefix)


# -------------------------------------------------------------- templates --

class InstallError(RuntimeError):
    pass


def running_installer_text() -> str:
    return _("Running the installer\nFollow the installer's own window. If it "
             "starts the program at the end, close the program to continue.")


class _SilentProgress:
    """A vendor's full installer often runs without any window. Show that it's
    alive: how much it has installed, and for how long it has been running."""

    def __init__(self, prefix: Path, progress: Progress, every: float = 15,
                 quiet_after: float = 300):
        self.root, self.progress = drive_c(prefix), progress
        self.every, self.quiet_after = every, quiet_after
        self.began = self.changed = time.monotonic()
        self.next = 0.0
        self.first = self.size = self._measure()

    def _measure(self) -> int:
        from .maint import size_of
        return size_of(self.root)

    def __call__(self) -> None:
        now = time.monotonic()
        if now < self.next:
            return
        size = self._measure()
        if abs(size - self.size) > 1 << 20:
            self.changed = now
        self.size = size
        self.next = time.monotonic() + self.every
        still = now - self.changed
        if still >= self.quiet_after:
            text = _("The installer hasn't written anything for {n} minutes").format(
                n=int(still // 60)) + "\n" + _("It may still be working. If nothing changes for "
                                               "a long time, it is probably stuck.")
        else:
            text = _("The installer is working in the background") + "\n" + _(
                "It has no window of its own. This can take 10 to 30 minutes.")
        text += "\n\n" + _("{mb} MB installed · {n} minutes").format(
            mb=max(0, size - self.first) >> 20, n=int((now - self.began) // 60))
        self.progress(text, 0.7)


def asks_if_finished(text: str) -> bool:
    """Is this a progress text where the user may say the installer is done?"""
    return text == running_installer_text() or text.startswith(
        _("The installer hasn't written anything for {n} minutes").split("{n}")[0] or "\0")


@contextmanager
def _template_lock(key: str, progress: Optional[Progress] = None):
    """Only one process builds a template at a time (window + installer + CLI)."""
    TEMPLATE_DIR.mkdir(parents=True, exist_ok=True)
    with open(TEMPLATE_DIR / f".{key}.lock", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            if progress:
                progress(_("Waiting for the background preparation to finish…"), 0.05)
            fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def template_ready(key: str) -> bool:
    return (TEMPLATE_DIR / key / ".froccs-ready").exists()


def ensure_template(key: str, progress: Progress) -> list[str]:
    """Build a template once. Returns the components that failed."""
    if key == "dotnet":
        ensure_template("base", lambda t, f: progress(t, f * 0.3))
    with _template_lock(key, progress):
        tpl = TEMPLATE_DIR / key
        marker = tpl / ".froccs-ready"
        if marker.exists():
            if key == "dotnet" and windows_major(tpl) == 6:
                # Built by 0.6.7 or older, see the end of this function.
                progress(_("Setting the Windows version"), 0.9)
                set_windows_version(tpl, "win10", base_env(tpl), LOG_DIR / f"template-{key}.log")
            return json.loads(marker.read_text()).get("failed", [])
        shutil.rmtree(tpl, ignore_errors=True)
        env = base_env(tpl)
        log = LOG_DIR / f"template-{key}.log"
        start = 0.3 if key == "dotnet" else 0.0

        if key == "dotnet":
            progress(_("Preparing the .NET environment"), start)
            copy_tree(TEMPLATE_DIR / "base", tpl)
            (tpl / ".froccs-ready").unlink(missing_ok=True)
        else:
            tpl.mkdir(parents=True)
            progress(_("Creating the Windows environment\n(the first time this downloads "
                       "Proton, a few minutes)"), 0.0)
            _run([""], env, log)
            wait_until_idle(tpl)
            if not drive_c(tpl).is_dir():
                shutil.rmtree(tpl, ignore_errors=True)
                raise InstallError(_("Could not create the Windows environment.\nSee {log}").format(log=log))

        verbs = TEMPLATES[key]
        failed = []
        for n, verb in enumerate(verbs):
            progress(_("Installing {what}").format(what=_(VERB_NAMES.get(verb, verb))),
                     start + (1 - start) * (n + 1) / (len(verbs) + 1))
            if _run(["winetricks", "-q", verb], env, log) != 0:
                failed.append(verb)
            wait_until_idle(tpl)
        if key == "dotnet":
            # The .NET 4.8 step leaves the prefix pretending to be Windows 7,
            # which WebView2 and most current programs refuse to install on.
            set_windows_version(tpl, "win10", env, log)
        marker.write_text(json.dumps({"failed": failed, "built": time.time(),
                                      "proton": proton.effective_name()}))
        return failed


def prebuild_templates(progress: Progress) -> None:
    """
    Background job: have both templates ready before they're needed.
    `progress` gets the current step and the OVERALL fraction (0..1). The .NET
    part takes ~3/4 of the total time, so it gets 3/4 of the bar.
    """
    if not umu_path():
        return
    need_base = not template_ready("base")
    if need_base:
        ensure_template("base", lambda t, f: progress(t, f * 0.25))
    if not template_ready("dotnet"):
        start = 0.25 if need_base else 0.0
        ensure_template("dotnet", lambda t, f: progress(t, start + f * (1 - start)))
    progress(_("Done"), 1.0)


# ------------------------------------------------------- finding programs --

_SKIP = re.compile(r"(unins|uninst|setup|install|update|crash|report|helper|redist|"
                   r"dotnet|ndp\d|repair|elevat|service|svc|webview|cefsharp|"
                   r"vc_?redist|activation|licen[cs]e|feedback|sso|adsk|senddmp|"
                   r"cer_|webbrowser|qtwebengine|register|diag)", re.I)


def list_exes(prefix: Path) -> dict[str, int]:
    root, found = drive_c(prefix), {}
    if not root.is_dir():
        return found
    for dirpath, dirnames, files in os.walk(root):
        if Path(dirpath) == root:      # Wine's own C:\windows is never the answer
            dirnames[:] = [d for d in dirnames if d.lower() != "windows"]
        for f in files:
            if f.lower().endswith(".exe"):
                p = os.path.join(dirpath, f)
                try:
                    found[p] = os.path.getsize(p)
                except OSError:
                    pass
    return found


def rank_candidates(before: dict, after: dict, limit: int = 12) -> list[Path]:
    new = [p for p in after if p not in before]
    new.sort(key=lambda p: (bool(_SKIP.search(Path(p).name)), -after[p]))
    return [Path(p) for p in new[:limit]]


# ---------------------------------------------------------------- install --

def _reg_add_args(key: str, name, rtype, data) -> list[str]:
    args = ["reg", "add", key]
    if name:
        args += ["/v", name]
    if rtype:
        args += ["/t", rtype]
    if data is not None:
        args += ["/d", str(data)]
    return args + ["/f"]


def install(app: App, installer: Path, progress: Progress, stop=None,
            extra_verbs: tuple = (), reg_edits: tuple = (),
            winver: str = "", installer_args: tuple = (),
            main_exe: str = "", files: Optional[dict] = None,
            portable: bool = False) -> tuple[list[Path], list[str]]:
    """
    Full install flow (runs for minutes - call from a thread). Returns
    (candidate programs, failed components). `stop` set = user says the
    installer is done. With `portable`, `installer` is a program or folder that
    is only copied (see portable.py).
    """
    from . import devices, portable as portable_programs     # avoids an import cycle

    key = "dotnet" if app.dotnet else "base"
    failed = ensure_template(key, lambda t, f: progress(t, f * 0.55))

    progress(_("Preparing a private copy for this app"), 0.57)
    if app.prefix.exists():
        raise InstallError(_("{path} already exists").format(path=app.prefix))
    copy_tree(TEMPLATE_DIR / key, app.prefix)
    (app.prefix / ".froccs-ready").unlink(missing_ok=True)
    settle_proton(app)

    progress(_("Setting display scaling to {pct} %").format(pct=app.scale), 0.6)
    apply_scale(app)
    devices.apply_all(app)

    env = _installer_env(app)
    mark_installing(app)

    for n, verb in enumerate(extra_verbs):
        progress(_("Installing {what}").format(what=_(VERB_NAMES.get(verb, verb))), 0.6 + 0.08 * n / len(extra_verbs))
        if _run(["winetricks", "-q", verb], env, app.log_file) != 0:
            failed.append(verb)
        wait_until_idle(app.prefix)
    if reg_edits:
        progress(_("Applying program-specific settings"), 0.69)
        for edit in reg_edits:
            _run(_reg_add_args(*edit), env, app.log_file)
        wait_until_idle(app.prefix)
    write_program_files(app, files or {})
    if winver:                                 # last: components may change it
        set_windows_version(app.prefix, winver, env, app.log_file)

    if portable:
        wait_until_idle(app.prefix)
        return prefer_main_exe(portable_programs.add(app, installer, progress),
                               app, main_exe), failed
    if not installer_args:                     # else see _SilentProgress
        progress(running_installer_text(), 0.7)
    found = _run_installer(app, installer, env, progress, stop, installer_args)
    return prefer_main_exe(found, app, main_exe), failed


def _installer_env(app: App) -> dict:
    env = app_env(app)
    if load_settings().get("speed_mode") and EATMYDATA:
        # Turn "save to disk NOW" calls into no-ops during the install only.
        env["LD_PRELOAD"] = (EATMYDATA + " " + env.get("LD_PRELOAD", "")).strip()
    return env


def _run_installer(app: App, installer: Path, env: dict, progress: Progress,
                   stop=None, installer_args: tuple = ()) -> list[Path]:
    """Run the installer in the app's prefix; return the new programs it left."""
    from . import devices, integration
    before = list_exes(app.prefix)
    if installer.suffix.lower() == ".msi":
        args = ["msiexec", "/i", devices.to_windows_path(app, installer)]
    else:
        args = [str(installer)]
    done = _InstallerDone(app.prefix, stop)
    if installer_args:
        done.tick = _SilentProgress(app.prefix, progress)
    with integration.catch_login_links(app):
        _run([*args, *installer_args], env, app.log_file, cwd=installer.parent, stop=done)
        while prefix_pids(app.prefix) and not done.is_set():
            time.sleep(1)
    if done.finished:
        shut_down_prefix(app.prefix)           # only background services are left
    devices.clean_documents_clutter()          # Wine's empty Music, Pictures... folders

    progress(_("Looking for the installed program"), 0.97)
    return rank_candidates(before, list_exes(app.prefix))


def write_program_files(app: App, files: dict) -> None:
    """A recipe's ready-made settings files: {path below the Windows user
    folder: text}. A file the program already has is left alone."""
    user = windows_user_dir(app.prefix)
    for rel, text in files.items() if user else ():
        f = user / rel
        if not f.exists():
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(text, encoding="utf-16")


class _InstallerDone:
    """
    A `stop` event for _run: set when the user says so, or when a program ran
    in the prefix and for `quiet` seconds only Windows' background services
    are left.
    """

    def __init__(self, prefix: Path, user_stop=None, quiet: float = 15):
        self.prefix, self.user_stop, self.quiet = prefix, user_stop, quiet
        self.seen = self.finished = False
        self.last = time.monotonic()
        self.tick: Callable[[], None] = lambda: None

    def is_set(self) -> bool:
        self.tick()
        if self.user_stop is not None and self.user_stop.is_set():
            return True
        now = time.monotonic()
        if foreground_programs(self.prefix):
            self.seen, self.last = True, now
        elif self.seen and now - self.last >= self.quiet:
            self.finished = True
        return self.finished


def download(url: str, dest: Path, progress: Progress, start: float = 0.0,
             end: float = 1.0, stop=None) -> Path:
    """Download with progress. `dest` only appears once it's complete; a copy
    that is already there and as big as the one on the server is reused."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            total = int(r.headers.get("Content-Length") or 0)
            if total and dest.is_file() and dest.stat().st_size == total:
                return dest
            if total and shutil.disk_usage(dest.parent).free < total:
                raise InstallError(_("Not enough free disk space for the download."))
            got, shown = 0, 0.0
            with open(part, "wb") as f:
                while chunk := r.read(1 << 20):
                    if stop is not None and stop.is_set():
                        raise InstallError(_("Download cancelled"))
                    f.write(chunk)
                    got += len(chunk)
                    if time.monotonic() - shown > 0.3:
                        shown = time.monotonic()
                        progress(_("Downloading the installer\n{got} of {total} MB").format(
                            got=got >> 20, total=(total >> 20) or "?"),
                            start + (end - start) * (got / total if total else 0))
        if total and got != total:
            raise proton.DownloadError(_("The download was cut off. Please try again."))
        part.replace(dest)
    except OSError as e:
        raise proton.DownloadError(_("Download failed: {error}").format(
            error=getattr(e, "reason", e))) from e
    finally:
        part.unlink(missing_ok=True)
    return dest


def fetch_installer(recipe, progress: Progress, stop=None) -> Path:
    """The vendor's full installer for a recipe: the copy in its extension,
    or else from the vendor's server."""
    info = recipe.installer
    if local := recipe.payload(info["file"]):
        return local
    return download(info["url"], DOWNLOAD_DIR / info["file"], progress, stop=stop)


def forget_installer(installer: Path) -> None:
    """Installed: free the space, if Fröccs downloaded it."""
    if installer.parent == DOWNLOAD_DIR:
        installer.unlink(missing_ok=True)


def prefer_main_exe(candidates: list[Path], app: App, main_exe: str) -> list[Path]:
    """Put the program the recipe names first (newest copy if there are more)."""
    if not main_exe:
        return candidates
    hits = [Path(p) for p in list_exes(app.prefix) if Path(p).name.lower() == main_exe.lower()]
    hits.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return hits[:1] + [c for c in candidates if c not in hits]


def follow_update(app: App) -> None:
    """Some programs update themselves into a new folder next to the old one
    (Autodesk: webdeploy/production/<version id>/). Start the newest copy."""
    if not app.versioned or not app.exe:
        return
    exe = Path(app.exe)
    copies = [p for p in exe.parent.parent.glob(f"*/{exe.name}") if p.is_file()]
    if not copies:
        return
    newest = max(copies, key=lambda p: p.stat().st_mtime)
    if newest != exe:
        app.exe = str(newest)
        if any(a.id == app.id for a in load_apps()):
            upsert_app(app)


def install_into(app: App, installer: Path, progress: Progress, stop=None,
                 installer_args: tuple = (), portable: bool = False) -> list[Path]:
    """
    Install another program into an existing app's environment, e.g. a mod
    manager next to a game. Both then share the C: drive, registry and
    settings, so each sees the other's files. Returns the new programs.
    """
    if is_running(app):
        raise InstallError(_("Close {name} first, then try again.").format(name=app.name))
    if not drive_c(app.prefix).is_dir():
        raise InstallError(_("{name}'s Windows environment is missing.").format(name=app.name))
    if portable:
        from . import portable as portable_programs
        return portable_programs.add(app, installer, progress)
    if not installer_args:
        progress(running_installer_text(), 0.3)
    known = {os.path.normcase(p) for p in (app.exe, *(s["exe"] for s in app.shortcuts))}
    return [c for c in _run_installer(app, installer, _installer_env(app), progress, stop,
                                       installer_args)
            if os.path.normcase(str(c)) not in known]


def discard(app: App) -> None:
    """Throw away a failed or cancelled install."""
    from . import integration
    kill_prefix(app.prefix)
    integration.forget_links(app)
    unmark_installing(app)
    shutil.rmtree(app.prefix, ignore_errors=True)


# ---------------------------------------------------------------- launch --

def _trim_log(log: Path, max_bytes: int = 5_000_000) -> None:
    if log.exists() and log.stat().st_size > max_bytes:
        log.write_bytes(log.read_bytes()[-max_bytes // 2:])


def _user_args(app: App) -> list[str]:
    if not (app.launch_options_on and app.args.strip()):
        return []
    try:
        return shlex.split(app.args)
    except ValueError:
        return app.args.split()


def _match_resolution(app: App) -> None:
    """Fix the resolution games saved (see gameconfig); note it in the log."""
    from . import gameconfig
    try:
        changed = gameconfig.apply_on_launch(app, running=is_running(app))
    except Exception as e:                     # never block a start over this
        changed = [f"(failed: {e})"]
    if changed:
        with open(app.log_file, "a") as log:
            for path in changed:
                log.write(f"Fröccs: set the screen's resolution in {path}\n")


def launch_detached(app: App, exe: Optional[str] = None, args: Optional[list] = None,
                    user_args: bool = False, shortcut: int = -1) -> None:
    """Start the app (or another exe in its prefix) without waiting."""
    from . import devices, extensions, patience, placement, screens
    settle_proton(app)
    devices.apply_on_launch(app)
    screens.apply_auto(app)
    placement.start_watcher(app)
    patience.start(app)
    follow_update(app)
    ext_env = extensions.on_launch(app)       # the user's own variables win
    target = exe or app.exe
    _trim_log(app.log_file)
    app.log_file.parent.mkdir(parents=True, exist_ok=True)
    _match_resolution(app)
    extra = _user_args(app) if user_args else []
    cmd = [*wrappers(app), umu_path() or "umu-run", target, *extra,
           *devices.win_args(app, args or [])]
    cwd = Path(target).parent if os.path.isabs(target) and Path(target).parent.is_dir() else None
    with open(app.log_file, "a") as log:
        proc = subprocess.Popen(cmd, env={**ext_env, **app_env(app, "run", launch=True,
                                                         shortcut=shortcut)},
                                cwd=cwd, stdin=subprocess.DEVNULL, stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
    request_gamemode(app, proc.pid)


def exec_in_prefix(app: App, exe: str, args: list[str], shortcut: int = -1) -> None:
    """Become the umu-run process (no extra Python process left behind)."""
    from . import devices, extensions, patience, placement, screens
    devices.apply_on_launch(app)
    screens.apply_auto(app)
    placement.start_watcher(app)
    patience.start(app)
    ext_env = extensions.on_launch(app)       # the user's own variables win
    _trim_log(app.log_file)
    app.log_file.parent.mkdir(parents=True, exist_ok=True)
    _match_resolution(app)
    fd = os.open(app.log_file, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    os.dup2(fd, 1)
    os.dup2(fd, 2)
    if Path(exe).parent.is_dir():
        os.chdir(Path(exe).parent)
    cmd = [*wrappers(app), umu_path() or "umu-run", exe, *args]
    request_gamemode(app, os.getpid())        # exec keeps the PID
    os.execvpe(cmd[0], cmd, {**ext_env, **app_env(app, "run", launch=True, shortcut=shortcut)})


def gamemode_available() -> bool:
    return bool(shutil.which("gamemoded") or shutil.which("gamemoderun"))


def request_gamemode(app: App, pid: int) -> None:
    """
    `gamemoderun` works by preloading libgamemodeauto into the program. Proton
    runs programs inside the Steam Runtime container, where the library it
    then loads (libgamemode.so) doesn't exist, so GameMode never switched on.
    Instead we ask the GameMode service directly to treat umu-run's process
    as a game. It switches back by itself when that process ends.
    """
    if not app.gamemode or not shutil.which("gamemoded"):
        return
    subprocess.Popen(["gamemoded", f"-r{pid}"], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def use_gamescope(app: App) -> bool:
    return app.gamescope and bool(shutil.which("gamescope"))


def gamescope_command(app: App) -> list[str]:
    """
    Gamescope is Valve's small compositor for games (the Steam Deck uses it).
    The game draws into Gamescope's own window, and that window is a normal
    fullscreen Wayland/X11 window: the desktop's top bar can't get in the way
    and the game always sees exactly one screen of the right size.
    """
    from . import placement
    mons = placement.monitors()
    mon = next((m for m in mons if app.screen and m.name == app.screen), None) \
        or next((m for m in mons if m.primary), None) or (mons[0] if mons else None)
    cmd = ["gamescope", "-f", "--force-grab-cursor"]
    if mon:
        # -W/-H: Gamescope's window, -w/-h: what the game is told. Same size,
        # so the game renders at the screen's own resolution.
        cmd += ["-W", str(mon.width), "-H", str(mon.height),
                "-w", str(mon.width), "-h", str(mon.height)]
    # -r is Gamescope's refresh rate (and FPS cap). Say it outright: some
    # Gamescope versions fall back to 60 Hz in a window on a 144 Hz screen.
    if app.fps_limit > 0:
        cmd += ["-r", str(app.fps_limit)]
    elif mon and mon.refresh:
        cmd += ["-r", str(int(round(mon.refresh)))]
    if app.mangohud and shutil.which("mangohud"):
        cmd.append("--mangoapp")              # MangoHud the Gamescope way
    return cmd + ["--"]


def wrappers(app: App) -> list[str]:
    """Programs that start the app for us: gamescope / gamemoderun / mangohud."""
    if use_gamescope(app):
        return gamescope_command(app)
    out = []
    if app.gamemode and not shutil.which("gamemoded") and shutil.which("gamemoderun"):
        out.append("gamemoderun")             # old fallback, see request_gamemode
    if app.mangohud and shutil.which("mangohud"):
        out.append("mangohud")
    return out


def launcher_command() -> str:
    if LAUNCHER.exists():
        return f'"{LAUNCHER}"'
    pkg_parent = Path(__file__).resolve().parent.parent      # source checkout
    import sys
    return f'env PYTHONPATH="{pkg_parent}" "{sys.executable}" -m froccs'


def schedule_rescan(app: App) -> None:
    """Programs may register login links / file types on first start or after
    an update, so re-check a little after each launch."""
    cmd = launcher_command()
    subprocess.Popen(["sh", "-c", f"sleep 20; {cmd} links {app.id} >/dev/null; "
                                  f"sleep 70; {cmd} links {app.id} >/dev/null"],
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def launch_shortcut(app: App, index: int, files: list[str]) -> None:
    """Used by the apps-menu entries."""
    from . import devices
    follow_update(app)
    settle_proton(app)
    schedule_rescan(app)
    exec_in_prefix(app, app.shortcut_exe(index),
                   _user_args(app) + devices.win_args(app, files), shortcut=index)
