"""Which GPU GNOME is using now, and which it will use after the next login.

mutter picks its primary GPU at login, so the rule file alone can't say what is
active: if the file changed after gnome-shell started, the GPU recorded in its
`active-at-login` line is the one in use.
"""

import os
from dataclasses import dataclass, field, replace

from .gpus import Gpu, discover
from .paths import Paths
from .rule import Rule, read_rule


@dataclass(frozen=True)
class Status:
    gpus: list[Gpu]
    active: Gpu | None
    configured: Gpu | None
    pending: bool
    rule: Rule | None
    start: float | None
    warnings: list[str] = field(default_factory=list)
    rule_broken: bool = False  # a rule file exists but couldn't be parsed

    @property
    def rule_needs_rewrite(self) -> bool:
        """The rule file is unparseable or names a GPU that isn't present."""
        return self.rule_broken or (
            self.rule is not None and self.rule.pci not in {g.pci for g in self.gpus})


def _boot_time(paths: Paths) -> float | None:
    try:
        for line in (paths.proc / "stat").read_text().splitlines():
            if line.startswith("btime "):
                return float(line.split()[1])
    except OSError:
        pass
    return None


def _uid(proc_dir) -> int | None:
    for line in (proc_dir / "status").read_text().splitlines():
        if line.startswith("Uid:"):
            return int(line.split()[1])
    return None


def session_start(paths: Paths, uid: int) -> float | None:
    """Earliest start time (epoch seconds) of a gnome-shell process owned by uid."""
    btime = _boot_time(paths)
    if btime is None:
        return None
    ticks_per_sec = os.sysconf("SC_CLK_TCK")
    starts = []
    for proc_dir in paths.proc.iterdir():
        if not proc_dir.name.isdigit():
            continue
        try:
            if (proc_dir / "comm").read_text().strip() != "gnome-shell" or _uid(proc_dir) != uid:
                continue
            stat = (proc_dir / "stat").read_text()
        except OSError:
            continue  # process exited or isn't readable
        # Fields after the "(comm)" part; starttime is field 22 overall, index 19 here.
        start_ticks = int(stat.rsplit(")", 1)[1].split()[19])
        starts.append(btime + start_ticks / ticks_per_sec)
    return min(starts) if starts else None


def resolve(gpus: list[Gpu], rule: Rule | None, start: float | None) -> Status:
    by_pci = {g.pci: g for g in gpus}
    default = next((g for g in gpus if g.boot_vga), gpus[0] if gpus else None)
    warnings = []

    if rule is None:
        configured = default
    elif rule.pci in by_pci:
        configured = by_pci[rule.pci]
    else:
        configured = default
        warnings.append(f"rule names {rule.pci}, which is not present; GNOME will use the default GPU")

    if start is None:
        active = None
    elif rule is None or rule.mtime < start:
        active = configured
    else:
        active = by_pci.get(rule.active_at_login) if rule.active_at_login else None

    pending = active is not None and active != configured
    return Status(gpus, active, configured, pending, rule, start, warnings)


def load(paths: Paths, uid: int) -> Status:
    gpus, start = discover(paths), session_start(paths, uid)
    try:
        return resolve(gpus, read_rule(paths.rule), start)
    except ValueError as e:
        s = resolve(gpus, None, start)
        return replace(s, rule_broken=True, warnings=s.warnings + [f"{e}; 'set' will rewrite it"])
