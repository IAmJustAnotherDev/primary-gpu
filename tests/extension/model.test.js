// Run with: gjs -m tests/extension/model.test.js
import System from 'system';

import {parseStatus, viewModel} from '../../extension/model.js';

let failures = 0;
function test(name, fn) {
    try {
        fn();
        print(`ok   ${name}`);
    } catch (e) {
        failures++;
        print(`FAIL ${name}\n     ${e.message}`);
    }
}
function eq(actual, expected) {
    const a = JSON.stringify(actual), b = JSON.stringify(expected);
    if (a !== b)
        throw new Error(`expected ${b}, got ${a}`);
}
function throws(fn) {
    try {
        fn();
    } catch {
        return;
    }
    throw new Error('expected an exception');
}

const INTEL = {
    index: 1, pci: '0000:00:02.0', card: 'card1', driver: 'i915',
    model: 'Intel Iris Xe Graphics', role: 'integrated',
    label: '1  Intel Iris Xe Graphics · integrated', boot_vga: true, outputs: ['eDP-1'],
};
const NVIDIA = {
    index: 2, pci: '0000:01:00.0', card: 'card0', driver: 'nvidia',
    model: 'NVIDIA RTX A1000 6GB Laptop GPU', role: 'discrete',
    label: '2  NVIDIA RTX A1000 6GB Laptop GPU · discrete', boot_vga: false, outputs: ['HDMI-A-1'],
};
const LAPTOP = {gpus: [INTEL, NVIDIA], warnings: [], rule_needs_rewrite: false};

test('nothing pending, intel active', () => {
    const v = viewModel({status: {...LAPTOP, active: 1, configured: 1, pending: false}});
    eq(v.subtitle, 'Intel Iris Xe Graphics');
    eq(v.highlighted, false);
    eq(v.showLogout, false);
    eq(v.notice, null);
    eq(v.items.map(i => [i.index, i.label, i.checked, i.activatable]), [
        [1, INTEL.label, true, false],
        [2, NVIDIA.label, false, true],
    ]);
});

test('pending switch to nvidia', () => {
    const v = viewModel({status: {...LAPTOP, active: 1, configured: 2, pending: true}});
    eq(v.subtitle, 'NVIDIA RTX A1000 6GB Laptop GPU → at login');
    eq(v.showLogout, true);
    eq(v.highlighted, false);
    eq(v.items.map(i => i.checked), [false, true]);
});

test('nvidia active highlights', () => {
    const v = viewModel({status: {...LAPTOP, active: 2, configured: 2, pending: false}});
    eq(v.highlighted, true);
    eq(v.subtitle, 'NVIDIA RTX A1000 6GB Laptop GPU');
});

test('active unknown', () => {
    const v = viewModel({status: {...LAPTOP, active: null, configured: 2, pending: false}});
    eq(v.subtitle, 'NVIDIA RTX A1000 6GB Laptop GPU → at login');
    eq(v.showLogout, true);
    eq(v.highlighted, false);
});

test('single GPU', () => {
    const v = viewModel({status: {gpus: [INTEL], warnings: [], rule_needs_rewrite: false,
        active: 1, configured: 1, pending: false}});
    eq(v.subtitle, 'Intel Iris Xe Graphics');
    eq(v.items.map(i => [i.index, i.checked, i.activatable]), [[1, true, false]]);
});

test('rule needs rewrite', () => {
    const v = viewModel({status: {...LAPTOP, active: 1, configured: 1, pending: false,
        rule_needs_rewrite: true,
        warnings: ['rule names 0000:09:00.0, which is not present; GNOME will use the default GPU']}});
    eq(v.items[0].activatable, true);
    eq(v.notice.startsWith('rule names 0000:09:00.0'), true);
});

test('not found', () => {
    const v = viewModel({notFound: true});
    eq(v.subtitle, 'primary-gpu not found');
    eq(v.items, [{index: null, label: 'Install the primary-gpu command', checked: false, activatable: false}]);
    eq([v.highlighted, v.showLogout, v.notice], [false, false, null]);
});

test('error uses first line', () => {
    const v = viewModel({error: 'boom\ntrace'});
    eq(v.subtitle, 'Unavailable');
    eq(v.items, [{index: null, label: 'boom', checked: false, activatable: false}]);
    eq(viewModel({error: ''}).items[0].label, 'primary-gpu failed');
});

test('parseStatus rejects junk', () => {
    throws(() => parseStatus('not json'));
    throws(() => parseStatus('{}'));
    eq(parseStatus(JSON.stringify(LAPTOP)).gpus.length, 2);
});

if (failures > 0) {
    print(`${failures} failed`);
    System.exit(1);
}
print('all passed');
