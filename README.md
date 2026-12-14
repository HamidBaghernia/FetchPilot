<p align="center">
  <img src="assets/fetchpilot-256.png" alt="FetchPilot icon" width="112">
</p>

<h1 align="center">FetchPilot</h1>
<p align="center"><strong>Universal Download Manager</strong><br>Download. Resume. Schedule. Archive.</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-2.3.3-blue" alt="Version 2.3.3">
  <img src="https://img.shields.io/badge/Python-3.11%2B-blue" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license">
  <img src="https://img.shields.io/badge/platform-Windows%20first-lightgrey" alt="Windows first">
</p>

FetchPilot is a Python desktop download manager with three independent engines for YouTube videos, direct HTTP(S) files, and offline website archives. It combines persistent queues, configurable parallel jobs, proxy support, pause/resume, and weekly download windows in a single Tkinter interface.

**Current release:** 2.3.3 (source distribution). Windows 10/11 is the primary target; Linux and macOS can run the Python source with Tk installed. A compiled EXE is not included; the repository contains a Windows build script.

## Features

| Feature | Videos | Files | Websites |
| --- | :---: | :---: | :---: |
| Persistent queue, pause/resume, retries | Yes | Yes | Yes |
| Independent concurrency, proxy, destination | Yes | Yes | Yes |
| Weekly schedules and overnight windows | Yes | Yes | Yes |
| Drag-to-reorder and sortable columns | Yes | Yes | Yes |
| Duplicate protection | Yes | Yes | Yes |
| Quality cap (720p default) | Yes | — | — |
| Browser-cookie authentication | Yes | — | — |
| Offline links and incremental site revisions | — | — | Yes |

- Videos: powered by yt-dlp, with FFmpeg for merging audio/video and Deno for supported JavaScript challenges. Only individual video links are supported, not playlist expansion.
- Files: direct HTTP(S) transfers with range requests and validator-aware resume; server support is required for partial continuation.
- Websites: same-host crawling by default, optional subdomains, sitemap discovery, robots.txt checks, crawl limits, local HTML/CSS links and persistent per-site manifests. Primarily for static and server-rendered sites, not a browser-based SPA archiver.

## Quick start on Windows

1. Download or clone this repository into a writable directory. GitHub's **Code → Download ZIP** option works without Git. Extract before running scripts.
2. Install [Python 3.11 or newer](https://www.python.org/downloads/windows/) with Tk and the `py` launcher. Python 3.12 or 3.13 is recommended.
3. Run `setup_windows.bat` to create `.venv` and install the Python dependencies.
4. For video downloads, install FFmpeg (including FFprobe) and Deno from a **normal, non-administrator** PowerShell if possible:

   ```powershell
   winget install --id Gyan.FFmpeg --exact
   winget install --id DenoLand.Deno --exact
   ```

   If WinGet is unavailable, download from [FFmpeg Windows builds](https://www.gyan.dev/ffmpeg/builds/) and [Deno](https://docs.deno.com/runtime/getting_started/installation/). Place `ffmpeg.exe`, `ffprobe.exe` and `deno.exe` in `tools/`, or make them available on PATH. Restart terminals after changing PATH. These tools are not bundled and are not needed for file or website transfers.
5. Run `start_windows.bat`. Optionally run `create_desktop_shortcut.bat` to create a branded desktop shortcut.
6. Configure the relevant settings tab before adding URLs. **Video proxy defaults to the Begzar HTTP preset** (`127.0.0.1:2081`); if you do not use Begzar, choose Direct / tunnel, System / environment, or your own proxy. File and website proxy defaults are Direct. Direct cannot bypass a system-wide tunnel.

### Build a Windows executable

Keep source and local executable in one folder. After setup, place the standalone `yt-dlp.exe`, `ffmpeg.exe`, `ffprobe.exe` and `deno.exe` in `tools/` (or install portable tools on PATH). Double-click `build_windows.bat` to install build requirements, compile and smoke-test a new executable. Run `run_compiled.bat` to open it. After code changes, test with `start_windows.bat`, close the app, and rebuild. The output is `dist/FetchPilot/FetchPilot.exe`; distribute the entire folder, not only the EXE. All local binaries and build output are ignored by Git.

**[Full Windows build and development guide](docs/BUILD_WINDOWS.md)** · `run_tests.bat` runs the regression suite.

### Linux / macOS (source)

Install Python 3.11+, Tk for your Python installation, and optionally FFmpeg/FFprobe and Deno for videos. On Debian/Ubuntu, Tk is commonly available through `python3-tk`.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Native macOS behavior is not verified. Windows-specific batch scripts are not needed on these platforms.

## Usage

1. Open the **Video downloads**, **File downloads** or **Website downloads** tab.
2. Paste URLs (one per line) or import a TXT file. The supplied `example_urls.txt` contains a placeholder; replace `VIDEO_ID` with a video you are authorized to save.
3. Set the number of parallel downloads and click **Start / resume all**. Change each engine's settings independently.
4. Click headers to sort; use **Queue order** to clear sorting and drag rows to change scheduling priority.
5. Configure weekly time windows under **Schedules** for all three engines (each has its own controls and Save schedule button). The app must remain open and the computer awake.
6. In **Website downloads**, select a website to see its individual discovered resources in the resizable lower table. It refreshes automatically, shows current and queued resources first, and supports status filters, search, pagination and copying URLs.
7. For a website mirror, use **Open offline website** to browse the saved pages or **Revise / update selected** to check for updated/new content. Keep `.vq-mirror` for resuming and updating.

See the [complete user guide](docs/USER_GUIDE.md) for proxy setup, authentication, resume behavior, crawl limits and troubleshooting.

## Upgrading from VideoQueue / FetchPilot

Pause active queues, close the application, and back up your project, app-data directory, and partial downloads. Replace the old source files with this release, including `assets/`. Keep existing data. The internal `%LOCALAPPDATA%/VideoQueue` directory on Windows (or the XDG data location on Linux) is deliberately retained for backwards compatibility. If the project directory moves, recreate the virtual environment and desktop shortcut. Run only one instance at a time.

## Development and testing

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

GUI tests require a display. On Linux CI use `xvfb-run -a python -m unittest discover -s tests -v`. Tests use simulated video workers and local HTTP servers; they do not need a YouTube account or public network transfers. See [CONTRIBUTING.md](CONTRIBUTING.md) and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). GitHub Actions runs the test suite on pushes and pull requests.

## Limitations and responsible use

- Download only content you own, have permission to save, or are otherwise legally authorized to download. Follow applicable laws and service policies. FetchPilot does not bypass DRM, paywalls or access controls. Respect rate limits and robots.txt; stop if access is denied.
- Keep cookies, private URLs, proxy credentials, logs, database files and partial download data private. Browser-cookie authentication is optional and may expose your account to service restrictions. The application does not ask for a Google password.
- Resume is conditional on remote content and protocol support. File duplicate checks may block different files that share a filename. Content hashes are not used to prove identity.
- Site mirrors cannot reproduce server databases, login workflows, online forms or most JavaScript-generated content. Third-party resources may remain online links. Treat saved pages and files as untrusted; no downloaded executables are launched automatically by the app.
- The source is not a security sandbox, VPN, or guarantee of anonymity. Live YouTube, external proxies and Windows-specific behavior need real-world validation. Review [SECURITY.md](SECURITY.md) before sharing diagnostics.

## Support and contact

Questions, bug reports and feature requests are welcome via this repository's Issues tab. For direct contact, email **[baghernia@gmail.com](mailto:baghernia@gmail.com?subject=FetchPilot%20feedback)**. The application includes the same clickable address; it opens your configured mail application and never sends mail automatically.

For security-sensitive reports, use [the private reporting instructions](SECURITY.md), not a public issue.

## Publishing a repository copy

See [Publish to GitHub](docs/PUBLISH_TO_GITHUB.md) for a clean initial commit, repository creation, and release tagging.

## License

FetchPilot's source and bundled original branding assets are provided under the [MIT License](LICENSE). External dependencies are separate projects with their own licenses; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). FetchPilot is not affiliated with YouTube, Google, FFmpeg or the upstream libraries.
