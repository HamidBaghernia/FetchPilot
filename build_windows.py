"""Build a portable Windows x64 onedir release from the current source checkout."""
from pathlib import Path
import argparse
import os
import platform
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
TOOLS = ('yt-dlp', 'gallery-dl', 'ffmpeg', 'ffprobe', 'deno')


def find_tools(root=ROOT):
    found = {}
    for name in TOOLS:
        local = root / 'tools' / (name + '.exe')
        path = local if local.is_file() else shutil.which(name + '.exe')
        if path:
            found[name] = Path(path).resolve()
    return found


def pyinstaller_args(root=ROOT):
    return [sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean',
            '--onedir', '--windowed', '--name', 'FetchPilot',
            '--icon', str(root / 'assets' / 'fetchpilot.ico'),
            '--add-data', str(root / 'assets') + ':assets',
            '--add-data', str(root / 'downloader_plugins') + ':downloader_plugins',
            '--hidden-import', 'socks', '--exclude-module', 'yt_dlp', '--exclude-module', 'gallery_dl',
            '--distpath', str(root / 'build' / 'staging'),
            '--workpath', str(root / 'build' / 'pyinstaller'),
            '--specpath', str(root / 'build'), str(root / 'app.py')]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--app-only', action='store_true', help='Build GUI without copying external video tools (for CI or file/website use).')
    parser.add_argument('--skip-smoke-test', action='store_true', help='Skip GUI smoke test on an unattended machine.')
    args = parser.parse_args()
    if sys.platform != 'win32' or platform.machine().lower() not in ('amd64', 'x86_64') or sys.maxsize <= 2**32:
        parser.error('Build requires Windows x64 and 64-bit Python 3.11+.')
    if sys.version_info < (3, 11):
        parser.error('Python 3.11+ required.')
    tools = {} if args.app_only else find_tools()
    missing = set(TOOLS) - tools.keys() if not args.app_only else set()
    if missing:
        parser.error('Missing: ' + ', '.join(sorted(missing)) + '. See docs/BUILD_WINDOWS.md; place portable executables in tools/ or on PATH.')
    subprocess.run(pyinstaller_args(), cwd=ROOT, check=True)
    stage = ROOT / 'build' / 'staging' / 'FetchPilot'
    exe = stage / 'FetchPilot.exe'
    if not exe.is_file():
        raise RuntimeError('Expected executable not generated.')
    target_tools = stage / 'tools'
    target_tools.mkdir(exist_ok=True)
    for name, source in tools.items():
        target = target_tools / (name + '.exe')
        print(f'Copying {source} -> {target}', flush=True)
        shutil.copy2(source, target)
        # Check that the copied binary is usable (not just a PATH shim).
        subprocess.run([str(target), '-version' if name in ('ffmpeg', 'ffprobe') else '--version'], cwd=stage, check=True, timeout=30)
    for name in ('README.md', 'LICENSE', 'THIRD_PARTY_NOTICES.md'):
        shutil.copy2(ROOT / name, stage / name)
    if not args.skip_smoke_test:
        subprocess.run([str(exe), '--smoke-test'], cwd=stage, check=True, timeout=60)
    dist = ROOT / 'dist' / 'FetchPilot'
    dist.parent.mkdir(exist_ok=True)
    # Keep the prior build until the new one has passed all requested checks.
    backup = ROOT / 'dist' / 'FetchPilot.previous'
    if backup.exists():
        raise RuntimeError(f'Remove or move {backup} before rebuilding.')
    if dist.exists():
        dist.rename(backup)
    try:
        stage.rename(dist)
    except OSError:
        if backup.exists() and not dist.exists():
            backup.rename(dist)
        raise
    if backup.exists():
        shutil.rmtree(backup)
    print(f'Build successful: {dist / "FetchPilot.exe"}')
    print('Distribute the whole folder, not only the EXE. Review upstream redistribution licenses first.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
        print(f'Build failed: {exc}', file=sys.stderr)
        sys.exit(1)
