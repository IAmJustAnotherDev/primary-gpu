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

## Undo

```bash
sudo rm /etc/udev/rules.d/61-primary-gpu.rules
sudo udevadm control --reload && sudo udevadm trigger --subsystem-match=drm
```

Then log out and back in.

## Tests

```bash
.venv/bin/pytest
```

Tests run against a fake sysfs/udev/proc tree; they need no root and never log you out.
