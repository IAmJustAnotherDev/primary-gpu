// The Quick Settings tile: shows `primary-gpu status --json`, switches with `set N --pkexec`.
import Gio from 'gi://Gio';
import GObject from 'gi://GObject';

import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PopupMenu from 'resource:///org/gnome/shell/ui/popupMenu.js';
import * as SystemActions from 'resource:///org/gnome/shell/misc/systemActions.js';
import {QuickMenuToggle, SystemIndicator} from 'resource:///org/gnome/shell/ui/quickSettings.js';

import {findCli, runCli} from './cli.js';
import {parseStatus, viewModel} from './model.js';

const ICON = 'video-display-symbolic';
const EXIT_OK = 0;
const EXIT_CANCELLED = 3;

const GpuToggle = GObject.registerClass(
class GpuToggle extends QuickMenuToggle {
    _init() {
        super._init({title: 'GPU', iconName: ICON, toggleMode: false});
        this.menu.setHeader(ICON, 'GPU');
        this._section = new PopupMenu.PopupMenuSection();
        this.menu.addMenuItem(this._section);
        // The tile body only opens the list; switching always goes through a menu item.
        this.connect('clicked', () => this.menu.open());
    }

    /** @param view from model.viewModel; onPick(index) runs when a GPU item is activated */
    render(view, onPick) {
        this.subtitle = view.subtitle;
        this.checked = view.highlighted;
        this._section.removeAll();
        this._gpuItems = [];

        for (const item of view.items) {
            const menuItem = new PopupMenu.PopupMenuItem(item.label);
            menuItem.setOrnament(item.checked ? PopupMenu.Ornament.CHECK : PopupMenu.Ornament.NO_DOT);
            menuItem.setSensitive(item.activatable);
            if (item.activatable)
                menuItem.connect('activate', () => onPick(item.index));
            this._gpuItems.push([menuItem, item.activatable]);
            this._section.addMenuItem(menuItem);
        }

        if (view.notice) {
            const notice = new PopupMenu.PopupMenuItem(view.notice);
            notice.setSensitive(false);
            this._section.addMenuItem(notice);
        }

        if (view.showLogout) {
            this._section.addMenuItem(new PopupMenu.PopupSeparatorMenuItem());
            const logout = new PopupMenu.PopupMenuItem('Log Out…');
            logout.connect('activate', () => SystemActions.getDefault().activateLogout());
            this._section.addMenuItem(logout);
        }
    }

    /**
     * Grey out the GPU items in place while a switch runs. Never rebuild here: this is
     * called from an item's 'activate' handler, and destroying that item mid-signal
     * stops GNOME from closing the menu.
     */
    setBusy(busy) {
        for (const [menuItem, activatable] of this._gpuItems ?? [])
            menuItem.setSensitive(activatable && !busy);
    }
});

export const GpuIndicator = GObject.registerClass(
class GpuIndicator extends SystemIndicator {
    _init() {
        super._init();
        this._toggle = new GpuToggle();
        this.quickSettingsItems.push(this._toggle);
        this._cancellable = new Gio.Cancellable();
        this._destroyed = false;
        this._busy = false;       // a CLI call is running
        this._queued = false;     // a refresh was asked for while busy
        this.refresh();
    }

    refresh() {
        if (this._busy) {
            this._queued = true;
            return;
        }
        this._run(async () => {
            const cli = findCli();
            if (!cli)
                return viewModel({notFound: true});
            const {exitCode, stdout, stderr} = await runCli(cli, ['status', '--json'], this._cancellable);
            if (exitCode !== EXIT_OK) {
                console.error(`primary-gpu: status failed (${exitCode}): ${stderr}`);
                return viewModel({error: stderr});
            }
            return viewModel({status: parseStatus(stdout)});
        });
    }

    _pick(index) {
        if (this._busy)
            return;
        this._toggle.setBusy(true);
        this._run(async () => {
            const cli = findCli();
            if (!cli)
                return viewModel({notFound: true});
            const {exitCode, stderr} = await runCli(
                cli, ['set', String(index), '--pkexec'], this._cancellable);
            if (exitCode !== EXIT_OK && exitCode !== EXIT_CANCELLED)
                Main.notifyError('Primary GPU', stderr.trim() || 'primary-gpu set failed');
            this._queued = true;  // show the result of the switch
            return null;
        });
    }

    /** Runs one CLI job at a time; renders its view (if any), then a queued refresh. */
    async _run(job) {
        this._busy = true;
        let view = null;
        try {
            view = await job();
        } catch (e) {
            if (this._destroyed || e.matches?.(Gio.IOErrorEnum, Gio.IOErrorEnum.CANCELLED))
                return;
            console.error(`primary-gpu: ${e.message}`);
            view = viewModel({error: e.message});
        }
        if (this._destroyed)
            return;
        this._busy = false;
        if (view)
            this._view = view;
        if (this._view)
            this._render();
        if (this._queued) {
            this._queued = false;
            this.refresh();
        }
    }

    _render() {
        this._toggle.render(this._view, index => this._pick(index));
    }

    destroy() {
        this._destroyed = true;
        this._cancellable.cancel();
        this.quickSettingsItems.forEach(item => item.destroy());
        super.destroy();
    }
});
