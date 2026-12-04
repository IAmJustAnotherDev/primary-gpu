# primary-gpu CLI Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A `primary-gpu` command that lists GPUs by index, selects GNOME's primary GPU via a udev rule, and reports the GPU active now vs. after the next login.

**Architecture:** Small stdlib-only Python package. Pure functions read an injectable filesystem (`Paths`): sysfs + udev db → `Gpu` list; rule file → `Rule`; `/proc` → session start; `resolve()` combines them into a `Status`. The CLI renders `Status` as text or JSON. Only `system.py` touches `sudo`/`udevadm`/`gnome-session-quit`, through an injectable runner.

**Tech Stack:** Python ≥3.11 (stdlib only), pytest (tests, via `requirements.txt` in `.venv`).

**Spec:** `docs/superpowers/specs/2026-12-04-primary-gpu-cli-design.md`

> **Revised 2026-12-04 (after Task 7):** the logout helper was dropped at the user's request. `set` takes no `--logout`/`--no-logout` flags, never prompts and never runs `gnome-session-quit`; it prints "Log out and back in to apply." Steps below that mention logout are superseded.

## Global Constraints

- Runtime: Python standard library only. `requirements.txt` lists test deps only (`pytest`).
- Venv at `.venv/` (git-ignored). All commands below assume `source .venv/bin/activate`.
- Package `primary_gpu` under `src/`; console script `primary-gpu = primary_gpu.cli:main`.
- GPUs addressed **only** by 1-based index, ordered by PCI address. No aliases.
- Display format, everywhere: `<index>  <model> · <role>`.
- Roles: `discrete` (udev tag `switcheroo-discrete-gpu`), `virtual` (drivers `virtio_gpu`, `qxl`, `bochs`, `vmwgfx`, `cirrus`), else `integrated`.
- Rule file: `/etc/udev/rules.d/61-primary-gpu.rules`, matching `KERNELS=="<pci>"`, tag `mutter-device-preferred-primary`, with `# active-at-login: <pci>` header.
- Only the file install + `udevadm` calls run elevated (`sudo`); logout runs as the user.
- Exit codes: 0 ok, 1 bad usage / unknown index, 2 privileged step failed or cancelled.
- Tests never need root and never call real `sudo` or logout.

## Review Focus

1. **Switch twice in one session** (`set 2` then `set 1` before logout): status must show no pending change, and `set 1` must say no logout is needed. → test in Task 6.
2. **Rule names a PCI address that no longer exists** (card removed, file copied from elsewhere): `list`/`status` must warn and fall back to the boot_vga GPU as "after login", not crash. → test in Task 4.
3. **Not in a GNOME session** (SSH, TTY, cron): no `gnome-shell` for this uid → active is unknown (`null` in JSON, `unknown` in text), and `set` must not offer logout. → tests in Task 4 and Task 6.
4. **`sudo` cancelled or wrong password**: exit 2, no logout prompt, nothing claims success. → test in Task 6.
5. **Non-numeric or out-of-range index** (`set nvidia`, `set 0`, `set 9`): exit 1 with a message listing valid indexes. → test in Task 6.

---

## File Structure

| File | Responsibility |
|---|---|
| `pyproject.toml`, `requirements.txt`, `.gitignore` | packaging, test deps, ignores |
| `src/primary_gpu/paths.py` | `Paths` dataclass: every filesystem location, overridable in tests |
| `src/primary_gpu/pciids.py` | parse `pci.ids`, produce short model names |
| `src/primary_gpu/gpus.py` | `Gpu` dataclass, `discover()` from sysfs + udev db |
| `src/primary_gpu/rule.py` | `Rule` dataclass, `read_rule()`, `render_rule()` |
| `src/primary_gpu/status.py` | `session_start()`, `Status`, `resolve()` |
| `src/primary_gpu/system.py` | `install_rule()`, `logout()` — the only subprocess calls |
| `src/primary_gpu/cli.py` | argparse, text/JSON rendering, `set` flow |
| `tests/conftest.py` | `fake_system` fixture building a fake sysfs/udev/proc tree |
| `tests/test_*.py` | one per module |
| `README.md` | install + usage |

---

### Task 1: Scaffold, `Paths`, and model names from pci.ids

**Files:**
- Create: `pyproject.toml`, `requirements.txt`, `.gitignore`, `src/primary_gpu/__init__.py`, `src/primary_gpu/paths.py`, `src/primary_gpu/pciids.py`
- Test: `tests/test_pciids.py`

**Interfaces:**
- Produces:
  - `paths.Paths` (frozen dataclass) with fields and defaults: `sysfs=Path("/sys")`, `udev_data=Path("/run/udev/data")`, `pci_ids=Path("/usr/share/hwdata/pci.ids")`, `proc=Path("/proc")`, `rule=Path("/etc/udev/rules.d/61-primary-gpu.rules")`.
  - `pciids.model_name(pci_ids: Path, vendor_id: str, device_id: str) -> str` — ids are 4 lowercase hex digits without `0x`.

- [ ] **Step 1: Scaffold.** `pyproject.toml` (setuptools, `src` layout, `requires-python = ">=3.11"`, script `primary-gpu = primary_gpu.cli:main`, `[tool.pytest.ini_options] testpaths = ["tests"]`); `requirements.txt` containing `pytest` and `-e .`; `.gitignore` with `.venv/`, `__pycache__/`, `*.egg-info/`. Then:

```bash
python3 -m venv .venv && source .venv/bin/activate && pip install -r requirements.txt
```
Expected: installs without error (`cli.py` doesn't exist yet; the entry point is only resolved when run).

- [ ] **Step 2: Write the failing tests** in `tests/test_pciids.py`, using a small `pci.ids` written to `tmp_path`:

```
10de  NVIDIA Corporation
	25b9  GA107GLM [RTX A1000 Laptop GPU]
		17aa 2317  some subsystem
8086  Intel Corporation
	a7a0  Raptor Lake-P [Iris Xe Graphics]
1af4  Red Hat, Inc.
	1050  Virtio 1.0 GPU
```

```python
def test_bracket_text_with_short_vendor(ids):
    assert model_name(ids, "10de", "25b9") == "NVIDIA RTX A1000 Laptop GPU"
    assert model_name(ids, "8086", "a7a0") == "Intel Iris Xe Graphics"

def test_no_brackets_uses_device_name_and_full_vendor(ids):
    assert model_name(ids, "1af4", "1050") == "Red Hat, Inc. Virtio 1.0 GPU"

def test_unknown_device_falls_back_to_ids(ids):
    assert model_name(ids, "10de", "ffff") == "NVIDIA 10de:ffff"
    assert model_name(ids, "abcd", "0001") == "abcd:0001"

def test_missing_database_falls_back_to_ids(tmp_path):
    assert model_name(tmp_path / "nope", "10de", "25b9") == "10de:25b9"

def test_comments_and_subsystem_lines_ignored(ids):
    # subsystem line under 25b9 must not be mistaken for a device
    assert model_name(ids, "10de", "17aa") == "NVIDIA 10de:17aa"
```

- [ ] **Step 3: Run** `pytest tests/test_pciids.py -v` — Expected: FAIL (ImportError).

- [ ] **Step 4: Implement `Paths` and `model_name`.** Short vendor map `{"10de": "NVIDIA", "8086": "Intel", "1002": "AMD"}`; other vendors use the database name. Parse line-by-line: no-indent line = vendor, one tab = device, two tabs = subsystem (skip), `#` = comment. Stop scanning once past the wanted vendor's block. Device text: content of the last `[...]` if present, else the whole device name. Read with `encoding="utf-8", errors="replace"`.

- [ ] **Step 5: Run** `pytest -v` — Expected: PASS.

- [ ] **Step 6: Commit** `git add -A && git commit -m "feat: project scaffold and pci.ids model names"`

---

### Task 2: GPU discovery

**Files:**
- Create: `src/primary_gpu/gpus.py`, `tests/conftest.py`
- Test: `tests/test_gpus.py`

**Interfaces:**
- Consumes: `Paths`, `model_name()` (Task 1).
- Produces:
  - `gpus.Gpu` (frozen dataclass): `index: int`, `pci: str` (e.g. `"0000:01:00.0"`), `card: str` (`"card0"`), `driver: str`, `model: str`, `role: str`, `boot_vga: bool`, `outputs: tuple[str, ...]` (connected connector names, e.g. `("eDP-1",)`), and method `label() -> str` returning `f"{index}  {model} · {role}"`.
  - `gpus.discover(paths: Paths) -> list[Gpu]` — sorted by `pci`, `index` from 1.
  - `tests/conftest.py`: fixture `fake_system(tmp_path)` returning an object with `.paths: Paths` and `.add_card(n: int, pci: str, driver: str, vendor: str, device: str, *, boot_vga=False, outputs: dict[str, str] = {}, discrete=False)` (outputs maps connector name → `"connected"`/`"disconnected"`). It also writes the Task 1 sample `pci.ids`.

Real sysfs layout the fixture must mirror (checked on this machine):
- `class/drm/cardN/device` → symlink to the PCI device dir whose basename is the PCI address; it holds `vendor` (`0x10de\n`), `device`, `boot_vga` (`1`/`0`), and `driver` → symlink whose basename is the driver name.
- `class/drm/cardN/dev` = `226:N\n`; udev db at `<udev_data>/c226:N` with lines like `G:switcheroo-discrete-gpu`.
- connectors: `class/drm/cardN-<NAME>/status` = `connected\n`. Ignore `renderD*` and `cardN-*` when listing cards.

- [ ] **Step 1: Write the failing tests** in `tests/test_gpus.py`:

```python
def test_laptop_intel_plus_nvidia(fake_system):
    fake_system.add_card(0, "0000:01:00.0", "nvidia", "10de", "25b9",
                         outputs={"HDMI-A-1": "connected", "DP-1": "disconnected"}, discrete=True)
    fake_system.add_card(1, "0000:00:02.0", "i915", "8086", "a7a0",
                         boot_vga=True, outputs={"eDP-1": "connected"})
    gpus = discover(fake_system.paths)
    assert [(g.index, g.pci, g.card, g.role) for g in gpus] == [
        (1, "0000:00:02.0", "card1", "integrated"),
        (2, "0000:01:00.0", "card0", "discrete"),
    ]
    assert gpus[0].boot_vga and not gpus[1].boot_vga
    assert gpus[1].outputs == ("HDMI-A-1",)
    assert gpus[1].label() == "2  NVIDIA RTX A1000 Laptop GPU · discrete"

def test_two_identical_discrete_cards_get_distinct_indexes(fake_system):
    fake_system.add_card(0, "0000:06:00.0", "nvidia", "10de", "25b9", discrete=True)
    fake_system.add_card(1, "0000:05:00.0", "nvidia", "10de", "25b9", discrete=True)
    assert [(g.index, g.pci) for g in discover(fake_system.paths)] == [
        (1, "0000:05:00.0"), (2, "0000:06:00.0")]

def test_virtual_display_role(fake_system):
    fake_system.add_card(0, "0000:00:01.0", "virtio_gpu", "1af4", "1050", boot_vga=True)
    assert discover(fake_system.paths)[0].role == "virtual"

def test_single_gpu(fake_system):
    fake_system.add_card(0, "0000:00:02.0", "i915", "8086", "a7a0", boot_vga=True)
    assert len(discover(fake_system.paths)) == 1

def test_missing_udev_db_means_not_discrete(fake_system):
    fake_system.add_card(0, "0000:01:00.0", "amdgpu", "1002", "73ff")  # no udev file written
    (fake_system.paths.udev_data / "c226:0").unlink(missing_ok=True)
    assert discover(fake_system.paths)[0].role == "integrated"

def test_no_drm_cards(fake_system):
    assert discover(fake_system.paths) == []
```

- [ ] **Step 2: Run** `pytest tests/test_gpus.py -v` — Expected: FAIL (ImportError).

- [ ] **Step 3: Implement `tests/conftest.py` fixture and `gpus.py`** per the interfaces above. Card dirs match regex `^card\d+$`. Missing `boot_vga`/`driver` files are tolerated (`False` / `"unknown"`).

- [ ] **Step 4: Run** `pytest -v` — Expected: PASS.

- [ ] **Step 5: Commit** `git commit -am "feat: discover GPUs from sysfs and udev db"` (add new files first).

---

### Task 3: Rule file read/render

**Files:**
- Create: `src/primary_gpu/rule.py`
- Test: `tests/test_rule.py`

**Interfaces:**
- Produces:
  - `rule.TAG = "mutter-device-preferred-primary"`
  - `rule.Rule` (frozen dataclass): `pci: str`, `active_at_login: str | None`, `mtime: float`.
  - `rule.render_rule(pci: str, active_at_login: str) -> str`
  - `rule.read_rule(path: Path) -> Rule | None` — `None` if the file is missing or has no rule line with our tag.

- [ ] **Step 1: Write the failing tests:**

```python
def test_render_exact_text():
    assert render_rule("0000:01:00.0", "0000:00:02.0") == (
        "# Managed by primary-gpu. Do not edit by hand.\n"
        "# active-at-login: 0000:00:02.0\n"
        'SUBSYSTEM=="drm", KERNEL=="card*", KERNELS=="0000:01:00.0", '
        'TAG+="mutter-device-preferred-primary"\n')

def test_round_trip(tmp_path):
    p = tmp_path / "61-primary-gpu.rules"
    p.write_text(render_rule("0000:01:00.0", "0000:00:02.0"))
    r = read_rule(p)
    assert (r.pci, r.active_at_login) == ("0000:01:00.0", "0000:00:02.0")
    assert r.mtime == p.stat().st_mtime

def test_missing_file(tmp_path):
    assert read_rule(tmp_path / "nope.rules") is None

def test_file_without_our_rule(tmp_path):
    p = tmp_path / "x.rules"; p.write_text("# empty\n")
    assert read_rule(p) is None

def test_missing_active_at_login_header(tmp_path):
    p = tmp_path / "x.rules"
    p.write_text('SUBSYSTEM=="drm", KERNELS=="0000:01:00.0", TAG+="mutter-device-preferred-primary"\n')
    assert read_rule(p).active_at_login is None
```

- [ ] **Step 2: Run** `pytest tests/test_rule.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** with two regexes: `^# active-at-login:\s*(\S+)` and `KERNELS=="([^"]+)".*TAG\+="mutter-device-preferred-primary"`.
- [ ] **Step 4: Run** `pytest -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: read and render the udev rule"`

---

### Task 4: Session start and status resolution

**Files:**
- Create: `src/primary_gpu/status.py`
- Modify: `tests/conftest.py` (add `fake_system.add_process(...)` and `fake_system.set_btime(...)`)
- Test: `tests/test_status.py`

**Interfaces:**
- Consumes: `Paths`, `Gpu`, `discover()`, `Rule`, `read_rule()`.
- Produces:
  - `status.session_start(paths: Paths, uid: int) -> float | None` — earliest start time (epoch seconds) among processes with `comm == "gnome-shell"` owned by `uid`; `None` if none.
  - `status.Status` (frozen dataclass): `gpus: list[Gpu]`, `active: Gpu | None`, `configured: Gpu | None`, `pending: bool`, `rule: Rule | None`, `start: float | None` (session start passed to `resolve`), `warnings: list[str]`.
  - `status.resolve(gpus: list[Gpu], rule: Rule | None, start: float | None) -> Status` (pure).
  - `status.load(paths: Paths, uid: int) -> Status` = `resolve(discover(paths), read_rule(paths.rule), session_start(paths, uid))`.
  - conftest: `add_process(pid: int, comm: str, uid: int, start_ticks: int)` writes `<proc>/<pid>/comm`, `status` (with a `Uid:\t<uid>\t<uid>\t<uid>\t<uid>` line), `stat` (field 22 = `start_ticks`; put a space and parens in the comm field of `stat`, e.g. `(gnome shell)`, to force parsing after the last `)`); `set_btime(epoch: int)` writes `<proc>/stat` with a `btime` line.

`session_start` = `btime + start_ticks / os.sysconf("SC_CLK_TCK")`.

`resolve` rules (from the spec):
- `default` = the `boot_vga` GPU, else index 1, else `None` (no GPUs).
- `configured` = GPU whose `pci == rule.pci`; if no rule → `default`; if the rule's PCI isn't present → `default` plus warning `"rule names {pci}, which is not present; GNOME will use the default GPU"`.
- `active`: `start is None` → `None`; no rule or `rule.mtime < start` → `configured`; else → GPU matching `rule.active_at_login` (`None` if missing/not present).
- `pending = active is not None and active != configured`.

- [ ] **Step 1: Write the failing tests** (`G1` integrated boot_vga at `0000:00:02.0`, `G2` discrete at `0000:01:00.0`, built directly as `Gpu(...)`):

```python
def test_no_rule_active_is_boot_gpu():
    s = resolve([G1, G2], None, start=1000.0)
    assert (s.active, s.configured, s.pending) == (G1, G1, False)

def test_rule_older_than_session_is_active():
    s = resolve([G1, G2], Rule(G2.pci, G1.pci, mtime=900.0), start=1000.0)
    assert (s.active, s.configured, s.pending) == (G2, G2, False)

def test_rule_changed_this_session_is_pending():
    s = resolve([G1, G2], Rule(G2.pci, G1.pci, mtime=1100.0), start=1000.0)
    assert (s.active, s.configured, s.pending) == (G1, G2, True)

def test_switched_back_in_same_session_not_pending():
    s = resolve([G1, G2], Rule(G1.pci, G1.pci, mtime=1200.0), start=1000.0)
    assert (s.active, s.configured, s.pending) == (G1, G1, False)

def test_no_session_active_unknown():
    s = resolve([G1, G2], Rule(G2.pci, G1.pci, mtime=900.0), start=None)
    assert (s.active, s.configured, s.pending) == (None, G2, False)

def test_stale_rule_warns_and_falls_back():
    s = resolve([G1, G2], Rule("0000:09:00.0", G1.pci, mtime=900.0), start=1000.0)
    assert s.configured == G1 and len(s.warnings) == 1 and "0000:09:00.0" in s.warnings[0]

def test_no_gpus():
    s = resolve([], None, start=1000.0)
    assert (s.active, s.configured, s.pending) == (None, None, False)

def test_session_start_picks_users_gnome_shell(fake_system):
    fake_system.set_btime(1_000_000)
    tck = os.sysconf("SC_CLK_TCK")
    fake_system.add_process(100, "gnome-shell", uid=42, start_ticks=10 * tck)   # gdm greeter
    fake_system.add_process(200, "gnome-shell", uid=1000, start_ticks=50 * tck)
    fake_system.add_process(300, "bash", uid=1000, start_ticks=5 * tck)
    assert session_start(fake_system.paths, 1000) == 1_000_050.0

def test_session_start_none_without_gnome_shell(fake_system):
    fake_system.set_btime(1_000_000)
    assert session_start(fake_system.paths, 1000) is None
```

- [ ] **Step 2: Run** `pytest tests/test_status.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement** `session_start`, `Status`, `resolve`, `load`, and the conftest helpers. Skip `/proc` entries that vanish or aren't readable (`OSError`).
- [ ] **Step 4: Run** `pytest -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: resolve active vs next-login GPU"`

---

### Task 5: Privileged install and logout

**Files:**
- Create: `src/primary_gpu/system.py`
- Test: `tests/test_system.py`

**Interfaces:**
- Produces:
  - `system.Runner = Callable[[list[str]], int]` (returns exit code); `system.run(cmd) -> int` default using `subprocess.run(cmd).returncode`.
  - `system.ELEVATE: list[str] = ["sudo"]`
  - `system.install_rule(content: str, dest: Path, runner: Runner = run) -> bool` — writes `content` to a temp file, then runs, stopping at the first non-zero exit:
    1. `ELEVATE + ["install", "-m", "644", <tmp>, str(dest)]`
    2. `ELEVATE + ["udevadm", "control", "--reload"]`
    3. `ELEVATE + ["udevadm", "trigger", "--subsystem-match=drm"]`
    Removes the temp file in all cases. Returns `True` only if all three succeed.
  - `system.logout(runner: Runner = run) -> bool` — runs `["gnome-session-quit", "--logout", "--no-prompt"]` (no `ELEVATE`).

- [ ] **Step 1: Write the failing tests** with a recording fake runner:

```python
def test_install_runs_three_elevated_commands_in_order(tmp_path):
    calls = []
    def runner(cmd):
        if cmd[1] == "install": calls.append(("content", Path(cmd[4]).read_text()))
        calls.append(cmd); return 0
    assert install_rule("RULE\n", tmp_path / "61.rules", runner) is True
    assert calls[0] == ("content", "RULE\n")
    assert calls[1][:4] == ["sudo", "install", "-m", "644"] and calls[1][5] == str(tmp_path / "61.rules")
    assert calls[2] == ["sudo", "udevadm", "control", "--reload"]
    assert calls[3] == ["sudo", "udevadm", "trigger", "--subsystem-match=drm"]

def test_install_stops_on_failure_and_cleans_temp(tmp_path):
    seen = []
    def runner(cmd):
        seen.append(cmd); return 1     # e.g. sudo cancelled
    assert install_rule("RULE\n", tmp_path / "61.rules", runner) is False
    assert len(seen) == 1 and not Path(seen[0][4]).exists()

def test_logout_not_elevated():
    seen = []
    assert logout(lambda c: seen.append(c) or 0) is True
    assert seen == [["gnome-session-quit", "--logout", "--no-prompt"]]
```

- [ ] **Step 2: Run** `pytest tests/test_system.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement.** Temp file via `tempfile.mkstemp(suffix=".rules")`; `sudo` reads it as root so default permissions are fine.
- [ ] **Step 4: Run** `pytest -v` — Expected: PASS.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: privileged rule install and logout"`

---

### Task 6: CLI — `list`, `status`, `set`, `--json`

**Files:**
- Create: `src/primary_gpu/cli.py`
- Test: `tests/test_cli.py`

**Interfaces:**
- Consumes: `Paths`, `Gpu.label()`, `status.load()`, `status.Status`, `rule.render_rule()`, `system.install_rule()`, `system.logout()`, `system.Runner`.
- Produces: `cli.main(argv: list[str] | None = None, *, paths: Paths = Paths(), uid: int | None = None, runner: Runner = system.run, stdin_isatty: bool | None = None, ask: Callable[[str], str] = input) -> int`. `uid` defaults to `os.getuid()`; `stdin_isatty` to `sys.stdin.isatty()`.

**Text output** (exact strings matter; tests assert on them):
- `list`: one line per GPU: `f"{marker} {gpu.label()}"` + (`f"   {', '.join(outputs)}"` if any outputs) + suffix. `marker` is `"*"` if it's `configured`, else `" "`. Suffix: `"   [active]"` if it's `active`. Then each warning as `f"warning: {w}"` on stderr. If no GPUs: `"No GPUs found."`, exit 0.
- `status`:
  ```
  Active now:    <label or "unknown">
  After login:   <label>[   (log out to apply)]
  ```
  The suffix appears only when `pending`.

**JSON** (`list --json` and `status --json` print the same document, `indent=2`, to stdout):
```json
{"gpus": [{"index": 1, "pci": "0000:00:02.0", "card": "card1", "driver": "i915",
           "model": "Intel Iris Xe Graphics", "role": "integrated", "label": "1  Intel Iris Xe Graphics · integrated",
           "boot_vga": true, "outputs": ["eDP-1"]}],
 "active": 1, "configured": 2, "pending": true, "warnings": []}
```
`active`/`configured` are indexes or `null`.

**`set <index> [--logout | --no-logout]`** (mutually exclusive flags), in order:
1. Single GPU → print `"Only one GPU (1  … · …); nothing to switch."`, exit 0.
2. Index not an int in `1..n` → stderr `f"error: unknown GPU index {arg!r}; choose 1-{n} (see 'primary-gpu list')"`, exit 1.
3. Target == `configured` → print `f"Already selected: {label}"`, exit 0, no write.
4. `active_at_login` = `rule.active_at_login` if `rule` and `start` and `rule.mtime >= start` and it's not `None`; else `configured.pci`. (`start` = `Status.start` from Task 4.)
5. `install_rule(render_rule(target.pci, active_at_login), paths.rule, runner)` fails → stderr `"error: could not install the rule (sudo failed or was cancelled)"`, exit 2.
6. Print `f"Selected: {target.label()}"`.
7. If `target == active` → print `"This GPU is already in use; no logout needed."`, exit 0.
8. If `active is None` (no GNOME session) → print `"Takes effect at your next GNOME login."`, exit 0.
9. Logout decision: `--logout` → yes; `--no-logout` → no; else if `stdin_isatty` → `ask("Log out now to apply? [y/N] ")`, yes only for `y`/`yes` (case-insensitive); else no. Yes → `logout(runner)`; no → print `"Log out and back in to apply."`. Exit 0.

No subcommand → print help, exit 1.

- [ ] **Step 1: Write the failing tests.** A helper `laptop(fake_system)` builds the two-GPU laptop from Task 2 plus `set_btime` and a `gnome-shell` process for uid 1000 started at a known time; a helper `write_rule(fake_system, pci, active_at_login, mtime)` writes the rule and sets its mtime with `os.utime`. A `FakeRunner` records commands and **really copies** the temp file to `dest` on `install` (so later reads see it) and returns a configurable code.

```python
def test_list_text(fake_system, capsys):
    laptop(fake_system)
    assert main(["list"], paths=fake_system.paths, uid=1000) == 0
    assert capsys.readouterr().out.splitlines() == [
        "* 1  Intel Iris Xe Graphics · integrated   eDP-1   [active]",
        "  2  NVIDIA RTX A1000 Laptop GPU · discrete   HDMI-A-1",
    ]

def test_status_json_matches_list_json(fake_system, capsys):
    laptop(fake_system)
    main(["list", "--json"], paths=fake_system.paths, uid=1000); a = json.loads(capsys.readouterr().out)
    main(["status", "--json"], paths=fake_system.paths, uid=1000); b = json.loads(capsys.readouterr().out)
    assert a == b and a["active"] == 1 and a["configured"] == 1 and a["pending"] is False
    assert a["gpus"][1]["label"] == "2  NVIDIA RTX A1000 Laptop GPU · discrete"

def test_set_writes_rule_and_offers_logout(fake_system, capsys):
    laptop(fake_system); r = FakeRunner()
    rc = main(["set", "2"], paths=fake_system.paths, uid=1000, runner=r,
              stdin_isatty=True, ask=lambda _: "y")
    assert rc == 0
    assert read_rule(fake_system.paths.rule).pci == "0000:01:00.0"
    assert read_rule(fake_system.paths.rule).active_at_login == "0000:00:02.0"
    assert ["gnome-session-quit", "--logout", "--no-prompt"] in r.calls

def test_set_answer_no_does_not_logout(fake_system, capsys):
    laptop(fake_system); r = FakeRunner()
    main(["set", "2"], paths=fake_system.paths, uid=1000, runner=r, stdin_isatty=True, ask=lambda _: "")
    assert not any(c[0] == "gnome-session-quit" for c in r.calls)
    assert "Log out and back in to apply." in capsys.readouterr().out

def test_set_twice_in_session_back_to_active(fake_system, capsys):   # Review Focus 1
    laptop(fake_system); r = FakeRunner()
    main(["set", "2", "--no-logout"], paths=fake_system.paths, uid=1000, runner=r)
    main(["set", "1", "--no-logout"], paths=fake_system.paths, uid=1000, runner=r)
    assert "no logout needed" in capsys.readouterr().out
    main(["status", "--json"], paths=fake_system.paths, uid=1000)
    assert json.loads(capsys.readouterr().out)["pending"] is False

def test_status_text_pending(fake_system, capsys):
    laptop(fake_system)
    main(["set", "2", "--no-logout"], paths=fake_system.paths, uid=1000, runner=FakeRunner())
    capsys.readouterr()
    main(["status"], paths=fake_system.paths, uid=1000)
    assert capsys.readouterr().out.splitlines() == [
        "Active now:    1  Intel Iris Xe Graphics · integrated",
        "After login:   2  NVIDIA RTX A1000 Laptop GPU · discrete   (log out to apply)",
    ]

def test_set_without_session_never_offers_logout(fake_system, capsys):   # Review Focus 3
    laptop(fake_system, with_session=False); r = FakeRunner()
    asked = []
    assert main(["set", "2"], paths=fake_system.paths, uid=1000, runner=r,
                stdin_isatty=True, ask=lambda q: asked.append(q) or "y") == 0
    assert asked == [] and "next GNOME login" in capsys.readouterr().out

def test_sudo_cancelled_exit_2(fake_system, capsys):   # Review Focus 4
    laptop(fake_system); r = FakeRunner(code=1)
    assert main(["set", "2", "--logout"], paths=fake_system.paths, uid=1000, runner=r) == 2
    assert not any(c[0] == "gnome-session-quit" for c in r.calls)
    assert "Selected" not in capsys.readouterr().out

@pytest.mark.parametrize("arg", ["nvidia", "0", "3", "-1"])
def test_bad_index_exit_1(fake_system, capsys, arg):   # Review Focus 5
    laptop(fake_system)
    assert main(["set", arg], paths=fake_system.paths, uid=1000, runner=FakeRunner()) == 1
    assert "choose 1-2" in capsys.readouterr().err

def test_already_selected_no_write(fake_system, capsys):
    laptop(fake_system); r = FakeRunner()
    assert main(["set", "1"], paths=fake_system.paths, uid=1000, runner=r) == 0
    assert r.calls == [] and "Already selected" in capsys.readouterr().out

def test_single_gpu_set(fake_system, capsys):
    fake_system.add_card(0, "0000:00:02.0", "i915", "8086", "a7a0", boot_vga=True)
    assert main(["set", "1"], paths=fake_system.paths, uid=1000, runner=FakeRunner()) == 0
    assert "nothing to switch" in capsys.readouterr().out

def test_stale_rule_warning_on_stderr(fake_system, capsys):   # Review Focus 2
    laptop(fake_system); write_rule(fake_system, "0000:09:00.0", "0000:00:02.0", mtime=1.0)
    assert main(["list"], paths=fake_system.paths, uid=1000) == 0
    assert "warning: rule names 0000:09:00.0" in capsys.readouterr().err
```

- [ ] **Step 2: Run** `pytest tests/test_cli.py -v` — Expected: FAIL.
- [ ] **Step 3: Implement `cli.py`** (argparse subparsers; `if __name__ == "__main__": sys.exit(main())`; `main` returns the code and the console-script wrapper exits with it).
- [ ] **Step 4: Run** `pytest -v` — Expected: all tests PASS.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat: list, status and set commands with --json"`

---

### Task 7: README, put on PATH, verify on the real laptop

**Files:**
- Create: `README.md`

- [ ] **Step 1: Write `README.md`**: what it does (one paragraph from the spec's "Why"), setup (`python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`), put on PATH (`ln -s "$PWD/.venv/bin/primary-gpu" ~/.local/bin/primary-gpu`), usage of `list`/`status`/`set N [--logout|--no-logout]`/`--json`, note that changes apply at next login, how to undo (`sudo rm /etc/udev/rules.d/61-primary-gpu.rules && sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=drm`), running tests (`pytest`).

- [ ] **Step 2: Link and run read-only commands on this machine:**

```bash
ln -sf "$PWD/.venv/bin/primary-gpu" ~/.local/bin/primary-gpu
primary-gpu list && primary-gpu status && primary-gpu status --json
```
Expected: two GPUs; `1 … Intel … integrated   eDP-1   [active]` with `*`, `2 … NVIDIA … discrete   HDMI-A-1`; status shows Intel for both lines; JSON parses (`primary-gpu status --json | python3 -m json.tool`).

- [ ] **Step 3: Hand the privileged check to the user** (needs their sudo password; Claude does not run it): ask them to run `! primary-gpu set 2 --no-logout`, then check:

```bash
cat /etc/udev/rules.d/61-primary-gpu.rules
udevadm info /dev/dri/by-path/pci-0000:01:00.0-card | grep -E 'TAGS'
primary-gpu status
```
Expected: rule names `0000:01:00.0` with `active-at-login: 0000:00:02.0`; `CURRENT_TAGS` of the NVIDIA card contains `mutter-device-preferred-primary`; status shows "(log out to apply)".

- [ ] **Step 4: Switch back without logging out** — user runs `! primary-gpu set 1 --no-logout`. Expected: "no logout needed"; NVIDIA card's `CURRENT_TAGS` no longer has the tag, Intel's does (mutter 51 reads `g_udev_device_get_current_tags`, so stale entries in the sticky `TAGS` list should not matter; record what is observed).

- [ ] **Step 5: Commit** `git add README.md && git commit -m "docs: README with setup and usage"`

The real logout test (set 2 → log out → `status` shows NVIDIA active, no pending) is the user's call, after reviewing Steps 3–4.
