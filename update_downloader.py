"""Update source packages and local download tools without losing working copies."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def run(args, *, capture=False):
    return subprocess.run(args, cwd=ROOT, text=True, capture_output=capture, check=False)


def version(args):
    result = run(args, capture=True)
    if result.returncode:
        raise RuntimeError((result.stderr or result.stdout or 'Version check failed').strip())
    lines = result.stdout.strip().splitlines()
    if not lines:
        raise RuntimeError('Version check returned no version')
    return lines[-1].strip()


def update_gallery(exe, installed_version):
    """Use a temporary executable so failed self-updates cannot damage the installed tool."""
    current = version([str(exe), '--version'])
    if installed_version and current == installed_version:
        print(f'{exe.relative_to(ROOT)}: gallery-dl {current} matches the updated Python package; no executable update needed.', flush=True)
        return True
    print(f'{exe.relative_to(ROOT)}: gallery-dl {current}; checking for an executable update.', flush=True)
    try:
        with tempfile.TemporaryDirectory(prefix='gallery-update-', dir=exe.parent) as folder:
            candidate = Path(folder) / 'gallery-dl.exe'
            shutil.copy2(exe, candidate)
            result = run([str(candidate), '--config-ignore', '-U'])
            if result.returncode:
                raise RuntimeError('gallery-dl executable update failed')
            updated = version([str(candidate), '--version'])
            if installed_version and updated != installed_version:
                raise RuntimeError(f'executable version {updated} does not match Python package {installed_version}')
            if updated != current:
                os.replace(candidate, exe)
                print(f'Updated {exe.relative_to(ROOT)}: {current} -> {updated}.', flush=True)
            else:
                print(f'{exe.relative_to(ROOT)} is already up to date ({current}).', flush=True)
        return True
    except (OSError, RuntimeError) as exc:
        print(f'Could not update {exe.relative_to(ROOT)}: {exc}. The existing executable was kept.', flush=True)
        print('Check your VPN/network and any HTTP_PROXY, HTTPS_PROXY or ALL_PROXY settings, then retry. '
              'The standalone updater contacts the gallery-dl release service; FetchPilot proxy settings do not control it.', flush=True)
        return False


def main():
    failures = []
    print('Updating Python packages (yt-dlp and gallery-dl)...', flush=True)
    result = run([sys.executable, '-m', 'pip', 'install', '--upgrade',
                  'yt-dlp[default]', 'gallery-dl>=1.32.22,<2'])
    packages_updated = result.returncode == 0
    if not packages_updated:
        failures.append('Python packages')
        print('Python package update failed; continuing with installed executables.', flush=True)
    for path in (ROOT / 'tools' / 'yt-dlp.exe', ROOT / 'dist' / 'FetchPilot' / 'tools' / 'yt-dlp.exe'):
        if path.is_file():
            print(f'Updating {path.relative_to(ROOT)}...', flush=True)
            if run([str(path), '-U']).returncode:
                failures.append(str(path.relative_to(ROOT)))
    installed = None
    try:
        if packages_updated:
            installed = version([sys.executable, '-m', 'gallery_dl', '--version'])
            print(f'Updated Python gallery-dl version: {installed}', flush=True)
    except (OSError, RuntimeError) as exc:
        failures.append('gallery-dl package version check')
        print(f'Could not check the Python gallery-dl version: {exc}', flush=True)
    for path in (ROOT / 'tools' / 'gallery-dl.exe', ROOT / 'dist' / 'FetchPilot' / 'tools' / 'gallery-dl.exe'):
        if path.is_file():
            try:
                if not update_gallery(path, installed): failures.append(str(path.relative_to(ROOT)))
            except (OSError, RuntimeError) as exc:
                failures.append(str(path.relative_to(ROOT)))
                print(f'Could not check {path.relative_to(ROOT)}: {exc}', flush=True)
    if failures:
        print('Update incomplete: ' + ', '.join(failures) + '. Successfully updated components are retained.', flush=True)
        return 1
    print('Update complete for installed packages and local tools. PATH-only tools are not modified.', flush=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
