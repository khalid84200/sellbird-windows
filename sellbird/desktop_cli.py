"""Desktop commands: `sellbird autostart install|uninstall|status`.

The login item starts the tray (`sellbird tray`) when the user logs in. The
logic lives in sellbird.desktop.login_item; this only parses and prints.
Exceptions print their message and exit 1, with no traceback.
"""

import subprocess
import sys

from sellbird.native_language import native_language


def _tr(english: str, french: str) -> str:
    return french if native_language() == "fr" else english


_AUTOSTART_FR = {
    "Already starts at login.": "Le démarrage à l’ouverture de session est déjà activé.",
    "Sellbird starts at login, and is starting now.": "Sellbird démarre maintenant et se lancera à l’ouverture de session.",
    "Sellbird starts at login.": "Sellbird se lancera à l’ouverture de session.",
    "Start at login is off.": "Le démarrage à l’ouverture de session est désactivé.",
    "Start at login was already off.": "Le démarrage à l’ouverture de session était déjà désactivé.",
}


def register_desktop_commands(subparsers) -> None:
    sub = subparsers.add_parser("autostart", help=_tr("Start the Sellbird tray when you log in",
                                                     "Démarrer Sellbird à l’ouverture de session"))
    sub.add_argument("autostart_action", choices=["install", "uninstall", "status"])
    sub.add_argument("--port", type=int, default=None,
                     help=_tr("Dashboard port the tray uses (default: the tray's own default)",
                              "Port du tableau de bord utilisé par l’icône Sellbird"))
    sub.set_defaults(func=cmd_autostart)


def cmd_autostart(args, *, platform=None, runner=subprocess.run, env=None, home=None):
    from sellbird.desktop import login_item as li

    common = dict(platform=platform, runner=runner, env=env, home=home)
    try:
        if args.autostart_action in ("install", "uninstall"):
            result = li.install(port=args.port, **common) if args.autostart_action == "install" else li.uninstall(**common)
            print("  " + _tr(result.message, _AUTOSTART_FR.get(result.message, result.message)))
        else:
            state = li.status(**common)
            if not state["installed"]:
                print("  " + _tr("Start at login is off.", _AUTOSTART_FR["Start at login is off."]))
            elif state["ours"]:
                print("  " + _tr(f"Start at login is on ({state['path']}).",
                                 f"Le démarrage à l’ouverture de session est activé ({state['path']})."))
            else:
                print("  " + _tr(f"Start at login is off. {state['path']} exists but wasn't created by Sellbird.",
                                 f"Le démarrage à l’ouverture de session est désactivé. Sellbird n’a pas créé {state['path']}."))
    except (li.UnsupportedPlatform, li.ForeignLoginItem, li.LoginItemFailed) as e:
        print(f"  {e}", file=sys.stderr)
        sys.exit(1)


# ── `sellbird tray` ──

def register(subparsers) -> None:
    sub = subparsers.add_parser("tray", help=_tr("Menu-bar icon: start, stop and open Lodége Prospection",
                                                "Icône pour démarrer, arrêter et ouvrir Lodége Prospection"))
    sub.add_argument("--status", action="store_true",
                     help=_tr("Print whether it's running and the next setup step, then exit",
                              "Afficher l’état et la prochaine étape de configuration, puis quitter"))
    sub.add_argument("--port", type=int, default=None,
                     help=_tr("Dashboard port (default: the last one given, else 5555)",
                              "Port du tableau de bord (dernier port utilisé ou 5555)"))
    sub.set_defaults(func=cmd_tray)


def cmd_tray(args, *, data_dir=None, transport=None, autostart=None):
    """Show the tray icon, or with --status print two lines. Neither prints
    a URL or a token. No tray on this platform: one stderr line, exit 0 (the
    login item relaunches only after a failure)."""
    import logging
    from pathlib import Path

    from sellbird.desktop import tray
    from sellbird.paths import PROJECT_ROOT

    data_dir = Path(data_dir) if data_dir is not None else PROJECT_ROOT / "data"
    if args.port is not None and not 1 <= args.port <= 65535:
        print("  " + _tr(f"Invalid port: {args.port}. Must be 1-65535.",
                         f"Port non valide : {args.port}. Saisissez un nombre de 1 à 65535."), file=sys.stderr)
        sys.exit(2)
    port = tray.resolve_port(data_dir, args.port)
    if args.status:
        status = tray.TrayController(data_dir, port=port, transport=transport).status()
        language = native_language()
        print("  " + _tr("Lodége Prospection: ", "Lodége Prospection : ") + tray.state_label(status, language))
        if status.error:
            print(f"  {tray.status_error(status.error, language)}")
        elif status.dashboard != "running":
            print("  " + _tr("Start it with `sellbird tray` or `sellbird dashboard`.",
                             "Démarrez-le avec `sellbird tray` ou `sellbird dashboard`."))
        elif status.sending_paused:
            print("  " + _tr(f"Sending is paused: {status.sending_paused}",
                             f"Les envois sont suspendus : {status.sending_paused}"))
        return
    if args.port is not None:
        tray.remember_port(data_dir, args.port)
    from sellbird.logsafety import RedactSecrets
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s: %(message)s"))
    handler.addFilter(RedactSecrets())
    tray_logger = logging.getLogger("sellbird.tray")
    tray_logger.addHandler(handler)
    tray_logger.setLevel(logging.INFO)
    try:
        tray.run_tray(data_dir, port=port,
                      controller=tray.TrayController(data_dir, port=port, transport=transport),
                      autostart=autostart)
    except tray.TrayUnavailable as e:
        print(f"  {e}", file=sys.stderr)
    finally:
        tray_logger.removeHandler(handler)
