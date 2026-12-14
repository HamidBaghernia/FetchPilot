# Changelog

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
