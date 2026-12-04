// Pure functions: turn `primary-gpu status --json` into what the tile shows.
// No GNOME imports here, so it can be unit-tested with plain gjs.

const AT_LOGIN = ' → at login';

/** Parse the CLI's JSON; throws if it isn't the expected document. */
export function parseStatus(text) {
    const status = JSON.parse(text);
    if (!Array.isArray(status?.gpus))
        throw new Error('primary-gpu returned unexpected JSON');
    return status;
}

function messageView(subtitle, label) {
    return {
        subtitle,
        highlighted: false,
        items: [{index: null, label, checked: false, activatable: false}],
        notice: null,
        showLogout: false,
    };
}

/**
 * @param {{status?: object, notFound?: boolean, error?: string}} input
 * @returns {{subtitle: string, highlighted: boolean,
 *   items: {index: number|null, label: string, checked: boolean, activatable: boolean}[],
 *   notice: string|null, showLogout: boolean}}
 */
export function viewModel({status, notFound, error} = {}) {
    if (notFound)
        return messageView('primary-gpu not found', 'Install the primary-gpu command');
    if (!status)
        return messageView('Unavailable', (error ?? '').split('\n')[0].trim() || 'primary-gpu failed');

    const byIndex = new Map(status.gpus.map(g => [g.index, g]));
    const active = byIndex.get(status.active) ?? null;
    const configured = byIndex.get(status.configured) ?? null;
    const needsRewrite = Boolean(status.rule_needs_rewrite);
    const waitsForLogin = status.pending || active === null;

    let subtitle = '';
    if (waitsForLogin && configured)
        subtitle = configured.model + AT_LOGIN;
    else if (active)
        subtitle = active.model;

    return {
        subtitle,
        highlighted: active?.role === 'discrete',
        items: status.gpus.map(g => ({
            index: g.index,
            label: g.label,
            checked: g.index === status.configured,
            activatable: g.index !== status.configured || needsRewrite,
        })),
        notice: needsRewrite ? (status.warnings?.[0] ?? null) : null,
        showLogout: waitsForLogin,
    };
}
