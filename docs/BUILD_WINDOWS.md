# Run and build FetchPilot on Windows

Use one checkout for source development, running and compiling. The build targets Windows 10/11 x64 and 64-bit Python 3.11+ (3.12 or 3.13 recommended). It cannot cross-compile from Linux/macOS. No administrator access is normally needed. Open a normal PowerShell in the repository root, not in `dist`.

## First setup

1. Install [Python for Windows](https://www.python.org/downloads/windows/) with Tk and the `py` launcher.
2. Run `setup_windows.bat`. It creates `.venv` and installs runtime packages. Do not copy a virtual environment from another folder.
3. For a full executable build, obtain the following portable Windows x64 tools and put the actual executables (not shortcuts) in `tools/`. The builder also searches PATH and resolves symlinks if a local copy is missing. Prefer self-contained/static builds; DLL-dependent tools need additional files and are not automatically packaged.

| Required file | Official source / instructions |
|---|---|
| `yt-dlp.exe` | [Standalone x64 release](https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe) ([release checksums](https://github.com/yt-dlp/yt-dlp/releases)) |
| `gallery-dl.exe` | [Official gallery-dl releases](https://github.com/mikf/gallery-dl/releases) (Instagram images, videos and stories) |
| `ffmpeg.exe`, `ffprobe.exe` | [FFmpeg download page](https://ffmpeg.org/download.html#build-windows), [Gyan builds](https://www.gyan.dev/ffmpeg/builds/); extract both EXEs from a static build's `bin` folder |
| `deno.exe` | [Deno releases](https://github.com/denoland/deno/releases); extract the Windows x64 ZIP |

Use official publishers and verify release checksums/signatures where supplied. External binaries are not fetched or updated silently by the build. They remain ignored by Git. Source-mode video downloading uses the Python yt-dlp package and does not require the standalone yt-dlp executable. FFmpeg and Deno are video dependencies only.

If already installed via WinGet, use `where.exe ffmpeg`, `where.exe ffprobe`, `where.exe deno`, `where.exe yt-dlp` to locate them. If a PATH entry is merely a launcher or shim, copy the actual upstream portable executable into `tools/`. WinGet user-scope installations should be managed from a non-administrator terminal. If a proxy is necessary for pip or upstream downloads, configure that separately; FetchPilot's proxy settings govern its download engines, not the installer.

## Everyday workflow

| Action | Script / location |
|---|---|
| Install runtime dependencies | `setup_windows.bat` (once, or after requirements change) |
| Run latest Python code | `start_windows.bat` |
| Run all regression tests | `run_tests.bat` |
| Compile latest source | `build_windows.bat` |
| Launch latest compiled version | `run_compiled.bat` |
| Update yt-dlp | `update_downloader.bat` |
| Create source-mode desktop shortcut | `create_desktop_shortcut.bat` |

After editing code, test in source mode, close the app and double-click `build_windows.bat`. It installs build requirements (PyInstaller) into the same `.venv`, finds external tools, compiles a windowed one-directory build, includes the FetchPilot icon and assets, copies and version-checks the five media executables, and launches an isolated GUI smoke test. The smoke test uses temporary databases and does not read or change your real queues. The old successful output is kept until the new staged build passes the checks. Close all running copies before rebuilding; Windows can lock executables and supporting DLLs.

The result is `dist/FetchPilot/FetchPilot.exe`. Use `run_compiled.bat` or open that EXE. The source launcher always runs the current Python code, whereas the compiled launcher runs the last successful build. Rebuild whenever Python code, bundled packages or assets change. You do not need to run setup again after every code edit.

For developers who prefer PowerShell:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe build_windows.py
Start-Process .\dist\FetchPilot\FetchPilot.exe
```

The optional `build_windows.bat --app-only` builds without copying video tools, for file/website users or testing the packaging process. Video downloads then require external tools supplied later next to the executable or via PATH. `--skip-smoke-test` is available for unattended builds without a GUI; it is not recommended for a normal desktop build.

## Output layout and distribution

```text
FetchPilot/                 # Git checkout and local source app
  .venv/                    # ignored, installed Python packages
  tools/                    # ignored binaries; README is tracked
  assets/                   # tracked source assets
  app.py                    # tracked source
  build_windows.bat         # tracked build launcher
  build_windows.py          # tracked build definition
  build/                    # ignored, PyInstaller work/spec/staging
  dist/                     # ignored, compiled output
    FetchPilot/
      FetchPilot.exe
      _internal/            # Python runtime, packages and bundled assets
      tools/                # external video tools (full build)
```

The one-directory build does not require an installed Python interpreter on the destination Windows PC. It does require the full output folder, including `_internal` and `tools`. Do not distribute only `FetchPilot.exe`. A GitHub Release can contain a ZIP of that folder, after meeting upstream license/notice/source-distribution obligations. The build copies FetchPilot's license and third-party project notices, but those notices alone are not necessarily sufficient for redistribution of FFmpeg, yt-dlp, Deno or bundled Python packages. See [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md). This source archive does not contain a precompiled EXE or third-party executables.

`.gitignore` keeps `build/`, `dist/`, `.venv/`, generated spec files and portable binaries out of the public source repo. Keep downloads outside the project. Run `git status --short --ignored` and `git diff --cached --stat` before committing. Ignoring files does not remove previously tracked files or history.

Both modes use the existing `%LOCALAPPDATA%\VideoQueue` directory, so no queue migration is needed. Never run both modes simultaneously. Keep partial downloads and website manifests; do not put them inside `dist` because successful rebuilds replace that folder. Existing overrides for FFmpeg/Deno still work; clear a stale absolute override to use the portable tool in the new build.

## Troubleshooting

- Missing tools: put actual `.exe` files under `tools/`, or ensure PATH points to working executables. Use `tools\yt-dlp.exe --version`, `tools\ffmpeg.exe -version`, `tools\ffprobe.exe -version`, `tools\deno.exe --version` to check local copies. The build reports missing tools before replacing the old distribution.
- Build or smoke-test fails: run the Python build command above in PowerShell to see errors. Close running compiled apps and check that the folder is writable. If a build leaves `dist/FetchPilot.previous`, inspect it and restore/move it before the next build. If the GUI fails to start, test source mode first.
- Compiled video downloads fail: verify `dist/FetchPilot/tools/yt-dlp.exe` exists, and use Video settings > Check dependencies. Source-mode video downloading uses `python -m yt_dlp`; frozen mode invokes standalone yt-dlp rather than recursively launching FetchPilot.exe.
- `update_downloader.bat` updates the venv packages and standalone copies in source `tools` and compiled `dist/FetchPilot/tools` if present. It skips a gallery-dl executable when its version already matches the freshly updated Python package; otherwise it attempts its self-update on a temporary copy and keeps the original if that fails. The script reports components that could not be updated. PATH-only tools are not changed. A future rebuild copies source tools again, so keep them current. Gallery-dl's executable updater contacts Codeberg; if it reports a connection error, check the VPN/network and the `HTTP_PROXY`, `HTTPS_PROXY`, and `ALL_PROXY` environment settings. FetchPilot's own proxy settings do not control this script. A completed pip update alone does not update the standalone executable.
- The compiled app is unsigned. Windows SmartScreen may show a warning; verify provenance and do not disable system security. For public binary releases, consider signing and test on a clean Windows x64 machine without Python installed.

Technical references: [PyInstaller runtime paths](https://pyinstaller.org/en/stable/runtime-information.html), [external process DLL handling](https://pyinstaller.org/en/stable/common-issues-and-pitfalls.html), [yt-dlp upstream installation](https://github.com/yt-dlp/yt-dlp).
