"""primary-gpu: choose which GPU GNOME uses as its primary GPU."""

import argparse
import json
import os
import sys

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
    p.add_argument("--pkexec", action="store_true",
                   help="ask for the password with GNOME's dialog (pkexec) instead of sudo")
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
        "rule_needs_rewrite": s.rule_needs_rewrite,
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


def _set(s: Status, args, paths: Paths, runner: system.Runner) -> int:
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
    rule_matches = not s.rule_broken and (s.rule is None or s.rule.pci == target.pci)
    if target == s.configured and rule_matches:
        print(f"Already selected: {target.label()}")
        return 0

    # Keep the GPU that was in use when this session started, even across several switches.
    # If the rule changed this session and doesn't say, it stays unknown rather than guessed.
    rule = s.rule
    if rule and s.start is not None and rule.mtime >= s.start:
        active_at_login = rule.active_at_login or "unknown"
    else:
        active_at_login = (s.active or s.configured).pci

    elevate = ("pkexec",) if args.pkexec else ("sudo",)
    try:
        failed = system.install_rule(render_rule(target.pci, active_at_login), paths.rule,
                                     runner, elevate)
    except KeyboardInterrupt:
        failed = "cancelled"
        print(file=sys.stderr)  # end the interrupted password prompt line
    if failed == "cancelled":
        print("error: cancelled", file=sys.stderr)
        return 3
    if failed == "install":
        print("error: could not install the rule (authentication failed or not allowed)",
              file=sys.stderr)
        return 2
    if failed:
        print(f"error: rule installed but udev {failed} failed; run as root: "
              "udevadm control --reload && udevadm trigger --subsystem-match=drm",
              file=sys.stderr)
        return 2
    print(f"Selected: {target.label()}")

    if target == s.active:
        print("This GPU is already in use; no logout needed.")
        return 0
    if s.start is None:
        print("Takes effect at your next GNOME login.")
    else:
        print("Log out and back in to apply.")
    return 0


def main(argv: list[str] | None = None, *, paths: Paths = Paths(), uid: int | None = None,
         runner: system.Runner = system.run) -> int:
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
    return _set(s, args, paths, runner)


if __name__ == "__main__":
    sys.exit(main())
