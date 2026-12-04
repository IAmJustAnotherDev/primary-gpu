# primary-gpu GNOME extension — design

Date: 2026-12-04 · Status: draft, awaiting approval (builder check done)
Builds on: `2026-12-04-primary-gpu-cli-design.md` (the CLI, merged in PR #1)

## Why

The `primary-gpu` CLI works and was verified on the real laptop in both directions
(Intel ↔ NVIDIA, logout only, no reboot). Switching still means opening a terminal. The
user wants the same choice in GNOME's Quick Settings, looking and behaving like the
built-in **Power Mode** tile: collapsed it shows the current GPU, expanded it lists all
GPUs to pick from. Typical use: NVIDIA primary at the desk with the HDMI monitor, Intel
primary on battery.

## Goals

- A Quick Settings tile, built with GNOME's own `QuickMenuToggle` (same component as
  Power Mode), for GNOME Shell 51.
- Collapsed: title **GPU**, subtitle = GPU in use now; when a change waits for logout,
  subtitle shows the next one, e.g. `Intel Iris Xe Graphics → at login`.
- Expanded: header "GPU", one item per GPU using the CLI's label
  (`<index>  <model> · <role>`), check mark on the **selected** GPU (the one used after
  the next login); a **Log Out…** item only while a change is pending.
- Picking a GPU asks for the password **every time** (GNOME's polkit dialog) and runs
  the CLI.
- The tile is **always shown**, even with one GPU (then it lists that GPU, checked) — so
  the user can see the extension is installed.
- Same names and same logic as the CLI: the extension only displays
  `primary-gpu status --json` and calls `primary-gpu set N --pkexec`.

## Non-goals

- Publishing on extensions.gnome.org, a preferences window, translations.
- A custom polkit action / root-owned helper (approach B below) — can be added later
  without changing the extension.
- Automatic switching (AC power, monitor plug), live switching without logout.
- GNOME versions other than 51 (metadata lists `"51"` only).

## Anti-goals

- Never block the shell: every CLI call is asynchronous.
- Never change the GPU without the password dialog; never log out without GNOME's own
  logout confirmation dialog.
- Never duplicate CLI logic (discovery, naming, active/pending) in JavaScript.

## Approaches considered (getting root from the panel)

- **A. `pkexec` with polkit's built-in rule — chosen.** No system install; the CLI runs
  its privileged steps as one `pkexec` call through `/bin/sh`. Cost: the dialog text is
  generic ("Authentication is needed to run `/usr/bin/sh` as the super user").
- B. Custom polkit action + helper in `/usr/local/libexec` — rejected for now: nicer
  dialog text, but a `sudo` install step and two more files to keep in sync.
- C. Extension opens a terminal running `primary-gpu set N` — rejected: clunky, leaves
  windows around.

User priority, verbatim: "I would favor safety and code simplicity over a two-click
action."

## Design

### 1. CLI changes (Python, `src/primary_gpu/`)

**One elevated call.** `system.install_rule` runs a single command instead of three:

```
ELEVATE + ["/bin/sh", "-c", SCRIPT, "primary-gpu", <tmp>, <dest>]
SCRIPT = 'install -m 644 "$1" "$2" || exit 10; '
         'udevadm control --reload || exit 11; '
         'udevadm trigger --subsystem-match=drm || exit 12'
```

Paths are passed as positional arguments (`$1`, `$2`), never interpolated into the
script. Result mapping: `0` → success; `11` → `"reload"`; `12` → `"trigger"`;
`126` with pkexec (dialog dismissed) → `"cancelled"`; anything else → `"install"`
(wrong password, not authorized, install failed). Side benefit: `sudo` in the terminal
now asks once and the whole change is one command.

**`set N --pkexec`.** New flag; uses `["pkexec"]` instead of `["sudo"]` as `ELEVATE`.
Default stays `sudo`.

**Exit code 3 = cancelled by the user** (pkexec dialog dismissed, or Ctrl-C at the sudo
prompt; the latter was exit 2 before). Message: `error: cancelled`. Exit 2 keeps
meaning "privileged step failed". *(My call: the extension must tell "you cancelled"
— stay silent — from "it failed" — show an error — without parsing message text.)*

**Messages no longer assume sudo** (they now also reach the panel as notifications).
*(My call.)*
- Install failed or authentication refused (exit 2):
  `error: could not install the rule (authentication failed or not allowed)`
- udev step failed (exit 2):
  `error: rule installed but udev <step> failed; run as root: udevadm control --reload && udevadm trigger --subsystem-match=drm`
- Cancelled (exit 3): `error: cancelled`

**JSON gains one field**, `"rule_needs_rewrite": bool` — true when the rule file exists
but is unparseable or names a GPU that isn't present (the CLI's existing `rule_broken`
/ stale-rule cases, where `set` on the fallback GPU still rewrites the rule). Additive;
every other field is unchanged. *(My call: lets the panel repair a bad rule.)*

### 2. Extension (`extension/` in this repo)

- UUID: `primary-gpu@iamjustanotherdev.github.io`; `metadata.json` with
  `"shell-version": ["51"]`, name "Primary GPU", short description, url of the repo.
- Files:
  - `extension.js` — `Extension` subclass; `enable()` creates the indicator and calls
    `Main.panel.statusArea.quickSettings.addExternalIndicator(indicator)`;
    `disable()` destroys it and disconnects every signal.
  - `cli.js` — finds the CLI and runs it asynchronously (`Gio.Subprocess` +
    `communicate_utf8_async`), resolving to `{exitCode, stdout, stderr}`.
  - `model.js` — **pure** functions, no GNOME imports: turn the parsed status JSON into
    what the tile shows (subtitle, items with checked flag, whether Log Out is shown,
    whether the tile is highlighted). Unit-tested with `gjs`.
  - `toggle.js` — the `QuickMenuToggle` subclass and its `SystemIndicator` wrapper.

**Finding the CLI.** GNOME Shell's PATH here is `/usr/local/bin:/usr/bin` — it does **not**
include `~/.local/bin`, where the CLI is linked. Lookup order:
`~/.local/bin/primary-gpu`, then `GLib.find_program_in_path('primary-gpu')`. Not found →
subtitle "primary-gpu not found", menu shows one insensitive item
"Install the primary-gpu command".

**Early risk to test first.** GNOME Shell runs as a systemd user service here, outside
the logind session scope. Many extensions use `pkexec` successfully, but the plan's
first step must prove that `pkexec` started from GNOME Shell's context shows the polkit
dialog (e.g. `systemd-run --user --wait pkexec /bin/true`, then cancel). If it doesn't,
stop and revisit approach B.

**Refresh.** Run `primary-gpu status --json` when the extension is enabled, every time
the Quick Settings menu opens (`open-state-changed` on
`Main.panel.statusArea.quickSettings.menu`), and after every `set`. No polling, no
timers. While a CLI call is running, ignore further refresh requests (one in flight).

**Tile.**
- Title "GPU"; subtitle as in Goals. When the GPU in use now is unknown (`active` is
  null, e.g. the rule changed this session without a usable `active-at-login` line):
  subtitle `<configured model> → at login` and Log Out… is shown, since a logout is
  what removes the doubt. *(My call.)*
- Icon: a symbolic GPU/display icon that exists in
  Adwaita (builder's call).
- Clicking the tile body opens its menu (`this.menu.open()`); it does not switch
  anything.
- Highlighted (`checked = true`) when the GPU in use now has role `discrete` — a visual
  hint that the battery-hungry GPU is driving the desktop; not highlighted when it is
  unknown. Clicking the tile body must not flip `checked`. *(My call.)*

**Menu.**
- Header: same icon, "GPU".
- One `PopupMenuItem` per GPU, label = the CLI's `label`, check ornament on the
  configured GPU.
- Activating the configured GPU does nothing, unless `rule_needs_rewrite` is true: then
  it runs `set` like any other item, and the first warning is shown as an insensitive
  item above the separator so the user knows why. *(My call.)* Activating another runs
  `primary-gpu set <index> --pkexec`; while it runs, the GPU items are insensitive.
  Outcomes: exit 0 → refresh; exit 3 → refresh silently; any other non-zero →
  `Main.notifyError('Primary GPU', <stderr, or a generic message if empty>)` and
  refresh.
- Separator + **Log Out…** only when `pending` is true or `active` is null; activating it calls
  `SystemActions.getDefault().activateLogout()` (GNOME's normal logout dialog with its
  confirmation and countdown).
- Other CLI warnings are not shown in the menu. *(My call: rare; the CLI prints them.)*

**Errors.** `status --json` fails or returns invalid JSON → subtitle "Unavailable", menu
shows one insensitive item with the first line of stderr, and `console.error` logs the
full output (visible in `journalctl --user`).

### 3. Install and development

- Install: `ln -s "$PWD/extension" ~/.local/share/gnome-shell/extensions/primary-gpu@iamjustanotherdev.github.io`,
  log out and back in (Wayland can't reload the shell), then
  `gnome-extensions enable primary-gpu@iamjustanotherdev.github.io`. Documented in the
  README.
- Development: `dbus-run-session gnome-shell --devkit` runs a nested shell for testing
  without logging out.

### 4. Tests

- **pytest** (CLI): single elevated command with positional paths; exit-code mapping
  10/11/12/126/other; `--pkexec` swaps the elevation command; exit 3 for cancelled
  (pkexec 126 and Ctrl-C); new message texts; `rule_needs_rewrite` true for broken and
  stale rules, false otherwise.
- **gjs** (`model.js`): `gjs -m tests/extension/model.test.js` with a tiny assert
  harness; cases: laptop with nothing pending, pending switch, active unknown (null),
  single GPU, rule needs rewrite, error/empty input.
- **Manual** in the nested shell and then the real session: tile appears; subtitle
  correct; pick NVIDIA → password dialog → cancel (nothing changes, no error), confirm
  (check moves, subtitle shows "→ at login", Log Out… appears); Log Out… opens GNOME's
  dialog; CLI missing → "primary-gpu not found".

## Left to the builder

Icon choice, exact module boundaries inside `extension/`, the gjs assert harness,
how the CLI's working directory/env are set for the subprocess, README wording.
