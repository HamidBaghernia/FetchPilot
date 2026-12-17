# Architecture

The Tkinter GUI runs on the main thread. Video, file and website workers are coordinated by their own queues and settings; they do not share concurrency limits. Each engine has a separate SQLite store. Download progress is delivered to the main thread through worker events, and the GUI refreshes periodically. The video engine uses subprocesses for yt-dlp (YouTube/IMDb) or gallery-dl (Instagram); the other engines use HTTP streaming via Requests.

| Module | Responsibility |
| --- | --- |
| `app.py` | GUI, video and file panes, shared queue interaction |
| `core.py` | Video store, worker processes, scheduler, format selection |
| `media_sources.py` | IMDb/Instagram URL identities, Instagram collection validation and manifests |
| `downloader_plugins/` | IMDb title-to-trailer extractor, loaded by yt-dlp with the worker's session |
| `file_core.py` | HTTP file transfer, range validators, retries, file scheduler |
| `website_core.py` | Site queue, crawl frontier, manifest, resource transfers, rewrite and revisions |
| `website_ui.py` | Website settings and queue GUI |
| `schedule.py`, `schedule_ui.py` | Weekly window logic and controls |
| `duplicates.py` | URL and filename duplicate helpers |
| `branding.py`, `assets/` | Application identity and contact |
| `tests/` | Local HTTP fixtures, fake video workers, GUI and database tests |

State is stored under `%LOCALAPPDATA%/VideoQueue` on Windows or `$XDG_DATA_HOME/VideoQueue` (fallback `~/.local/share/VideoQueue`) on other platforms. Per-download partial data is kept under the selected output location. Website manifests and source resources live in `.vq-mirror/` within each saved site. Back up these together with the app stopped. Preserve file paths and identifiers when implementing migrations.

See [the user guide](USER_GUIDE.md) for protocol and resume limitations.

Instagram identities are namespaced; existing YouTube IDs and database rows are retained. The worker stores a resume marker before spawning gallery-dl, receives JSON paths from its `after` and `skip` hooks, and creates a collection manifest only after a successful exit. Media remains under the existing job work directory until completion. The store persists finalization intent before renaming the whole media directory into its deterministic final location and can replay either side of that rename after restart. A failed extraction cannot finalize its successfully saved subset. Collection history validates file presence and sizes; it does not hash contents. Instagram uses pre-merged video files, so it does not invoke nested yt-dlp/FFmpeg processes.

### Website resource inspector

`website_resources.py` queries the selected site's existing SQLite manifest using short read-only transactions, bounded pages and a short busy timeout. It never opens the crawler's `Manifest` class (which performs recovery writes). The crawler records expected byte size in its existing partial-file JSON metadata; the inspector reads the partial file length for live progress. No schema migration is necessary.
