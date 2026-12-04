# primary-gpu CLI — design

Date: 2026-12-04 · Status: draft, awaiting approval

## Why

On this hybrid laptop (Intel Iris Xe + NVIDIA RTX A1000, GNOME on Wayland) the internal
panel is wired to Intel and the HDMI port to NVIDIA. GNOME (mutter) composites on the
boot GPU (Intel) and copies frames to NVIDIA for the external monitor. At the desk we
want NVIDIA to be the primary GPU (no cross-GPU copy); on battery we want Intel primary
so NVIDIA can power down (≈6 W vs ≈0 W). mutter only picks its primary GPU at login,
so this is a manual "switch, then log out" choice — this tool makes it one command.

A GNOME Quick Settings picker (like Power Mode) comes later and will drive this CLI.

## Goals

- `primary-gpu list` — show the GPUs, numbered, with model, role, connected outputs, and
  which is active / selected.
- `primary-gpu set <index>` — select a GPU by its number from `list`, then say to log out.
  (Revised 2026-12-04: no logout helper; the tool only prints that a logout is needed.)
- `primary-gpu status` — show the GPU GNOME is using now and the one it will use after
  the next login.
- `--json` on `list` and `status`, so the future extension can parse the output.

## Non-goals

- The GNOME extension itself (next project).
- Switching automatically on AC/monitor plug, X11, or testing on AMD hardware.
- Aliases (`set nvidia`, `set discrete`): GPUs are addressed by index only, by choice.
- Forcing switches without a re-login (mutter can't).

## Anti-goals

- Never leave the system without a working desktop: the udev tag is only a preference,
  mutter falls back if the preferred GPU fails.
- Never run the logout, or anything other than the file write, as root.

## Approaches considered (for "active now vs. after next login")

- **A. File timestamp vs. session start — chosen.** Simple, no extra install, works the
  same for the extension. Fooled only by hand-editing the rule file.
- B. Per-process GPU usage via DRM fdinfo — rejected: heuristic, both GPUs show activity
  with HDMI connected, differs per driver.
- C. Login-time snapshot via autostart — rejected: an extra moving part that silently
  breaks status if it doesn't run.

## Design

**Language/layout.** Python 3, standard library only. Package `primary_gpu` under `src/`,
console entry point `primary-gpu` via `pyproject.toml`. Venv in `.venv/`;
`requirements.txt` holds test dependencies (pytest). Repo at `~/repos/primary-gpu`.

**GPU discovery.** Enumerate `/sys/class/drm/card[0-9]*` (not connectors). For each:
PCI address, kernel driver (`device/driver` symlink), PCI vendor/device ids, `boot_vga`
flag, connected connectors (`cardN-*/status`). The sysfs root is injectable for tests.

**Naming (same in CLI and future extension).** Each GPU is shown as

```
<index>  <model> · <role>
```

- *index*: 1-based, GPUs sorted by PCI address, so stable across reboots. It is the
  only way to address a GPU on the command line (`set 2`). No aliases.
- *model*: from `/usr/share/hwdata/pci.ids` (stdlib parser): short vendor name
  (`NVIDIA`, `Intel`, `AMD`, else the database vendor name) + the text inside `[...]`
  of the device name if present, else the device name. E.g.
  `NVIDIA Corporation GA107GLM [RTX A1000 6GB Laptop GPU]` → `NVIDIA RTX A1000 6GB Laptop GPU`.
  Fallback when not found: `<vendor-id>:<device-id>`.
- *role*: `discrete` if udev tagged the card `switcheroo-discrete-gpu` (set by
  switcheroo-control's rules, which also tell an AMD APU from a Radeon dGPU);
  `virtual` for VM display drivers (`virtio_gpu`, `qxl`, `bochs`, `vmwgfx`,
  `cirrus`); otherwise `integrated`. Read from `/run/udev/data/c226:<minor>`
  (injectable for tests).

Examples:

```
$ primary-gpu list
  1  Intel Iris Xe Graphics · integrated             eDP-1
  2  NVIDIA RTX A1000 6GB Laptop GPU · discrete      HDMI-A-1   ● active

(VM with two identical cards)
  1  NVIDIA RTX 3070 · discrete
  2  NVIDIA RTX 3070 · discrete                                 ● active
```

**Single GPU.** `list` and `status` work normally; `set` prints that there is only one
GPU and exits 0 without writing anything. The extension will hide itself.

**The rule.** `/etc/udev/rules.d/61-primary-gpu.rules`:

```
# Managed by primary-gpu. Do not edit by hand.
# active-at-login: 0000:00:02.0
SUBSYSTEM=="drm", KERNEL=="card*", KERNELS=="0000:01:00.0", TAG+="mutter-device-preferred-primary"
```

Matched by PCI address: stable across reboots (unlike `cardN`) and unambiguous even
when two GPUs share a driver or model. If the rule names an address that no longer
exists, `list`/`status` warn about it.
No rule file = no preference = GNOME uses the `boot_vga` GPU.

**Active vs. next login (approach A).**
- *configured* = GPU named in the rule (or boot_vga GPU if no file).
- *session start* = start time of the current user's `gnome-shell` process
  (`/proc/<pid>/stat` starttime + boot time).
- If the file's mtime is older than session start, *active* = *configured*.
- Otherwise the file changed during this session; *active* = the `active-at-login`
  line. `set` writes that line: if the file is older than session start it records the
  then-configured GPU, otherwise it keeps the existing line. This handles
  `set 2` → `set 1` in one session correctly (no pending change shown).
- No gnome-shell found (e.g. run over SSH/TTY): *active* reported as unknown.

**set.** Runs as the user. Validates the index against `list`. If it's already configured,
says so and exits 0. Otherwise it writes the new rule to a temp file and, via `sudo`,
installs it (`install -m 644`) and runs `udevadm control --reload` +
`udevadm trigger --subsystem-match=drm`. The elevation command is one function so the
extension work can swap in `pkexec` + polkit policy. Then prints
"Log out and back in to apply." (or "Takes effect at your next GNOME login." outside a
GNOME session, or "no logout needed" when switching back to the GPU already in use).
It never logs out by itself.

**Output.** Human-readable by default, e.g.

```
$ primary-gpu status
Active now:    1  Intel Iris Xe Graphics · integrated
After login:   2  NVIDIA RTX A1000 6GB Laptop GPU · discrete   ← log out to apply
```

`--json` emits the same data as an object for the extension.
Exit codes: 0 ok, 1 bad usage / unknown index, 2 privileged step failed or cancelled.

**Tests.** pytest against a fake sysfs tree and a temp rule path (tmp_path); covers
discovery, model/role naming, index ordering, single-GPU and duplicate-model cases, rule write/parse, the active/pending logic including the
double-switch case, and CLI output. `sudo` is stubbed; no root needed.

## Left to the builder

Module split, exact wording of messages, how the tool is put on PATH
(e.g. symlink into `~/.local/bin`), README content.
