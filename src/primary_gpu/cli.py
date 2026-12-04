"""primary-gpu: choose which GPU GNOME uses as its primary GPU."""

import argparse
import json
import os
import sys
from typing import Callable

from . import system
from .gpus import Gpu
from .paths import Paths
from .rule import render_rule
from .status import Status, load


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="primary-gpu",
        description="Choose which GPU GNOME uses as its primary GPU. Changes apply at the next login.",
    )
    sub = parser.add_subparsers(dest="command")

    for name, help_text in (("list", "list GPUs by index"),
                            ("status", "show the GPU in use now and after the next login")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--json", action="store_true", help="machine-readable output")

    p = sub.add_parser("set", help="select the primary GPU by its index from 'list'")
    p.add_argument("index", help="GPU index from 'primary-gpu list'")
    choice = p.add_mutually_exclusive_group()
    choice.add_argument("--logout", dest="logout", action="store_const", const=True,
                        help="log out right away to apply")
    choice.add_argument("--no-logout", dest="logout", action="store_const", const=False,
                        help="don't log out and don't ask")
    return parser


def _to_json(s: Status) -> str:
    def gpu(g: Gpu) -> dict:
        return {"index": g.index, "pci": g.pci, "card": g.card, "driver": g.driver,
                "model": g.model, "role": g.role, "label": g.label(),
                "boot_vga": g.boot_vga, "outputs": list(g.outputs)}

    return json.dumps({
        "gpus": [gpu(g) for g in s.gpus],
        "active": s.active.index if s.active else None,
        "configured": s.configured.index if s.configured else None,
        "pending": s.pending,
        "warnings": s.warnings,
    }, indent=2, ensure_ascii=False)


def _warn(s: Status) -> None:
    for w in s.warnings:
        print(f"warning: {w}", file=sys.stderr)


def _list(s: Status) -> int:
    if not s.gpus:
        print("No GPUs found.")
    for g in s.gpus:
        line = f"{'*' if g == s.configured else ' '} {g.label()}"
        if g.outputs:
            line += f"   {', '.join(g.outputs)}"
        if g == s.active:
            line += "   [active]"
        print(line)
    _warn(s)
    return 0


def _status(s: Status) -> int:
    print(f"Active now:    {s.active.label() if s.active else 'unknown'}")
    after = s.configured.label() if s.configured else "unknown"
    print(f"After login:   {after}{'   (log out to apply)' if s.pending else ''}")
    _warn(s)
    return 0


def _set(s: Status, args, paths: Paths, runner: system.Runner,
         stdin_isatty: bool, ask: Callable[[str], str]) -> int:
    n = len(s.gpus)
    if n == 1:
        print(f"Only one GPU ({s.gpus[0].label()}); nothing to switch.")
        return 0
    try:
        target = s.gpus[int(args.index) - 1] if 1 <= int(args.index) <= n else None
    except ValueError:
        target = None
    if target is None:
        print(f"error: unknown GPU index {args.index!r}; choose 1-{n} (see 'primary-gpu list')",
              file=sys.stderr)
        return 1
    if target == s.configured:
        print(f"Already selected: {target.label()}")
        return 0

    # Keep the GPU that was in use when this session started, even across several switches.
    rule = s.rule
    if rule and s.start is not None and rule.mtime >= s.start and rule.active_at_login:
        active_at_login = rule.active_at_login
    else:
        active_at_login = s.configured.pci

    if not system.install_rule(render_rule(target.pci, active_at_login), paths.rule, runner):
        print("error: could not install the rule (sudo failed or was cancelled)", file=sys.stderr)
        return 2
    print(f"Selected: {target.label()}")

    if target == s.active:
        print("This GPU is already in use; no logout needed.")
        return 0
    if s.active is None:
        print("Takes effect at your next GNOME login.")
        return 0

    if args.logout is None:
        wants_logout = stdin_isatty and ask("Log out now to apply? [y/N] ").strip().lower() in ("y", "yes")
    else:
        wants_logout = args.logout
    if not wants_logout:
        print("Log out and back in to apply.")
    elif not system.logout(runner):
        print("error: could not log out; log out manually to apply.", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None, *, paths: Paths = Paths(), uid: int | None = None,
         runner: system.Runner = system.run, stdin_isatty: bool | None = None,
         ask: Callable[[str], str] = input) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return 1

    s = load(paths, os.getuid() if uid is None else uid)
    if args.command in ("list", "status") and args.json:
        print(_to_json(s))
        _warn(s)
        return 0
    if args.command == "list":
        return _list(s)
    if args.command == "status":
        return _status(s)
    return _set(s, args, paths, runner,
                sys.stdin.isatty() if stdin_isatty is None else stdin_isatty, ask)


if __name__ == "__main__":
    sys.exit(main())
