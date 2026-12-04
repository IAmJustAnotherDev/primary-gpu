import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';

import {GpuIndicator} from './toggle.js';

export default class PrimaryGpuExtension extends Extension {
    enable() {
        this._indicator = new GpuIndicator();
        const quickSettings = Main.panel.statusArea.quickSettings;
        quickSettings.addExternalIndicator(this._indicator);
        // Refresh every time Quick Settings opens, so terminal changes show up too.
        this._menuSignal = quickSettings.menu.connect('open-state-changed', (_menu, open) => {
            if (open)
                this._indicator.refresh();
        });
    }

    disable() {
        Main.panel.statusArea.quickSettings.menu.disconnect(this._menuSignal);
        this._menuSignal = null;
        this._indicator.destroy();
        this._indicator = null;
    }
}
