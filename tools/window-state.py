#!/usr/bin/env python3
"""One-shot, read-only X11 diagnostics for FusionVRM windows (no polling)."""
import re
import shutil
import subprocess
import sys


def run(*args):
    result = subprocess.run(args, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=5, check=False)
    return result.stdout.strip()


def main():
    if not shutil.which('xprop') or not shutil.which('xwininfo'):
        sys.exit('Install x11-utils (xprop and xwininfo) first.')
    root = run('xprop', '-root', '_NET_CLIENT_LIST_STACKING', '_NET_ACTIVE_WINDOW')
    print(root)
    tree = run('xwininfo', '-root', '-tree')
    windows = {}
    for line in tree.splitlines():
        match = re.match(r'\s*(0x[0-9a-fA-F]+)\s+"(FusionVRM[^"\n]*)"', line)
        if match:
            windows[match.group(1)] = match.group(2)
    if not windows:
        print('No FusionVRM windows found in the X11 tree.')
    for xid, name in windows.items():
        print(f'\n=== {xid} {name} ===')
        print(run('xprop', '-id', xid, 'WM_TRANSIENT_FOR', 'WM_CLIENT_LEADER',
                  'WM_HINTS', 'WM_STATE', '_NET_WM_WINDOW_TYPE', '_NET_WM_STATE',
                  '_NET_WM_DESKTOP', '_NET_WM_USER_TIME'))
        print(run('xwininfo', '-id', xid))


if __name__ == '__main__':
    main()
