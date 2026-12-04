# primary-gpu

Choose which GPU GNOME (mutter, Wayland) uses as its **primary** GPU on a laptop with more
than one.

On a hybrid laptop the internal panel is usually wired to the integrated GPU and the HDMI
port to the discrete one. GNOME composites on the boot GPU and copies frames to the other
one for the external monitor. At a desk you may prefer the discrete GPU as primary (no
cross-GPU copy); on battery you want the integrated one so the discrete GPU can power down.
mutter only picks its primary GPU at login, so switching means: select, then log out.

It works by writing one udev rule that tags the chosen GPU with
`mutter-device-preferred-primary`. It's only a preference: if that GPU fails, GNOME falls
back to the default one.

## Setup

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
ln -s "$PWD/.venv/bin/primary-gpu" ~/.local/bin/primary-gpu
```

Python standard library only; `requirements.txt` just adds pytest and installs the package
in editable mode.

## Usage

```console
$ primary-gpu list
* 1  Intel Iris Xe Graphics · integrated   eDP-1   [active]
  2  NVIDIA RTX A1000 6GB Laptop GPU · discrete   HDMI-A-1

$ primary-gpu set 2
Selected: 2  NVIDIA RTX A1000 6GB Laptop GPU · discrete
Log out and back in to apply.

$ primary-gpu status
Active now:    1  Intel Iris Xe Graphics · integrated
After login:   2  NVIDIA RTX A1000 6GB Laptop GPU · discrete   (log out to apply)
```

- `*` marks the selected GPU (used after the next login), `[active]` the one in use now.
- GPUs are addressed by their index, ordered by PCI address (stable across reboots).
- `set` never logs you out; it tells you when a logout is needed.
- `list --json` / `status --json` print the same machine-readable document.
- `set` installs `/etc/udev/rules.d/61-primary-gpu.rules` and reloads udev in one privileged
  call, using `sudo` (one password prompt). `set N --pkexec` uses GNOME's password dialog
  instead; the dialog names `/usr/bin/sh` because the steps run through the system shell.

Exit codes: 0 ok, 1 bad usage or unknown index, 2 the privileged step failed, 3 cancelled.

## GNOME extension

A Quick Settings tile, like **Power Mode**, for GNOME Shell 51:

- collapsed: **GPU** with the GPU in use now; while a change waits for logout it shows
  `<GPU> → at login`. The tile is highlighted while the discrete GPU drives the desktop.
- expanded: every GPU with the same labels as `primary-gpu list`, a check on the one used
  after the next login, and **Log Out…** while a change is pending.
- picking a GPU runs `primary-gpu set N --pkexec`: GNOME asks for your password **every
  time**. The dialog says it wants to run `/usr/bin/sh` as the super user — that's the one
  privileged call that installs the rule and reloads udev. Cancelling changes nothing.

It only displays and calls the CLI, so the CLI must be installed at
`~/.local/bin/primary-gpu` (see Setup); GNOME Shell's PATH doesn't include `~/.local/bin`.

### Install

```bash
U=primary-gpu@iamjustanotherdev.github.io
ln -sfn "$PWD/extension" ~/.local/share/gnome-shell/extensions/$U
# log out and back in (Wayland only discovers new extensions at login), then:
gnome-extensions enable $U
```

### Develop

```bash
gjs -m tests/extension/model.test.js     # view-model tests
dbus-run-session gnome-shell --devkit    # nested shell, no logout needed
journalctl --user -b -g primary-gpu      # extension errors from the real session
```

### Uninstall

```bash
gnome-extensions disable primary-gpu@iamjustanotherdev.github.io
rm ~/.local/share/gnome-shell/extensions/primary-gpu@iamjustanotherdev.github.io
```

## Undo

```bash
sudo rm /etc/udev/rules.d/61-primary-gpu.rules
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=drm
```

Then log out and back in.

## Tests

```bash
.venv/bin/pytest
gjs -m tests/extension/model.test.js
```

Tests run against a fake sysfs/udev/proc tree; they need no root and never log you out.
