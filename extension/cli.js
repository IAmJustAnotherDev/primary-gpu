// Finding and running the primary-gpu command, always asynchronously.
import Gio from 'gi://Gio';
import GLib from 'gi://GLib';

/** GNOME Shell's PATH doesn't include ~/.local/bin, so look there first. */
export function findCli() {
    const candidates = [
        GLib.build_filenamev([GLib.get_home_dir(), '.local', 'bin', 'primary-gpu']),
        GLib.find_program_in_path('primary-gpu'),
    ];
    return candidates.find(p => p && GLib.file_test(p, GLib.FileTest.IS_EXECUTABLE)) ?? null;
}

/**
 * Run `path args...` and collect its output.
 * @returns {Promise<{exitCode: number, stdout: string, stderr: string}>}
 */
export function runCli(path, args, cancellable) {
    return new Promise((resolve, reject) => {
        let proc;
        try {
            proc = Gio.Subprocess.new([path, ...args],
                Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_PIPE);
        } catch (e) {
            reject(e);
            return;
        }
        proc.communicate_utf8_async(null, cancellable, (p, result) => {
            try {
                const [, stdout, stderr] = p.communicate_utf8_finish(result);
                resolve({exitCode: p.get_exit_status(), stdout: stdout ?? '', stderr: stderr ?? ''});
            } catch (e) {
                reject(e);
            }
        });
    });
}
