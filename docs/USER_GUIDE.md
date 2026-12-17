# FetchPilot user guide

Current public release: 2.3.3. The historical upgrade instructions below explain older releases. For a new installation, start with the [repository README](../README.md).

Contact: [baghernia@gmail.com](mailto:baghernia@gmail.com).

## IMDb trailers and Instagram media

The existing **Video downloads** queue also accepts IMDb movie pages, trailer video URLs and Instagram posts, reels and stories. Paste a movie URL such as `https://www.imdb.com/title/tt0423866/` directly into the queue. It is added immediately; when started, FetchPilot resolves its featured trailer using its own IMDb proxy/authentication settings. IMDb defaults to Direct / tunnel; Instagram inherits the YouTube settings unless overridden. Each platform supports a separate cookie/browser profile. The selected trailer is saved in the job's partial directory, so pause/resume does not switch videos if IMDb changes the featured trailer. If the title has no trailer, the error asks for a direct `/video/vi…/` link. Older IMDb video-player links and title-page share links with a `vi…` fragment are normalized to the trailer URL.

IMDb may require browser cookies after its access challenge. If you see “Unable to extract next.js data” or an IMDb challenge message, open the trailer in your browser using the same network/proxy, wait for the page to load, then select that browser or a fresh cookie export in **Video settings → IMDb Authentication** and resume. This is a [known upstream limitation](https://github.com/yt-dlp/yt-dlp/issues/16346); FetchPilot does not solve the challenge itself. Anonymous live verification was blocked; authenticated IMDb and Instagram still require testing with your session.

“Unable to connect to proxy” at `127.0.0.1:2081` means the selected Begzar proxy is not accepting connections. Start that proxy, or select **Video settings → Proxy mode → Direct / tunnel** if using a VPN tunnel, click **Save / apply settings**, then **Resume selected**. Connecting a VPN does not necessarily start a local HTTP proxy. A refusal is reported as a proxy-settings error, separately from IMDb's access challenge.

Instagram `/p/CODE/`, `/reel/CODE/` and `/tv/CODE/` links save all images and videos in that post, including mixed carousels. `/stories/USERNAME/ID/` saves one story; `/stories/USERNAME/` saves all stories currently available to the signed-in account. Profiles, highlights and shortened share links are not expanded; open the content and copy its full post/story URL.

Run `setup_windows.bat` to install the new gallery-dl dependency. Source mode uses its Python module; compiled mode needs `tools/gallery-dl.exe` beside FetchPilot.exe (rebuild to include the new source). Instagram-only queues do not require FFmpeg, FFprobe, Deno or yt-dlp. YouTube/IMDb retain the existing yt-dlp workflow. Deno is checked for YouTube only.

For stories/private posts, sign in to Instagram in your normal browser, then choose that browser under **Video settings → Instagram Authentication** (or supply a Netscape cookies file). Public posts may require cookies too. These authentication and proxy settings apply to the next attempt. Cookies files are copied privately for each worker, and the original export is never rewritten. No Instagram password is requested.

Each Instagram job produces an `Instagram [instagram-…]` folder containing media named by post ID, item position and media ID, plus `collection.json` listing the files in extraction order. The **Quality cap** column shows **Original**; quality settings apply to YouTube/IMDb only. Gallery downloads use available original images and pre-merged videos. The title shows saved item counts; speed, ETA and percentage are unavailable while running. **Open file / folder** opens the completed collection folder.

Pause/resume preserves saved media and partial files. A failed or interrupted job remains unfinished until extraction succeeds and every reported item is present; completed collections move into place as a unit. Duplicate protection and **Clear completed** retain completed media. Username story collections are snapshots, not subscriptions; saving new stories requires a new individual story link or moving the previous snapshot aside and removing its queue entry. Removed/expired stories cannot be recovered, and resumed extraction depends on the content still being available to the account.

## Branding release 2.3.1

**Download. Resume. Schedule. Archive.**

FetchPilot is the renamed VideoQueue 2.3, retaining all three download engines, schedules, queues, duplicate protection, and website mirroring. This is a branding release, not a change to the download protocols.

## Upgrade from VideoQueue 2.3

1. Pause the video, file, and website queues, wait for their workers to stop, and close the old application. Back up your existing project and `%LOCALAPPDATA%\VideoQueue`.
2. Extract this archive into a temporary directory. Copy the contents of the `FetchPilot` directory into your existing project (for example `C:\Users\you\FetchPilot`), replacing source files and launch scripts and including the entire `assets` folder. Keep `.venv`, `tools` and all downloaded/partial data. No dependency installation is needed if you already have 2.3.
3. Run `start_windows.bat`. Optionally run `create_desktop_shortcut.bat` to create a desktop shortcut named FetchPilot using the bundled ICO icon and Python's windowed launcher. The normal launcher still shows console diagnostics.
4. Resume the queues you intentionally paused; any enabled schedule will still apply.

**Compatibility:** The existing `%LOCALAPPDATA%\VideoQueue` (Windows) or XDG data directory remains the internal database and instance-lock location. Default download folders, partial-file folder names, database names, and mirror manifests remain unchanged, as do the crawler's HTTP/robots identity and file HTTP user agent. Do not rename those folders to rebrand them. Existing configured destinations are preserved. You can choose other destinations in settings for future jobs. Keeping the original project folder is the safest way to reuse the existing virtual environment; if you move or rename the project directory, recreate the venv with `setup_windows.bat` and recreate any desktop shortcut. Do not run both versions at once.

## Fresh installation

Extract the `FetchPilot` directory, follow the Python/FFmpeg/Deno setup instructions below, run `setup_windows.bat`, then `start_windows.bat`. The included icon files are ready to use; no image-generation dependencies are required. This is Python source, not a compiled Windows executable. `assets/fetchpilot.svg` is the editable vector source for the icon; `assets/fetchpilot.ico` is the multi-resolution Windows icon.

## Release notes

- FetchPilot name and version in the window title, application header, startup errors, and launcher titles.
- Original navy, white, and cyan icon in the header and window, plus a desktop shortcut helper.
- All previous application features and storage formats retained.
- See `../TEST_RESULTS.txt` for tests executed on this release. Native Windows shortcut/taskbar behavior and live external downloads were not tested.

---

# Earlier VideoQueue documentation (retained for compatibility)

# VideoQueue 2.3 — Offline website mirroring

## Upgrade from 2.2

1. Pause video and file queues, exit VideoQueue, and back up your project and `%LOCALAPPDATA%\VideoQueue` data directory. Keep your virtual environment, tools, downloads, partial files and SQLite databases.
2. Extract this ZIP and replace `app.py` and `requirements.txt`; add `website_core.py`, `website_ui.py` and `install_website_support.bat`. You may copy the bundled documentation and tests. The bundled `core.py`, `file_core.py`, `duplicates.py`, `schedule.py` and `schedule_ui.py` are unchanged from 2.2. If upgrading from an older release, copy all Python modules and use the relevant earlier upgrade instructions below.
3. Run `install_website_support.bat` from the existing project. It installs Beautiful Soup, tinycss2 and Requests SOCKS support into `.venv` without updating yt-dlp. Alternatively in a normal PowerShell:

```powershell
cd C:\Users\you\FetchPilot
.\.venv\Scripts\python.exe -m pip install "beautifulsoup4>=4.12,<5" "tinycss2>=1.3,<2" "requests[socks]>=2.32.5,<3"
```

4. Launch `start_windows.bat`. Open **Website settings** first and choose the destination and network settings; then **Website downloads**. Add one or more seed URLs, press Start / resume all. Use the existing video and file tabs as before.

## Tab order

Drag a tab heading left or right to arrange the tabs as you prefer. Your order is saved for your user account and restored on the next launch. Press Escape or release outside the tab headings to cancel a drag. Clicking tabs and using the arrow keys still switches between them normally.

Every tab shows a vertical scrollbar automatically when its content is taller than the window. Use the scrollbar or mouse wheel to reach the lower controls; the scrollbar hides when everything fits. Tables and text areas keep their own scrolling. Moving keyboard focus to a control also scrolls it into view.

The **Paste** button to the right of each download tab's URL box copies clipboard text into that box. It keeps existing text and places the new text on a new line. Review the URLs, then click **Add to queue** when ready.

In Video downloads and File downloads, **Clear completed** beside **Remove…** clears all completed queue entries immediately, without a confirmation or selection. Downloaded files and duplicate history are retained. Unfinished entries and jobs with active workers stay in the queue, even when filters or search hide them.

## Saving state and closing

Queue changes and download progress are committed to the local databases during operation. File and website transfers checkpoint partial bytes every two seconds and when they stop. Unsent URL text, settings and schedule drafts, filters, window size and selected tab are saved every two seconds when changed, and once when closing. Tab order is saved immediately. Restored settings drafts still require **Save / apply**; restoring a draft never enables a schedule or starts downloads by itself. Session files stay in the existing app-data directory alongside the queues.

Closing signals workers to stop and keeps the window responsive with a progress indicator. It does not rebuild the entire website archive at exit. An in-flight network read, HTML parse or disk operation can still take a few seconds to finish safely. Keep the application open until it exits; force-ending it can lose edits since the latest checkpoint.

Website projects show **Finalizing** while producing their offline files. Pausing, a schedule stopping, or closing preserves raw resources and pending finalization in the manifest. Resume continues unfinished rendering without downloading already-fetched sources again. Updated outputs replace previous files atomically, and unchanged binary outputs are reused. The previous offline archive remains usable where available; a new archive is ready only after finalization finishes. Existing manifests upgrade in place without clearing resources, queues or downloaded files.

## Website controls

- Separate queue, SQLite database (`website_queue.sqlite3` in the same VideoQueue app-data directory), independent worker pool, proxy, bandwidth limit, retries, auto-start, and weekly schedule. All three schedules are located in the shared **Schedules** tab, with independent Save schedule buttons. Scroll down if the window is small. Default schedule is disabled with 01:00–07:00 all days. Same local-time and manual-pause rules as the other engines.
- Direct HTTP/S, system/environment proxy, Begzar HTTP 2081, SOCKS5h 2080 and custom proxy. Direct mode bypasses application proxy settings, not necessarily a system tunnel. Defaults: direct connection, one concurrent website, one request at a time per website, 1 second delay, 2 retries, unlimited bandwidth. Separate concurrent sites can run in parallel with video and file workers; identical seed hosts are serialized. Optional subdomains may overlap across different projects. Use low concurrency and a reasonable delay; respect the site's policies and terms. Robots.txt is always consulted via Python's RobotFileParser (not a complete implementation of every robots extension); missing 404/410 robots is treated as no rules, other failures conservatively block crawling. HTTP 429/5xx honor Retry-After and backoff; the optional sitemap discovery is best effort. No login, CAPTCHA, paywall or access-control bypass is implemented.
- Start URLs are unique after HTTP URL normalization (host case/default port/fragment); query strings and path case are retained. Different starting paths can create different mirrors of the same host. Adding a previously removed project reattaches to the recorded existing mirror instead of making another copy, even if the default folder changed. Remove only removes the queue entry. Existing non-mirror directories at the calculated destination are refused. To intentionally create a new copy, move the old mirror and remove the queue entry; existing URLs otherwise resolve to the original project.
- Exact seed hostname by default; optional subdomains (relative to the seed host). Explicit non-default ports remain restricted to that port. HTTP-to-HTTPS redirects on default ports are allowed, but `example.com` and `www.example.com` are different hosts by default. Start at the final canonical hostname when needed. External links and external redirects are not crawled. Public HTTP(S) pages reachable through hyperlinks, stylesheets, images, fonts, media, downloads, and optional sitemap URLs can be saved. No browser rendering or JavaScript execution. The optional Keep scripts/frames setting saves referenced scripts and frames but does not execute them or discover dynamically generated URLs. It may make an offline page contact the Internet when opened. Default strips scripts, frames, objects, inline event handlers, form actions, and restricts embedded network loads with a local CSP. It is not a security sandbox; treat saved sites/files as untrusted and do not run unknown executables.
- Maximum page-link depth default 10 (seed depth 0; assets stay at the referring page depth). Optional XML sitemap discovery (enabled by default) reads same-host sitemap URLs from robots and `/sitemap.xml`, including sitemap indexes and bounded gzip XML. Sitemap pages are treated as depth 1, so disable sitemaps if a strict link-hop limit is required. Sitemap discovery is attempted once per revision after linked resources have been processed. URL limit default 5,000 (includes assets), max individual resource 256 MiB (HTML/CSS additionally capped at 32 MiB to bound parsing memory), minimum delay 1s, optional include/exclude regular expressions. Include applies only to page navigation, exclude applies to both pages and assets (the seed is exempt). Query-string navigation off by default; assets with query strings are included. Keep scripts off by default. If URL cap is reached the job reports a limit error; increase it and click Revise / update selected. Other deliberately skipped URLs are in the report. Crawl scope/settings are snapshotted for the worker; pause and resume or revise to apply changes.
- Queue sorting, filtering, search, TXT import, copying URLs, drag and drop priority (Queue order mode), pause/resume selected/all, persistent queue, and report. Queue order determines next eligible website; active sites are not interrupted. Known % is processed/discovered, not the true total website size; it can decrease as URLs are discovered. Processed includes completed, redirected, skipped and failed URLs. Saved size counts complete original resource bytes (not in-progress bytes, not total disk usage). Speed is the current resource transfer speed; no reliable site-wide ETA. Completion may include intentionally excluded/skipped links; failed resources produce Completed with errors, or Failed if the start page was never saved. Report shows up to 500 failed/skipped resources plus the last 250 session log lines. The manifest contains the full resource records.

## Structure and offline viewing

Each seed gets a dedicated folder such as `example.com--a1b2c3d4e5f6/`. Normal paths are preserved wherever possible:

```
example.com--…/
  index.html
  about/index.html
  articles/2026/story.html
  assets/site.css
  assets/logo.png
  files/manual.pdf
  .vq-mirror/
    manifest.sqlite3
    entry.txt
    raw/                 # unmodified original resources, keyed by URL
    parts/               # interrupted data and validators
```

HTML extensionless pages and directory URLs map to index.html. Query variants get a deterministic hash suffix; unsafe Windows names, case collisions, overlong paths, or file/folder collisions may use a safe name or `_vq_conflicts/` fallback. Subdomain assets (if enabled) are placed under `_hosts/`. Redirects are recorded and links to them resolve to saved targets. HTML relative/absolute URLs, base tags, fragments, linked resources, normal srcset, CSS `url()` and `@import`, and inline styles are handled. Non-downloaded links become absolute web URLs rather than pretending they exist locally. `data:`/mailto links are retained; complex srcset containing data URIs, malformed CSS, embedded JS routes and some custom attributes are not fully rewritten. Original HTML and CSS are kept so revision never rewrites an already rewritten page. Offline HTML is UTF-8; CSS is emitted as UTF-8. **Open offline website** opens the saved start page in your default browser. Use **Open site folder** to access the tree. Rewriting happens when the crawl finishes or pauses, so the latest view may not exist during an active crawl. Browser file-origin limitations still apply; dynamic applications, server-side search, authenticated services, streamed media, form submissions and databases are not reproduced. External assets are not fetched. This is a static archive of reachable resources, not a full website backup or clone of server code.

## Resume and updates

A per-site manifest tracks every discovered URL, state, local path, MIME type, validators, redirect and original bytes. Pause, scheduled close or app restart preserves completed work and incomplete bytes. On resume, HTTP Range + If-Range is used when a partial has a valid strong ETag or Last-Modified; invalid ranges, changed validators or unsupported transfers cause a safe resource restart. No completed resource is intentionally refetched on normal resume (failed resources are retried; sitemap discovery can run if it was not completed). After interruption, offline links are rebuilt from cached originals. Saved files are updated atomically per file; the entire mirror is not an atomic snapshot. Rendering a large mirror can take additional time after stopping and doubles disk usage because raw originals are retained. Keep `.vq-mirror` intact, including its database and partial files. Copy or back it up only after the app has closed.

Select a completed, failed or paused site and click **Revise / update selected**. The app revisits known URLs, sends conditional requests (If-None-Match/If-Modified-Since), reuses 304 Not Modified responses, replaces changed resources after receiving them completely, discovers new links and sitemaps, and rebuilds all offline links. Servers without useful validators are re-downloaded. Removed or newly inaccessible remote resources remain as the last saved copy and are reported; no destructive pruning is performed. Revision honors the current scope, limits and schedule. This is on-demand, not a periodic recrawl timer. To revise at night, select Revise while the weekly website window is closed; it will queue until the next allowed period. Manual Pause all holds the schedule until explicitly resumed. The app and PC must remain running/awake.

## Tests

Run `python -m unittest discover -s tests -v` from the project directory (GUI tests require a display). The website tests use a real local threaded HTTP server, not public sites. See `../TEST_RESULTS.txt` for actual results. Native Windows proxy/Tk behavior and live public websites have not been verified here. Website settings are independent of video and file settings; no change to their databases or engines is required.

---

# VideoQueue 2.2 — Duplicate protection

## Upgrade from 2.1 (weekly schedules)

Pause both queues, exit the application, and back up your project and `%LOCALAPPDATA%\VideoQueue` database directory. Replace `app.py`, `core.py`, and `file_core.py`; add `duplicates.py` next to them. Keep `schedule.py`, `schedule_ui.py`, `.venv`, `tools`, download folders and partial data. No dependency changes. Launch normally. The `download_history` table is created automatically inside each existing SQLite database, with a record of the completed items that are still in the queue. After upgrading, explicitly resume the jobs you paused; enabled weekly schedules still apply.

## Duplicate policy

- Video URLs are identified by their case-sensitive YouTube video ID, regardless of watch/shorts/live/embed/short-link spelling or tracking parameters. Existing queue entries in every state, including Completed, prevent another copy from being added.
- Direct file URLs are compared after normalizing the host, default HTTP(S) port and empty path, and removing URL fragments. Query strings and path case are preserved because they can identify different files or authorization tokens. Individual YouTube video links belong in the video tab, not the file tab. Existing queue entries are checked against the new normalization, without rewriting or deleting old rows.
- On addition, the configured destination folder is scanned once, non-recursively. A video with the same `[video ID]` suffix in its final filename is skipped, including old numbered copies and common video extensions. For ordinary files, the sanitized URL-derived filename is compared case-insensitively with existing files. This is intentionally conservative: equal filenames may represent different content, but this release refuses a second copy rather than guessing, numbering, or overwriting. Private partial folders are not treated as completed files.
- The original download identity and final path are recorded transactionally when a transfer completes, and retained when a completed queue row is removed. This catches repeat URLs even when the file's actual server-provided name is different from the URL or the configured default folder has changed. A history record blocks a new transfer only while its recorded path still exists as a file. If you intentionally want to re-download, remove the existing completed row and move or delete the matching on-disk file yourself; the app never deletes it automatically.
- The app rechecks disk/history before starting any queued job, including scheduled or resumed jobs. Ordinary file downloads also check the actual response filename (including Content-Disposition and redirects) before writing response bytes. No network lookups are performed when adding URLs; if the true filename is not inferable at that stage, a duplicate may enter the queue but is blocked at transfer time. The row is marked Failed with an explicit `Duplicate on disk` message; no retry is scheduled for this error. The finalization check prevents a second completed file even if another transfer creates the destination during downloading. In that case the existing file is kept and the downloaded partial is preserved for recovery. No numeric filename suffixes are generated for new collisions.
- The add/import summary separately counts newly added links, links already in the queue, links matching disk, and invalid links. A disk-match dialog shows up to eight existing paths. Nothing already in the queue or on disk is deleted automatically.
- Limitations: a file does not normally contain its source URL. Files renamed/moved outside the scanned folder with no surviving history, unknown filenames from older removed rows, or different URLs that save different names but identical content cannot always be recognized. This is URL/filename identity protection, not content hashing or recursive disk scanning. A filename match may also block a newer version with the same name; move the old file or choose another folder if the URL is different. Existing same-URL queue rows must still be removed before re-adding. A known historical URL is blocked while its old target exists, even if a different default folder is selected. Signed direct file URLs and recorded paths are retained in the private SQLite databases; protect the data directory.

See `../TEST_RESULTS.txt` for current regression results. The update adds no packages and preserves schedules, queue positions, download settings and existing partial files.

---

# Weekly schedule update — VideoQueue 2.1

## Upgrade from VideoQueue 2

1. Pause both queues, exit the app completely, and back up the existing project and queue databases. Keep `.venv`, `tools`, all download folders and partial data.
2. Copy the new `app.py`, `core.py`, `file_core.py`, `schedule.py`, and `schedule_ui.py` into the existing project directory. The first three replace old files; the last two are new for 2.0 users. Also copy `duplicates.py` for 2.2. Optionally copy the README and tests. No new packages are required if the dual-engine version already works.
3. Launch normally. Open the **Schedules** tab. Each queue has its own enable checkbox, start/end times, seven weekday checkboxes and Save schedule button. Both schedules are disabled by default; the proposed time range is 01:00–07:00 every day.
4. Enable and save either or both schedules independently. Previously paused jobs (including ones paused during the upgrade) remain paused. To make them eligible, use Resume selected or Start / resume all in the appropriate queue. These buttons do not bypass an enabled time window.

## Scheduling semantics

- Each queue supports one repeating weekly time window; choose any combination of weekdays independently. Times use the computer's local 24-hour clock. Start is inclusive and end is exclusive. Equal start/end and an empty weekday selection are rejected when enabled.
- A window such as Friday 23:00–07:00 begins Friday night and ends Saturday morning even if Saturday is unchecked. Disable the schedule for unrestricted manual downloading.
- Saving a newly enabled schedule arms the queue, including on later launches, regardless of the older auto-start checkbox. Eligible queued jobs begin inside the window. Retry delays and queue order remain effective. Failed and manually paused jobs are not automatically resumed.
- At the end, the engine requests safe cancellation of active workers, retains partial data, and returns interrupted jobs to Queued. Workers stay registered until they have exited; files already completed can finish finalizing. Automatic stops do not consume an additional retry attempt. The app checks the clock approximately every 350 ms, but network reads, subprocess shutdown, and finalization may take longer. This is not a hard network cutoff.
- Pause selected keeps those jobs paused indefinitely, including at the next opening. Pause all stops the queue and persists a manual hold across restart. Start / resume all re-arms and resumes eligible paused/failed jobs; Resume selected re-arms and explicitly resumes those selected (other queued jobs can also start). Both still obey the schedule. To clear a hold without resuming every paused item, resume only the desired items. Enabling a previously disabled schedule clears the hold. Disabling an enabled schedule removes the time restriction; an already armed queue can continue immediately.
- Closing an armed scheduled queue preserves active jobs as queued for next launch; an unexpected restart recovers interrupted active jobs as queued when the schedule is armed. Existing manually paused jobs remain paused. The app must be open and the computer awake for downloads. This release does not wake the PC, create Windows Task Scheduler tasks, or run in the background after closing. If the computer sleeps, the window is rechecked when the app runs again. Resume still depends on the remote server/YouTube supporting compatible transfers.
- Independent schedule settings live in the existing respective SQLite settings tables; no new database files or schema migration are required. `schedule.py` contains calendar validation and time-window logic; `schedule_ui.py` contains the controls. Both engines use the same schedule gate but separate settings and worker sets.

# VideoQueue 2 — video and file downloads

A Windows-first Python desktop application for managing authorized downloads of individual YouTube videos and direct HTTP(S) files. Built with Tkinter/ttk, SQLite, isolated yt-dlp worker processes, FFmpeg and Deno. No web service, account backend or paid API required. Only download videos that you own, have permission to download, or are otherwise authorized to save. YouTube access and terms still apply.

## Upgrade an existing VideoQueue installation (recommended)

Pause both queues if present, wait for the rows to stop, and close VideoQueue. Back up your existing project files and `%LOCALAPPDATA%\VideoQueue` data directory, as well as unfinished download folders if needed. Extract this archive into a temporary directory, then copy `app.py`, `core.py`, `file_core.py`, `requirements.txt`, `install_file_support.bat`, `schedule.py`, `schedule_ui.py`, `duplicates.py` and the documentation into your existing `C:\Users\you\FetchPilot` project. Overwrite the Python files. Do not delete `.venv`, `tools`, existing downloads, the original queue database, or partial data. Run `install_file_support.bat` once (or the command below in normal PowerShell) to install the only new runtime dependency without upgrading yt-dlp. Then use your usual `start_windows.bat`.

```powershell
cd C:\Users\you\FetchPilot
.\.venv\Scripts\python.exe -m pip install "requests[socks]>=2.32.5,<3"
```

The video engine retains the drag-reorder features, including 720p default, format locking, sorting, persistent priority and live progress. The new file engine creates its own `file_queue.sqlite3` in the same data directory. No migration of video jobs to the new database occurs. A fresh installation can instead use the normal setup script below. FFmpeg and Deno are video-only requirements, not necessary for file transfers.

## File downloads

The five tabs are **Video downloads**, **File downloads**, **Video settings**, **File settings**, and **Schedules**. Each queue has separate workers, settings, and pause/resume controls. Both run while you are on any tab. Example: 3 video workers using Begzar and 4 file workers using Direct mode means up to 7 simultaneous jobs. Reducing either concurrency only prevents additional jobs until that queue is below its new limit. The speed cap is per active file, not shared across all files.

1. In File settings, choose the output folder (default `Downloads/VideoQueue Files`), proxy (default Direct / tunnel), parallel files (default 3, range 1–16), retry count (default 2), and optional speed limit. Click Save / apply file settings.
2. In File downloads, paste direct HTTP or HTTPS links, one per line or whitespace-separated, or use Import TXT. Click Add to queue and Start / resume all. URL fragments are discarded for duplicate detection; query strings are preserved. Signed URLs may be sensitive, so protect the queue database and working folders.
3. Click headers to sort file names, state, percentage, transferred bytes, total size, speed, or ETA. Click Queue order to clear sorting and filters, then drag rows to change waiting-job priority. Active transfers are not interrupted. The same selection, copy URLs, logs, reset, remove, and folder controls are available independently from videos.
4. Changing the default folder affects new jobs. Use Set folder for selected never-started files. Existing partial jobs keep their original folder. Changes to proxy or bandwidth settings apply on the next attempt; pause and resume to apply them to active transfers. File logs are in memory for the current session, while errors, queue and progress persist.

### File routing

- Direct / tunnel ignores HTTP(S) proxy environment settings and OS proxy discovery, but cannot bypass a system-wide VPN/tunnel or network firewall. For mixed direct and proxied traffic, Begzar's System proxy or Proxy only mode is more appropriate than its Tunnel mode, assuming its local endpoints work as shown.
- Begzar HTTP (2081): `http://127.0.0.1:2081`.
- Begzar SOCKS5 (2080): `socks5h://127.0.0.1:2080` (remote DNS). Custom HTTP(S), SOCKS4/4a/5/5h URLs supported without embedded credentials. System / environment follows Requests proxy discovery. Explicit proxy routes do not automatically fall back to direct. TLS verification stays enabled. No VPN kill switch is implemented.
- File requests do not receive YouTube browser cookies. Direct downloads requiring login, a browser session, CAPTCHA or generated download pages are not implemented; use an authorized direct link. A URL may point to a web page rather than an archive: the application saves the HTTP response, not an extracted download link. No FTP, torrent, segmented multi-connection acceleration, or automatic execution/extraction of downloads. Double-click opens the containing folder, not downloaded executables.

### File resume behavior and integrity

File data is written to `<file folder>/.videoqueue-file-parts/<job id>/data.part` with an atomic JSON resume sidecar. HTTP Range and If-Range requests reuse bytes only when a stored strong ETag (or Last-Modified date), resolved URL, exact Content-Range and known size are consistent. A changed validator, changed redirect target, missing validator, or non-resumable server can require a full restart; the log explains this. This conservative policy avoids silently concatenating incompatible versions. Last-Modified is weaker than a strong ETag. Signed URLs that expire must be obtained again from the original provider; editing URLs in existing jobs is not implemented. A server providing no length displays a dash for percent/ETA and still reports bytes and speed; completion then depends on the protocol's end-of-response framing. No publisher checksum validation is performed, so verify hashes/signatures from trusted publishers when available. Files are never executed automatically. Filenames come from Content-Disposition or URL, are sanitized for Windows, and collisions are blocked rather than numbered or overwritten. The final destination is recorded before moving the partial file. Completed files are retained when rows are removed. A failed transfer can be resumed; Reset deletes partial bytes only after confirmation.

Network timeouts and transient HTTP errors retry independently (including Retry-After for 429/503). Pause requests stop between chunks or when a stalled network read times out; connecting or resolving DNS can take longer. On reopening, interrupted jobs become Paused. Auto-start only schedules queued work. Do not delete the working directory if you intend to resume.

## Quick start (Windows 10/11)

1. Extract the entire ZIP into a writable folder (for example `C:\Users\you\VideoQueue`). Install Python 3.11+ from https://www.python.org/downloads/windows/ with the Python launcher and Tcl/Tk enabled. Python 3.12 or 3.13 is a good choice.
2. In Windows Terminal or PowerShell, install the two external dependencies:

   ```powershell
   winget install --id Gyan.FFmpeg --exact
   winget install --id DenoLand.Deno --exact
   ```

   Alternatively download FFmpeg from https://www.gyan.dev/ffmpeg/builds/ and Deno from https://docs.deno.com/runtime/getting_started/installation/. Put `ffmpeg.exe`, `ffprobe.exe`, and `deno.exe` inside this project's `tools` directory, or add their directories to PATH. Restart your terminal after PATH changes. Deno 2.3+ is recommended; check current upstream minimum requirements. These binaries are not included in the ZIP.
3. Double-click `setup_windows.bat`. It creates a private `.venv` and installs `yt-dlp[default]`, including its bundled EJS challenge scripts. If pip cannot connect, open CMD in this folder and run `set HTTP_PROXY=http://127.0.0.1:2081` and `set HTTPS_PROXY=http://127.0.0.1:2081` before running the batch file (assuming Begzar HTTP proxy is active and works for PyPI). This changes the terminal's environment only.
4. Double-click `start_windows.bat`. In Video settings, choose a destination folder and your proxy. Select **Check dependencies**. This checks presence, not network access or installed versions.
5. Paste video links, one per line or whitespace-separated, or import a UTF-8 TXT file. Select quality (720p by default), set Parallel to 3, 4, etc., and click **Add to queue**. Then click **Start / resume all**. If the queue is already running, newly queued jobs start when slots become available.
6. Select a row to pause, resume, inspect its log or open the resulting file. Shift/Ctrl click to select multiple rows. **Pause all** stops active jobs and marks waiting jobs paused. **Start / resume all** requeues incomplete jobs. **Resume selected** requeues selected jobs and also allows other already-queued jobs to run.

## Quality

| Selection | Meaning |
|---|---|
| Up to 240p / 360p / 480p | Lower-resolution video and best compatible available audio |
| Up to 720p (default) | Highest-ranked video at or below 720 pixels in height |
| Up to 1080p | Full HD or next available lower format |
| Up to 1440p | 1440p or lower |
| Up to 2160p | 4K or lower |
| Best available | No height limit |

A cap avoids failing solely because the requested resolution is unavailable. The number refers to video height, including vertical videos; it is not an exact-resolution guarantee. Format selection is delegated to yt-dlp. Audio and video may be downloaded separately and merged by FFmpeg without intentional re-encoding. Output can be MP4, WebM or MKV depending on available codecs/containers. The queue's progress, speed and ETA are for the current stream; the percentage can reset when audio starts. Completion is reported only after yt-dlp exits successfully and a nonempty output file is moved into the destination.

Every job stores its quality and output folder when added. Use **Set quality…** for selected jobs that have not started. A partially downloaded video keeps its exact format IDs. To change it or recover when the old format disappears, first pause the job, then use **Reset partial download…**, confirm deletion, select a new quality, and resume. This is intentionally destructive to that job's partial bytes, not to completed videos.

## Begzar / network settings

| Begzar connection mode | VideoQueue proxy setting |
|---|---|
| System proxy (127.0.0.1:2081 in screenshot) | Begzar HTTP (2081), the default; assumes this is an HTTP proxy |
| Proxy only (SOCKS 2080) | Begzar SOCKS5 (2080) |
| Tunnel (whole-machine routing) | Direct / tunnel; ensure Begzar is connected and any app-routing rule includes Python and child processes |
| Another proxy | Custom, e.g. `http://127.0.0.1:8080` or `socks5://127.0.0.1:1080` |
| OS/environment proxy | System / environment, relies on yt-dlp's proxy discovery |

Use the explicit localhost preset to avoid relying on Windows proxy discovery. If HTTP 2081 is not an HTTP endpoint on your particular Begzar version, confirm the protocol in Begzar or use SOCKS5 2080 with Proxy only mode. In Direct / tunnel mode, explicit HTTP proxy environment variables are removed for the worker and yt-dlp is given an empty proxy. This does not bypass an OS-level tunnel or firewall. In explicit proxy modes no direct fallback is configured. The app does not control Begzar or implement a VPN kill switch. Deno, FFmpeg and other tooling may have their own network behavior. Do not rely on this app for traffic anonymity or absolute leak prevention.

To switch while downloading: pause all, wait for the rows to show Paused, change Settings, Save / apply, then resume. Active jobs use the settings from the moment they start. New attempts use updated settings. Video concurrency is adjustable 1–16; lowering the value does not kill existing workers, it simply prevents new workers until the count drops below the cap. Begin at 2–3, especially if authenticating; too many concurrent requests may trigger limits. Rate limit is optional and applied by yt-dlp to each worker.

## Authentication

Start with Authentication=None. For a video you are authorized to download but that needs a signed-in session, use browser cookies. No Google password is required, transmitted by this app to a service, or stored in SQLite. There is no embedded Google login form. Sign into YouTube in your normal browser, verify the video can play, and select Firefox, Chrome, Edge or Brave in Settings. A browser profile name or path can optionally be specified. Firefox is often a practical choice on Windows when Chromium browser cookies are locked or OS encryption prevents yt-dlp from reading them. Close the browser if cookie extraction fails due to a lock. Chrome/Edge/Brave extraction is not guaranteed to work. A Netscape-format cookie file can also be chosen. The worker makes a temporary private copy so simultaneous workers do not overwrite the source cookie file. Copies are cleaned on normal exit; abnormal system termination can leave temp files. Keep cookie files private; they grant account access. Do not share logs or app data without inspecting them. Sign-in is only for content you are authorized to access and download; the app does not defeat DRM, subscription or access controls. Using an account with yt-dlp can cause temporary or permanent account restrictions. Avoid it unless needed and stop if rate-limited.

Official authentication documentation: https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies and https://github.com/yt-dlp/yt-dlp/wiki/FAQ.

## Resume and persistence

- Queue database: `%LOCALAPPDATA%\VideoQueue\queue.sqlite3` on Windows (settings and job state, including URL, title, quality, selected format ID, destination, status and last error). A lock prevents two app instances from scheduling the same queue concurrently.
- Working files: `<download folder>\.videoqueue-parts\<video ID>\`. Do not rename or delete this directory if you intend to resume. Partial `.part`, fragment checkpoint files and format selection remain there. The app also persists a small format-selection sidecar.
- Pause stops the isolated worker process tree. Windows Job Objects are used to stop child processes and to terminate workers if the app dies. On non-Windows platforms the app uses process groups for deliberate pauses; an abrupt application crash there may leave an orphan process, so check before restarting.
- Without an enabled, armed schedule, jobs interrupted during download become Paused. An optional auto-start setting starts queued jobs, not explicitly paused ones. With an enabled, armed schedule, interrupted active jobs recover as Queued and are eligible inside their next window; manual pauses remain Paused.
- yt-dlp is invoked with `--continue`, `--part`, `--no-overwrites`, native downloader and bounded retry options. Transient failures can get additional queue-level exponential backoff; sign-in, format, 403/429 and similar errors are left for manual resolution. Retry classifications are based on text and not infallible.
- No app can guarantee byte-perfect continuation for every YouTube stream. Signed media URLs are extracted again on resume; a server must still provide compatible content and range/fragment support. The same format ID is requested to improve consistency. A changed or removed format, corrupted fragment state, different stream layout or interrupted FFmpeg merge can require restarting some or all of a download. No content-level cryptographic verification is performed. Interrupted merges may be repeated. Ongoing livestreams are not a supported reliable resume use case.
- Existing destination files are not overwritten. Completed names use video title and ID; a collision is blocked without overwriting. Finalization intent is saved before moving the file, allowing recovery after a crash. If the completed file is manually moved/deleted, the queue does not automatically redownload it.
- Use Remove for inactive rows; completed media remains untouched. Removing a partial job requires separate confirmation before its working files are deleted. Back up the DB and working folders together with the app stopped if you want to migrate the queue.

## Troubleshooting

| Symptom | Action |
|---|---|
| Connection refused or timeout | Check Begzar connection and protocol/port. Try the other preset if appropriate. |
| Sign-in required | First check the video is accessible and you are authorized to download; select browser authentication only if needed. |
| Cookie database locked or decrypt error | Close the browser, try Firefox, or use a private supported Netscape cookie file. |
| JavaScript challenge / missing formats | Install an up-to-date Deno and update yt-dlp using `update_downloader.bat`. See https://github.com/yt-dlp/yt-dlp/wiki/EJS. |
| FFmpeg not found | Install both FFmpeg and FFprobe, or select FFmpeg executable in Settings (FFprobe alongside it). |
| HTTP 403/429 | Pause and inspect the error; avoid repeated attempts, respect access and rate restrictions. Updating yt-dlp may help extraction errors. |
| Requested format no longer available | Resume uses exact IDs by design. Reset the partial job only if willing to lose downloaded bytes, then try another quality. |
| Stuck at 100% | The current stream may be finished while audio is still pending or merging is taking place. Check the log. |

## Developer notes

- `app.py`: Tk interface, validation, user actions, search/filter, queue rendering; main thread owns the SQLite connection.
- `core.py`: canonical URL parser, SQLite state, format/proxy mappings, per-process isolation, structured yt-dlp output, retry scheduler and finalization.
- `file_core.py`: HTTP(S) worker, independent file store and scheduler, range validation and finalization. `tests/`: local HTTP integration tests, simulated video workers and GUI event tests; no internet needed. Run from the project directory: `python -m unittest discover -s tests -v`.
- No third-party GUI library. No embedded binaries. No API key. Subprocess arguments are passed as an argument list, not through a shell.
- For macOS/Linux, install Tk, Python 3.11+, FFmpeg and Deno, create a venv, install `requirements.txt`, and run `python app.py`. Windows is the intended deployment target.

### Verification performed

The source was compiled under Python 3.13 and the automated tests run in Linux under Xvfb. See ../TEST_RESULTS.txt for the latest results. Tests include real localhost HTTP transfers and byte-for-byte checks, independent queue scheduling with simulated video workers, actual local HTTP proxy routing, and GUI sorting/drag events. Live SOCKS routing was not tested (PySocks was not installed in the test environment). Actual yt-dlp/YouTube network transfers, real media resume, authentication with your account, Begzar, and Windows Job Objects were not tested in this environment. This is source code, not a precompiled Windows EXE. The first real-world test should be a trusted direct file and one authorized video running together, paused and resumed independently, before adding a large queue.

### Upstream references

- https://github.com/yt-dlp/yt-dlp — downloader options and releases
- https://github.com/yt-dlp/yt-dlp/wiki/EJS — JavaScript runtime and challenge scripts
- https://github.com/yt-dlp/yt-dlp/wiki/FAQ — cookies and FFmpeg
- https://github.com/yt-dlp/yt-dlp/wiki/Extractors — YouTube account cautions

## Website resource list

In **Website downloads**, select a website in the upper queue. The lower table shows its discovered URLs, with active transfers and pending resources first. Drag the divider to adjust the two tables. Use the status filter, search box and Previous/Next buttons to browse up to 200 entries per page, or select entries and use **Copy URL**. If no website is selected, the first active or visible project is shown.

Queued resources are shown as Paused while the project is manually paused. The Queued filter includes these pending resources. The current transfer reports bytes actually present in the partial file and, when the HTTP response provides a usable total, its percentage. A dash means the size or percentage is unknown. A completed resource has been retrieved; its offline version is written when the crawler rebuilds links. During revision, a previously completed resource can become queued again. The table is read-only and does not change resource scheduling or crawl scope. Older partial files may not have a known total until their next transfer attempt.

For rebuilding after source changes, see the [Windows build guide](BUILD_WINDOWS.md).
