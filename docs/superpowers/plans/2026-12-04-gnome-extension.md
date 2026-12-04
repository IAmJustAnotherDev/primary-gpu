# primary-gpu GNOME Extension Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A GNOME 51 Quick Settings tile (like Power Mode) that shows and switches the primary GPU by driving the `primary-gpu` CLI, plus the CLI changes it needs (`--pkexec`, one elevated call, exit 3, `rule_needs_rewrite`).

**Architecture:** The CLI stays the single source of truth. The extension runs `primary-gpu status --json` asynchronously, turns the JSON into a view model with a pure `model.js` (unit-tested with gjs), and renders it with GNOME's own `QuickMenuToggle`. Switching runs `primary-gpu set N --pkexec`, which elevates once through polkit's built-in `pkexec` action.

**Tech Stack:** Python 3 stdlib + pytest (CLI); GJS ES modules for GNOME Shell 51 (extension); `gjs -m` for model tests.

**Spec:** `docs/superpowers/specs/2026-12-04-gnome-extension-design.md` (builds on `docs/superpowers/specs/2026-12-04-primary-gpu-cli-design.md`)

## Global Constraints

- CLI: Python standard library only; existing behavior and JSON fields unchanged except where this plan says.
- Extension UUID `primary-gpu@iamjustanotherdev.github.io`; `metadata.json` `"shell-version": ["51"]`, name "Primary GPU".
- Every CLI call from the extension is asynchronous (`Gio.Subprocess`); never `GLib.spawn_sync`.
- Never change the GPU without the polkit dialog; Log Out… only via `SystemActions.getDefault().activateLogout()`.
- No CLI logic (discovery, naming, active/pending) re-implemented in JavaScript.
- CLI lookup: `~/.local/bin/primary-gpu`, then `GLib.find_program_in_path('primary-gpu')` (GNOME Shell's PATH lacks `~/.local/bin`).
- Exit codes: 0 ok, 1 bad usage/index, 2 privileged step failed, **3 cancelled by the user**.
- Exact message texts (spec §1):
  - `error: could not install the rule (authentication failed or not allowed)`
  - `error: rule installed but udev <step> failed; run as root: udevadm control --reload && udevadm trigger --subsystem-match=drm`
  - `error: cancelled`
- Tile copy: title `GPU`; menu header `GPU`; pending subtitle `<model> → at login`; not found: subtitle `primary-gpu not found`, item `Install the primary-gpu command`; error: subtitle `Unavailable`; item `Log Out…`; notification title `Primary GPU`.

## Review Focus

1. **Extension disabled while a CLI call is in flight** (screen lock disables user extensions): the callback must not touch destroyed widgets. → Task 4: cancellable + `_destroyed` guard, and the manual check "lock the screen right after picking a GPU".
2. **Rapid clicks / reopening Quick Settings during a `set`**: no second `set`, no overlapping refreshes; items insensitive until done. → Task 4 manual check "double-click a GPU item".
3. **CLI missing or broken venv** (symlink dangling, `python3` gone): tile says `primary-gpu not found` / `Unavailable`, shell keeps running. → Task 3 model tests + Task 4 manual check with the symlink renamed.
4. **Dismissing the password dialog**: no error notification, state unchanged. → Task 1 test `test_pkexec_dismissed_exit_3` + Task 4 manual check.
5. **Single GPU**: tile visible, one checked item, clicking it runs nothing. → Task 3 test `single GPU`.

---

## File Structure

| File | Responsibility |
|---|---|
| `src/primary_gpu/system.py` | one elevated `/bin/sh` call; result mapping incl. `cancelled` |
| `src/primary_gpu/cli.py` | `set --pkexec`, exit 3, new messages, `rule_needs_rewrite` in JSON |
| `src/primary_gpu/status.py` | `Status.rule_needs_rewrite` property |
| `extension/metadata.json` | extension identity |
| `extension/model.js` | pure: parse status JSON → view model |
| `extension/cli.js` | find the CLI, run it async |
| `extension/toggle.js` | `GpuToggle` (QuickMenuToggle) + `GpuIndicator` (SystemIndicator) |
| `extension/extension.js` | enable/disable |
| `tests/extension/model.test.js` | gjs unit tests for `model.js` |
| `tests/test_system.py`, `tests/test_cli.py`, `tests/test_status.py` | pytest |
| `README.md` | extension install + dev instructions |

---

### Task 1: CLI — one elevated call, `--pkexec`, exit 3, new messages

**Files:**
- Modify: `src/primary_gpu/system.py`, `src/primary_gpu/cli.py`
- Test: `tests/test_system.py`, `tests/test_cli.py`

**Interfaces:**
- Produces:
  - `system.SCRIPT: str` = `'install -m 644 "$1" "$2" || exit 10; udevadm control --reload || exit 11; udevadm trigger --subsystem-match=drm || exit 12'`
  - `system.install_rule(content: str, dest: Path, runner: Runner = run, elevate: Sequence[str] = ("sudo",)) -> str | None` — runs exactly one command `[*elevate, "/bin/sh", "-c", SCRIPT, "primary-gpu", <tmp>, str(dest)]`. Returns `None` (exit 0), `"reload"` (11), `"trigger"` (12), `"cancelled"` (126 **and** `elevate[0] == "pkexec"`), else `"install"`. Remove the module-level `ELEVATE`.
  - CLI: `primary-gpu set <index> [--pkexec]`; `--pkexec` passes `elevate=("pkexec",)`.
  - CLI exit 3 + `error: cancelled` for `"cancelled"` and for `KeyboardInterrupt`.

- [ ] **Step 1: Rewrite `tests/test_system.py`:**

```python
def test_one_elevated_shell_call_with_positional_paths(tmp_path):
    seen = []
    def runner(cmd):
        seen.append((cmd, Path(cmd[5]).read_text())); return 0
    assert install_rule("RULE\n", tmp_path / "61.rules", runner) is None
    (cmd, content), = seen
    assert cmd[:4] == ["sudo", "/bin/sh", "-c", SCRIPT] and cmd[4] == "primary-gpu"
    assert cmd[6] == str(tmp_path / "61.rules") and content == "RULE\n"
    assert not Path(cmd[5]).exists()

def test_pkexec_elevation(tmp_path):
    seen = []
    install_rule("R\n", tmp_path / "x", lambda c: seen.append(c) or 0, elevate=("pkexec",))
    assert seen[0][0] == "pkexec"

@pytest.mark.parametrize("code,elevate,result", [
    (11, ("sudo",), "reload"), (12, ("sudo",), "trigger"), (10, ("sudo",), "install"),
    (1, ("sudo",), "install"), (127, ("pkexec",), "install"),
    (126, ("pkexec",), "cancelled"), (126, ("sudo",), "install")])
def test_result_mapping(tmp_path, code, elevate, result):
    assert install_rule("R\n", tmp_path / "x", lambda c: code, elevate=elevate) == result
```

- [ ] **Step 2: Update `tests/test_cli.py`.** `FakeRunner.__call__`: when `cmd[1] == "/bin/sh"` and the configured code is `0`, copy `cmd[5]` → `cmd[6]` (mkdir parents); return the code (int) or raise it (exception). Drop the dict-code form. Change/add:

```python
def test_sudo_failed_exit_2(...):            # was test_sudo_cancelled_exit_2; FakeRunner(code=1)
    assert rc == 2 and "error: could not install the rule (authentication failed or not allowed)" in err
def test_ctrl_c_at_sudo_prompt_exit_3(...):  # was ..._exit_2
    assert rc == 3 and "error: cancelled" in err
def test_pkexec_dismissed_exit_3(...):       # FakeRunner(code=126), args set 2 --pkexec
    assert rc == 3 and r.calls[0][0] == "pkexec" and "Selected" not in out
def test_set_uses_sudo_by_default(...):      # r.calls == [one command], r.calls[0][0] == "sudo"
def test_udev_reload_failure_says_rule_was_installed(...):  # FakeRunner(code=11)
    assert rc == 2 and "error: rule installed but udev reload failed; run as root: " \
        "udevadm control --reload && udevadm trigger --subsystem-match=drm" in err
```

Existing assertions such as `all(c[0] == "sudo" for c in r.calls)` keep working.

- [ ] **Step 3: Run** `.venv/bin/pytest -q` — Expected: the new/changed tests FAIL (ImportError for `SCRIPT`, wrong exit codes/messages).
- [ ] **Step 4: Implement** per Interfaces. In `cli._set`, map: `"cancelled"` → exit 3; `"install"` → exit 2; `"reload"`/`"trigger"` → exit 2 with the udev message.
- [ ] **Step 5: Run** `.venv/bin/pytest -q` — Expected: all PASS.
- [ ] **Step 6: Update README** exit-code line to `0 ok, 1 bad usage or unknown index, 2 the privileged step failed, 3 cancelled` and mention `--pkexec` (graphical password dialog). Commit: `git add -A && git commit -m "feat(cli): one elevated call, --pkexec, exit 3 for cancelled"`

---

### Task 2: CLI — `rule_needs_rewrite` in the JSON

**Files:**
- Modify: `src/primary_gpu/status.py`, `src/primary_gpu/cli.py`
- Test: `tests/test_status.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `Status.rule_needs_rewrite: bool` (property) = `self.rule_broken or (self.rule is not None and self.rule.pci not in {g.pci for g in self.gpus})`. JSON gets `"rule_needs_rewrite": <bool>`; no other field changes.

- [ ] **Step 1: Tests:**

```python
# test_status.py
def test_rule_needs_rewrite_flags():
    assert resolve([G1, G2], None, 1000.0).rule_needs_rewrite is False
    assert resolve([G1, G2], Rule(G2.pci, G1.pci, 900.0), 1000.0).rule_needs_rewrite is False
    assert resolve([G1, G2], Rule("0000:09:00.0", G1.pci, 900.0), 1000.0).rule_needs_rewrite is True
    assert replace(resolve([G1, G2], None, 1000.0), rule_broken=True).rule_needs_rewrite is True
# test_cli.py
def test_json_rule_needs_rewrite_for_unparseable_rule(fake_system, capsys):
    # laptop + rule file "# someone emptied this\n"; status --json → ["rule_needs_rewrite"] is True
```
Also extend `test_status_json_matches_list_json` with `a["rule_needs_rewrite"] is False`.

- [ ] **Step 2: Run** `.venv/bin/pytest -q` — Expected: FAIL (AttributeError / KeyError).
- [ ] **Step 3: Implement** the property and add the key in `cli._to_json`.
- [ ] **Step 4: Run** `.venv/bin/pytest -q` — Expected: all PASS.
- [ ] **Step 5: Commit** `git commit -am "feat(cli): rule_needs_rewrite in --json"`

---

### Task 3: Extension view model (`model.js`) with gjs tests

**Files:**
- Create: `extension/metadata.json`, `extension/model.js`, `tests/extension/model.test.js`

**Interfaces:**
- Consumes: the JSON document from Tasks 1–2: `{gpus: [{index, pci, card, driver, model, role, label, boot_vga, outputs}], active, configured, pending, warnings, rule_needs_rewrite}`.
- Produces (no `gi://` or `resource://` imports in `model.js`):
  - `export function parseStatus(text: string): object` — `JSON.parse`; throws `Error` if `gpus` is not an array.
  - `export function viewModel(input: {status?: object, notFound?: boolean, error?: string}): View` where
    `View = {subtitle: string, highlighted: boolean, items: Array<{index: number|null, label: string, checked: boolean, activatable: boolean}>, notice: string|null, showLogout: boolean}`.

Rules (spec §2):
- `notFound` → `{subtitle: "primary-gpu not found", items: [{index: null, label: "Install the primary-gpu command", checked: false, activatable: false}], highlighted: false, notice: null, showLogout: false}`.
- `error` → subtitle `"Unavailable"`, one inactive item whose label is the first line of `error` (or `"primary-gpu failed"` if empty).
- `status`: `active`/`configured` are indexes into `gpus` by `.index`. Subtitle = `configured.model + " → at login"` when `pending` or `active === null`, else `active.model`. `highlighted` = active GPU role is `"discrete"` (false if unknown). Items: one per GPU, `label`, `checked = index === configured`, `activatable = index !== configured || rule_needs_rewrite`. `notice` = `warnings[0]` when `rule_needs_rewrite`, else null. `showLogout = pending || active === null`.

- [ ] **Step 1: `metadata.json`:** uuid, name `Primary GPU`, description `Choose which GPU GNOME uses as its primary GPU.`, `"shell-version": ["51"]`, `"url": "https://github.com/IAmJustAnotherDev/primary-gpu"`.

- [ ] **Step 2: Write `tests/extension/model.test.js`** (import `../../extension/model.js`; a 10-line harness: `test(name, fn)`, `eq(a, b)` via `JSON.stringify`, print `ok`/`FAIL`, `imports.system.exit(1)` on any failure — or `System.exit` from `import System from 'system'`). Fixture `LAPTOP` = two GPUs (1 Intel integrated, 2 NVIDIA "NVIDIA RTX A1000 6GB Laptop GPU" discrete). Cases:

```js
test('nothing pending, intel active', () => {
  const v = viewModel({status: {...LAPTOP, active: 1, configured: 1, pending: false}});
  eq(v.subtitle, 'Intel Iris Xe Graphics'); eq(v.highlighted, false); eq(v.showLogout, false);
  eq(v.items.map(i => [i.index, i.checked, i.activatable]), [[1, true, false], [2, false, true]]);
});
test('pending switch to nvidia', () => {
  const v = viewModel({status: {...LAPTOP, active: 1, configured: 2, pending: true}});
  eq(v.subtitle, 'NVIDIA RTX A1000 6GB Laptop GPU → at login'); eq(v.showLogout, true);
  eq(v.highlighted, false);
});
test('nvidia active highlights', () => {
  eq(viewModel({status: {...LAPTOP, active: 2, configured: 2, pending: false}}).highlighted, true);
});
test('active unknown', () => {
  const v = viewModel({status: {...LAPTOP, active: null, configured: 2, pending: false}});
  eq(v.subtitle, 'NVIDIA RTX A1000 6GB Laptop GPU → at login'); eq(v.showLogout, true); eq(v.highlighted, false);
});
test('single GPU', () => { /* one intel GPU, active=configured=1 → 1 item, checked, not activatable, subtitle 'Intel Iris Xe Graphics' */ });
test('rule needs rewrite', () => {
  const v = viewModel({status: {...LAPTOP, active: 1, configured: 1, pending: false,
    rule_needs_rewrite: true, warnings: ['rule names 0000:09:00.0, which is not present; GNOME will use the default GPU']}});
  eq(v.items[0].activatable, true); eq(v.notice.startsWith('rule names 0000:09:00.0'), true);
});
test('not found', () => { /* subtitle 'primary-gpu not found', item label 'Install the primary-gpu command', inactive */ });
test('error uses first line', () => { /* viewModel({error: 'boom\ntrace'}) → subtitle 'Unavailable', items[0].label 'boom' */ });
test('parseStatus rejects junk', () => { /* throws on 'not json' and on '{}' */ });
```

- [ ] **Step 3: Run** `gjs -m tests/extension/model.test.js` — Expected: fails (module not found), exit ≠ 0.
- [ ] **Step 4: Implement `extension/model.js`.**
- [ ] **Step 5: Run** `gjs -m tests/extension/model.test.js; echo $?` — Expected: all `ok`, exit 0. Also run `.venv/bin/pytest -q` (unchanged, PASS).
- [ ] **Step 6: Commit** `git add -A && git commit -m "feat(extension): metadata and view model"`

---

### Task 4: Extension shell integration (`cli.js`, `toggle.js`, `extension.js`)

**Files:**
- Create: `extension/cli.js`, `extension/toggle.js`, `extension/extension.js`

**Interfaces:**
- Consumes: `parseStatus`, `viewModel` (Task 3); CLI `status --json`, `set N --pkexec`, exit codes 0/2/3 (Task 1).
- Produces:
  - `cli.js`: `export function findCli(): string|null` (first candidate that `GLib.file_test(p, GLib.FileTest.IS_EXECUTABLE)`); `export function runCli(path: string, args: string[], cancellable: Gio.Cancellable): Promise<{exitCode: number, stdout: string, stderr: string}>` (flags `STDOUT_PIPE | STDERR_PIPE`, `communicate_utf8_async`, `get_exit_status()`).
  - `toggle.js`: `export const GpuIndicator = GObject.registerClass(class extends SystemIndicator {...})` holding one `GpuToggle` (`QuickMenuToggle`) in `quickSettingsItems`; methods `refresh(): void`, `destroy()`.
  - `extension.js`: `export default class PrimaryGpuExtension extends Extension` — `enable()` creates `GpuIndicator`, `Main.panel.statusArea.quickSettings.addExternalIndicator(indicator)`, connects `open-state-changed` on `Main.panel.statusArea.quickSettings.menu` → `refresh()` when opening; `disable()` disconnects and destroys.

Behavior (spec §2), decided here:
- `GpuToggle`: `title: 'GPU'`; `this.menu.setHeader(ICON, 'GPU')`; ICON = an Adwaita symbolic icon that exists (check `/usr/share/icons/Adwaita/symbolic/` — e.g. `video-display-symbolic`). `connect('clicked', () => this.menu.open())` and reset `checked` from the view model after each click so it never flips.
- `refresh()`: if a call is in flight, set `_refreshQueued = true` and return; else `findCli()` → null ⇒ `viewModel({notFound: true})`; else run `status --json`, non-zero or `parseStatus` throws ⇒ `viewModel({error})` + `console.error(...)`; render; if `_refreshQueued`, run once more.
- Render: `subtitle`, `checked = highlighted`; rebuild a `PopupMenuSection`: one `PopupMenuItem` per item (`setOrnament(PopupMenu.Ornament.CHECK)` when checked, else `NO_DOT`; `reactive = activatable && !busy`), optional insensitive notice item, separator + `Log Out…` item when `showLogout`.
- Activate GPU item: `busy = true`, render, `runCli(path, ['set', String(index), '--pkexec'])`; exit 0 or 3 ⇒ nothing; else `Main.notifyError('Primary GPU', stderr.trim() || 'primary-gpu set failed')`; finally `busy = false`, `refresh()`.
- One `Gio.Cancellable` per indicator; `destroy()` sets `_destroyed = true`, cancels it; every async continuation returns early if `_destroyed`.

- [ ] **Step 1: Implement the three files.**
- [ ] **Step 2: Run** `gjs -m tests/extension/model.test.js` — Expected: still all `ok` (shell-only modules can't be loaded outside GNOME Shell; Step 3 is their check).
- [ ] **Step 3: Nested shell check** — `ln -sfn "$PWD/extension" ~/.local/share/gnome-shell/extensions/primary-gpu@iamjustanotherdev.github.io`; `gnome-extensions enable primary-gpu@iamjustanotherdev.github.io`; run `dbus-run-session gnome-shell --devkit 2>&1 | tee .superpowers/devkit.log` in the background, wait ~10 s, then `grep -iE 'primary-gpu|JS ERROR|Extension.*error' .superpowers/devkit.log`. Expected: no `JS ERROR` and no extension error lines. Stop the nested shell.
- [ ] **Step 4: Hand the interactive checks to the user** (nested shell or real session after logout/login), each with its expected result:
  1. Tile `GPU` visible; subtitle = current GPU model; highlighted iff NVIDIA is active.
  2. Expand: both GPUs with CLI labels, check on the selected one.
  3. Pick the other GPU → polkit dialog → **Cancel**: no notification, nothing changes.
  4. Pick it again → authenticate: check moves, subtitle `… → at login`, `Log Out…` appears.
  5. Double-click a GPU item quickly: only one dialog (Review Focus 2).
  6. Pick a GPU, then lock the screen (Super+L) before authenticating; unlock: no `JS ERROR` in `journalctl --user -b | grep -i 'JS ERROR'` (Review Focus 1).
  7. `mv ~/.local/bin/primary-gpu{,.off}`, reopen Quick Settings: `primary-gpu not found`; move it back (Review Focus 3).
  8. `Log Out…` opens GNOME's logout dialog; Cancel it.
- [ ] **Step 5: Commit** `git add -A && git commit -m "feat(extension): Quick Settings tile driving primary-gpu"`

---

### Task 5: README and real-session verification

**Files:**
- Modify: `README.md`

- [ ] **Step 1: README section "GNOME extension"**: what it shows; install (`ln -sfn …extensions/primary-gpu@iamjustanotherdev.github.io`, log out/in, `gnome-extensions enable …`); it needs the CLI at `~/.local/bin/primary-gpu`; password dialog every time (generic "run /usr/bin/sh" text, explained); dev loop with `dbus-run-session gnome-shell --devkit`; logs via `journalctl --user -b -g primary-gpu`; tests `gjs -m tests/extension/model.test.js`; uninstall (`gnome-extensions disable …` + remove the link).
- [ ] **Step 2: Run** `.venv/bin/pytest -q && gjs -m tests/extension/model.test.js` — Expected: both pass.
- [ ] **Step 3: User verifies in the real session** after logout/login: Task 4 Step 4 checks 1–4 and 8, then a real switch via the tile + `Log Out…`, and `primary-gpu status` agrees with the tile afterwards.
- [ ] **Step 4: Commit** `git commit -am "docs: GNOME extension install and development"`
