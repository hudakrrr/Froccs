"""
froccs                          open the window
froccs <installer.exe|.froccs>   open the window with that file
froccs run <id> [--shortcut N] [files]   start an app (used by menu entries)
froccs list                     list installed apps
froccs add <installer> [--name N] [--scale 125] [--dotnet]
froccs add <installer> --into <id>   install next to an app (same C: drive), e.g. a mod manager
froccs get <program>             download and install a program an extension knows
froccs ext [add <file> | remove <id>]    list, add or remove extensions
froccs scale <id> <percent>
froccs stop <id>                force-stop everything the app runs
froccs snapshot <id> [label]    create a restore point
froccs export <id> <file>       export to a .froccs file
froccs import <file>            import a .froccs file
froccs doctor                   health check
froccs url <id> <link>          open a login link (adskidmgr:/login?code=...)
froccs links <id>               re-scan login links and file types, show status
froccs refresh                  rebuild menu entries (run by install.sh on update)
froccs migrate                  move an older setup over (run by install.sh)
froccs remove <id>
froccs screens                  list the screens (names for "keep on screen")
froccs keep-on-screen <id>      keep the app's windows on their screen (started at launch)
"""
import argparse
import subprocess
import sys
from pathlib import Path

from . import analyze, backup, core, extensions, health, integration, portable, proton, recipes


def _progress(text, frac):
    print(f"[{frac * 100:3.0f}%] {text.splitlines()[0]}")


def _pick(cands: list[Path], prompt: str, default: str) -> list[Path]:
    for i, c in enumerate(cands, 1):
        print(f"  {i}) {c}")
    pick = input(prompt).strip() or default
    return [cands[int(p) - 1] for p in pick.split(",")
            if p.strip().isdigit() and 0 < int(p) <= len(cands)]


def cli_add_into(ns, installer: Path) -> int:
    app = core.get_app(ns.into)
    if not app:
        print(f"No app with id '{ns.into}'. See: froccs list")
        return 1
    backup.maybe_auto_snapshot(app, "Before installing another program")
    try:
        cands = core.install_into(app, installer, _progress, portable=ns.portable)
    except Exception as e:
        print(f"Failed: {e}")
        return 1
    if not cands:
        print(f"Installed into {app.name}. No new program found for the apps menu.")
        return 0
    exes = _pick(cands, "Which ones get an apps-menu entry? (e.g. 1 or 1,3; 0 = none) [1]: ", "1")
    integration.add_programs(app, exes, ns.name or "")
    print(f"Installed into {app.name}; {len(exes)} new apps-menu entr{'y' if len(exes) == 1 else 'ies'}")
    return 0


def cli_add(ns) -> int:
    installer = Path(ns.installer).expanduser().resolve()
    if not installer.exists():
        print(f"Not found: {installer}")
        return 1
    carry = ns.portable = ns.portable or installer.is_dir()
    main = installer
    if carry:
        try:
            main = portable.look(installer).programs[0]
        except core.InstallError as e:
            print(e)
            return 1
    if ns.into:
        return cli_add_into(ns, installer)
    name = ns.name or core.guess_name(main)
    a = analyze.analyze(main)
    r = recipes.find(main.name, installer.name, name)
    app = core.App(id=core.make_id(name), name=name, scale=ns.scale,
                   dotnet=ns.dotnet or (r.dotnet if r else a.dotnet),
                   graphics=r.graphics if r else "dxvk",
                   **(r.app_settings() if r else {}))
    print(f"{a.kind}; uses: {', '.join(a.frameworks) or '-'}; .NET: {app.dotnet}")
    if r:
        print(f"Recognized: {r.name}")
        if r.warning:
            print(f"WARNING: {r.warning}")
        if r.installer and not carry and not r.is_full_installer(installer):
            print(f"TIP: the full installer works better: froccs get {r.id}")
    for w in a.warnings:
        print(f"WARNING: {w}")

    try:
        if r and not ns.regular_proton:
            try:
                r.prepare(app, _progress,
                          archive=Path(ns.proton_file).expanduser() if ns.proton_file else None)
            except proton.DownloadError as e:
                core.discard(app)
                print(f"Failed: {e}\n{r.proton['file']} can be downloaded in a browser too:\n"
                      f"  {r.proton['url']}\nThen add --proton-file FILE. "
                      "Or add --regular-proton to install without it.")
                return 1
        cands, failed = core.install(app, installer, _progress, portable=carry,
                                     **(r.install_options(installer) if r else {}))
    except Exception as e:
        core.discard(app)
        print(f"Failed: {e}")
        return 1
    if failed:
        print("Components that failed:", ", ".join(failed))
    if not cands:
        exe = input(f"No new program found. Path to the .exe (under {core.drive_c(app.prefix)}): ")
        exes = [Path(exe)]
    else:
        exes = _pick(cands, "Which ones go in the apps menu? (e.g. 1 or 1,3) [1]: ", "1") \
            or cands[:1]
    integration.finalize(app, exes)
    print(f"Added '{app.name}' to the apps menu (id: {app.id})")
    return 0


def cli_get(ns) -> int:
    have = [r for r in recipes.load_all() if r.installer]
    r = next((r for r in have if ns.program.lower() in (r.id, r.id.split("-")[-1])), None)
    if not r:
        print("Can be downloaded: " + (", ".join(r.id for r in have) or "nothing"))
        return 1
    shown = [-1]

    def progress(text, frac):
        pct = int(frac * 100)
        if pct >= shown[0] + 5:
            shown[0] = pct
            _progress(text.replace("\n", " "), frac)
    try:
        ns.installer = str(core.fetch_installer(r, progress))
    except proton.DownloadError as e:
        print(f"Failed: {e}\nIf you have the installer, or get it in a browser:\n"
              f"  {r.installer['url']}\nthen run: froccs add FILE")
        return 1
    except core.InstallError as e:
        print(f"Failed: {e}")
        return 1
    ns.name = ns.name or r.installer.get("name")
    ns.dotnet, ns.into, ns.portable = False, None, False
    code = cli_add(ns)
    if code == 0:
        core.forget_installer(Path(ns.installer))
    return code


def cli_ext(args: list[str]) -> int:
    try:
        if not args:
            for e in extensions.load_all():
                print(f"{e.id:20} {e.version:>8}  {e.name}")
        elif args[0] == "add" and len(args) == 2:
            e = extensions.install(Path(args[1]).expanduser())
            print(f"Added {e.name} {e.version}")
            for r in recipes.load_all():
                if r.folder == e.recipe_dir and r.installer:
                    print(f"Install the program with: froccs get {r.id}")
        elif args[0] == "remove" and len(args) == 2:
            if not extensions.get(args[1]):
                print(f"No extension '{args[1]}'. See: froccs ext")
                return 1
            extensions.remove(args[1])
            print("Removed")
        else:
            return extensions.command(args[0], args[1:])
    except extensions.ExtensionError as e:
        print(f"Failed: {e}")
        return 1
    return 0


def main() -> int:
    argv = sys.argv[1:]
    if not argv or (len(argv) == 1 and Path(argv[0]).suffix.lower()
                    in (".exe", ".msi", ".froccs", ".froccsext") and Path(argv[0]).exists()):
        from .gui import main as gui_main
        return gui_main([sys.argv[0], *argv])

    if argv[0] == "ext":                        # its arguments belong to the extension
        return cli_ext(argv[1:])

    p = argparse.ArgumentParser(prog="froccs")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("id")
    r.add_argument("--shortcut", type=int, default=-1)
    r.add_argument("files", nargs="*")
    sub.add_parser("list")
    sub.add_parser("refresh")
    sub.add_parser("migrate")
    sub.add_parser("doctor")
    a = sub.add_parser("add")
    a.add_argument("installer")
    a.add_argument("--name")
    a.add_argument("--scale", type=int, default=core.load_settings()["default_scale"])
    a.add_argument("--dotnet", action="store_true")
    a.add_argument("--into", metavar="ID", help="install into this app's environment")
    a.add_argument("--portable", action="store_true",
                   help="the .exe runs without installing (always so for a folder)")
    g = sub.add_parser("get")
    g.add_argument("program")
    g.add_argument("--name")
    g.add_argument("--scale", type=int, default=core.load_settings()["default_scale"])
    for cmd in (a, g):
        cmd.add_argument("--proton-file", metavar="FILE",
                       help="the recipe's own Proton build, if you downloaded it yourself")
        cmd.add_argument("--regular-proton", action="store_true",
                       help="use the newest GE-Proton instead of the recipe's own build")
    sub.add_parser("screens")
    sub.add_parser("patience")                  # started at launch, see patience.py
    for cmd in ("stop", "remove", "links", "keep-on-screen"):
        sub.add_parser(cmd).add_argument("id")
    s = sub.add_parser("scale")
    s.add_argument("id")
    s.add_argument("percent", type=int, nargs="?")
    sn = sub.add_parser("snapshot")
    sn.add_argument("id")
    sn.add_argument("label", nargs="?", default="Manual")
    ex = sub.add_parser("export")
    ex.add_argument("id")
    ex.add_argument("file")
    im = sub.add_parser("import")
    im.add_argument("file")
    u = sub.add_parser("url")
    u.add_argument("id")
    u.add_argument("link")
    ns = p.parse_args(argv)

    if ns.cmd == "add":
        return cli_add(ns)
    if ns.cmd == "get":
        return cli_get(ns)
    if ns.cmd == "list":
        for app in core.load_apps():
            print(f"{app.id:40} {app.scale:>4}%  {app.name}")
        return 0
    if ns.cmd == "migrate":
        from . import migrate
        try:
            for line in migrate.migrate():
                print(f"  {line}")
        except migrate.MigrationError as e:
            print(f"ERROR: {e}")
            return 1
        return 0
    if ns.cmd == "refresh":
        # After an update: rebuild menu entries etc. with the new code.
        # Installed programs (prefixes) are not touched.
        import shutil
        for old in ("general", "autodesk", "plc"):          # 0.2 per-type templates
            shutil.rmtree(core.TEMPLATE_DIR / old, ignore_errors=True)
        for app in core.load_apps():
            integration.register_protocols(app)
            integration.merge_detected_file_types(app)
            integration.write_desktop_files(app)
            core.upsert_app(app)
            fixed = ""
            if not core.is_running(app):
                from . import devices
                devices.apply_tray(app)             # hide Wine's tray window (0.3.2)
            from . import screens
            if not core.is_running(app) and not screens.is_applied(app):
                core.apply_scale(app)               # 0.3.0 and older missed a key
                fixed = f" (display scaling {app.scale} % re-applied)"
            print(f"  kept: {app.name}{fixed}")
        from . import devices
        for p in devices.clean_documents_clutter():
            print(f"  removed empty folder Wine left in Documents: {p}")
        return 0
    if ns.cmd == "screens":
        from . import placement
        mons = placement.monitors()
        if not mons:
            print("Couldn't read the screens (no X11/XWayland display).")
            return 1
        for m in mons:
            print(f"  {m.name:12} {m.width}x{m.height} at {m.x},{m.y}"
                  f"{'  (main screen)' if m.primary else ''}")
        return 0
    if ns.cmd == "patience":
        from . import patience
        return patience.watch()
    if ns.cmd == "keep-on-screen":
        from . import placement
        return placement.watch(ns.id)
    if ns.cmd == "doctor":
        icons = {health.OK: "✔", health.WARN: "!", health.BAD: "✘"}
        for c in health.run_checks():
            print(f" {icons[c.status]} {c.title}: {c.detail}")
            if c.fix:
                print(f"     fix: {c.fix}")
        return 0
    if ns.cmd == "import":
        app = backup.import_app(Path(ns.file).expanduser(), lambda t, f: print(t))
        print(f"Imported '{app.name}' (id: {app.id})")
        return 0

    app = core.get_app(ns.id)
    if not app:
        print(f"No app with id '{ns.id}'. See: froccs list")
        return 1
    if ns.cmd == "run":
        core.launch_shortcut(app, ns.shortcut, ns.files)      # does not return
    elif ns.cmd == "url":
        try:
            integration.launch_url(app, ns.link)                # does not return
        except core.InstallError as e:
            print(e)
            subprocess.run(["notify-send", "Fröccs", str(e)])
            return 1
    elif ns.cmd == "links":
        integration.rescan(app)
        core.upsert_app(app)
        print(f"{app.name} handles: {', '.join(app.protocols) or 'no web links'}")
        print(f"File types: {', '.join('.' + f['ext'] for f in app.file_types) or '-'}")
        for scheme, cmd in integration.find_protocols(app.prefix).items():
            exe = integration.win_to_linux(app.prefix, integration.split_command(cmd, "x")[0])
            linux = subprocess.run(["xdg-mime", "query", "default", f"x-scheme-handler/{scheme}"],
                                   capture_output=True, text=True).stdout.strip()
            ok = linux == integration._protocol_desktop(app, scheme).name and exe.exists()
            print(f"\n  {scheme}:")
            print(f"    Windows handler : {exe}")
            print(f"    exists          : {'yes' if exe.exists() else 'NO'}")
            print(f"    Linux sends to  : {linux or 'NOTHING (not registered)'}")
            print(f"    status          : {'OK' if ok else 'PROBLEM'}")
    elif ns.cmd == "scale":
        if ns.percent:
            app.scale = ns.percent
            core.upsert_app(app)
            core.apply_scale(app)
        from . import screens
        print(f"{app.name}: Fröccs setting {app.scale} %"
              f"{' (follows the screen)' if app.scale_auto else ''}")
        print(f"  Windows needs {screens.windows_percent(app)} % for that on this desktop")
        for where, pct in core.read_scale(app).items():
            print(f"  {where:30} {str(pct) + ' %' if pct else 'not set'}")
        if core.is_running(app):
            print("  (the program is running: the files update when it closes)")
    elif ns.cmd == "stop":
        print(f"Stopped {core.kill_prefix(app.prefix)} process(es)")
    elif ns.cmd == "snapshot":
        backup.create_snapshot(app, ns.label)
        print("Restore point created")
    elif ns.cmd == "export":
        backup.export_app(app, Path(ns.file).expanduser(), lambda t, f: print(t))
    elif ns.cmd == "remove":
        integration.remove_app(app)
        print(f"Removed {app.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
