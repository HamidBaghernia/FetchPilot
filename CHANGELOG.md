# Changelog

## Unreleased

- Make the downloader update script report component failures, skip gallery-dl executables that already match the updated package, and preserve working executable copies on update failure.

- Separate IMDb and Instagram proxy/authentication overrides; IMDb defaults to direct, Instagram inherits the YouTube proxy unless overridden. Improve IMDb trailer metadata handling and Instagram error diagnostics without silently falling back to an unproxied connection.

- Fix IMDb movie-page URLs being rejected by Add to queue; resolve their featured trailer on start and retain that trailer selection for resume.
- Explain unavailable proxy settings separately from IMDb access challenges, with the exact settings and resume steps.
- Allow completed website progress snapshots to be removed while the resource panel reads them on Windows.

- Add IMDb trailer links to the video queue, preserving quality caps and existing YouTube behavior.
- Add Instagram image/video posts, reels, carousels and current stories through gallery-dl, with ordered collection folders, cookie authentication, retained partial media and duplicate protection.

- Keep shutdown responsive, cancel website finalization between resources and copy chunks, and resume saved rendering work without repeating completed downloads.
- Reuse unchanged offline binary files and replace rendered outputs atomically; retain existing manifest data through additive migration.
- Checkpoint partial transfers and UI drafts every two seconds; retain queues, applied settings and tab order in the existing data location.
- Add draggable tabs, automatic scrolling on every tab, URL Paste buttons, and one-click clearing of completed video/file entries while keeping downloaded files.

## 2.3.3 — Windows build workflow

- Added one-folder Windows x64 PyInstaller build, isolated GUI smoke check, source/compiled launchers and test script.
- Added frozen-aware external tool discovery and standalone yt-dlp launch, while retaining Python-module execution in source mode.
- Documented tool setup, rebuilding, Git exclusions and binary distribution requirements.
- Existing queues, schedules, data paths and download engines remain compatible.

## 2.3.2 — Public repository preparation

- Added a live, resizable per-site resource table with queued/active/completed/error states, byte progress, local paths, filtering, search and pagination. Existing manifests remain compatible.
- Centralized video, file and website weekly schedule controls in the scrollable Schedules tab; existing stored schedules are unchanged.

- Added clickable developer email in the GUI, with a fallback if no mail client is available.
- Added public README, MIT license, contribution and security guidance, issue/PR templates, CI, dependency updates configuration and Git ignore rules.
- Preserved the three engines, original branding and existing data paths.

## 2.3.1

- Renamed VideoQueue to FetchPilot; added icon assets and a Windows shortcut helper.

## 2.3.0

- Added independent website mirroring with offline link conversion, resume, manual revision and weekly scheduling.

## 2.2.0

- Persistent duplicate protection and download history for files and videos.

## 2.1.0

- Independent weekly schedules, overnight windows and manual-pause protection.

## 2.0.0

- Independent HTTP(S) file engine, queue, proxy and destination settings.

## 1.x

- Initial YouTube download manager, quality selection, resume, persistent queues, proxy and authentication; subsequent progress, sorting and drag-order improvements.
