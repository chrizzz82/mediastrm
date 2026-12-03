# Changelog - Mediathek-STRM

All notable changes to this project will be documented in this file.  
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.6.0] - 2026-12-03 (Build: server-v34.py)

### Added
- **Multi-Media-Server Integration (Plex, Emby & Kodi Support):**
  - Dedicated configuration fields for Plex Server URL and Plex Token (`X-Plex-Token`).
  - Integrated live connectivity check for Plex (`/api/test-plex`) with detailed diagnostics (server reachability and 401 authentication status).
  - Automated dual-refresh engine: Triggering background library refreshes on both Jellyfin/Emby (`/Library/Refresh`) and Plex (`/library/sections/all/refresh`) following any import, upgrade, or deletion.
  - Native out-of-the-box support for Kodi and Emby via standardized NFO metadata and folder structures.
- **Paused Subscriptions ("Pause & Resume"):**
  - Ability to pause subscriptions (`⏸️ Anhalten`) on demand without deleting files or losing subscription states.
  - Dedicated secondary overview table for *Paused Subscriptions* directly inside the Library Management view.
  - One-click reactivation via `▶️ Wieder aktivieren`.
  - Paused subscriptions are protected from periodic background synchronizations and orphaned subscription cleanup jobs.
- **Detailed Metadata & Episode Preview in Search:**
  - Search results now render full public broadcast synopsis texts (plot / storyline teaser).
  - Displays original broadcast air date, runtime in minutes, and title of the latest available episode.
  - Collapsible episode preview table (`Beiträge anzeigen ▾`) to inspect individual episodes prior to importing.
- **Deep Recursive Media Folder Deletion:**
  - The deletion handler now passes the exact filesystem path of the selected show.
  - Recursive sweeps across the entire `/media` directory tree, automatically normalizing channel suffixes (e.g. `(ARD)`) and purging empty season and show folders (`tvshow.nfo`, poster images).

### Fixed
- **Status Toast Flickering & Page Reload Loop Resolved:**
  - Completely removed disruptive `window.location.reload()` calls from background polling. Eliminates accidental page refreshes while typing search queries or configuring imports.
  - The backend clears and consumes status messages (`last_msg`) upon delivery, preventing post-cancellation infinite polling loops.
  - Converted status notification box into a floating toast overlay (`position: fixed; top: 14px; right: 18px;`). Prevents UI layout shifts.
  - Added an instant close button (`✕`) to dismiss toast notifications manually.
- **Catalog Streamlining:**
  - Removed redundant "Add custom show to catalog" section from the *ÖRR Mediathek* tab (now fully superseded by the dedicated *Mediathek-Suche* tab).

---

## [1.4.0] - 2026-12-01 (Build: server-v27.py)

### Added
- **Dedicated Root Categories:**
  - `Nachrichten`: Isolated library for daily news broadcasts (*Tagesschau*, *Tagesthemen*, *heute*, *heute journal*, *ZDF spezial*, *Brennpunkt*).
  - `Regional`: Isolated directory for regional third channels and local news (*WDR Lokalzeit*, *NDR Hamburg Journal*, *Hallo Niedersachsen*, *BR Abendschau*, *MDR Sachsenspiegel*, *SWR Landesschau*, etc.).
  - `Krimis`: Separate library for crime series (*Tatort*, *Polizeiruf 110*) to prevent cluttering primary TV show libraries.
  - `Magazine`: Dedicated category for consumer advice and magazine shows (*WISO*, *Markt*, *Plusminus*, *c't magazin*).
- **Year-Based Season Numbering Scheme for Daily Formats:**
  - Daily news and regional shows automatically group into `Season YYYY`.
  - Standardized naming format `S{YYYY}E{MMDD} - YYYY-MM-DD - Title.strm` ensuring chronological sorting with newest broadcasts on top.
- **Dead-Stream Scanner & Auto-Purge:**
  - Fast HTTP HEAD/Range requests to detect expired streams (`404 Not Found`, `410 Gone`, `403 Forbidden`).
  - Automated deletion of expired `.strm` files, accompanying `.nfo` metadata, and cached artwork.
  - Automatic removal of orphaned season and show directories.
  - Dedicated dashboard action button: `🧹 Tote Links bereinigen`.
  - Runs automatically during daily background sync routines.

### Fixed
- Resolved collision between regional *WDR Lokalzeit* editions and main series folders.
- Eliminated phantom seasons for daily formats lacking conventional episode numbers.

---

## [1.3.0] - 2026-11-30 (Build: server-v26.py)

### Added
- **Full DACH Public Broadcaster Coverage:**
  - Complete integration of ARD, ZDF, Arte, 3sat, KiKa, ORF (Austria), and SRF (Switzerland).
- **Expanded Preset Catalog:**
  - Curated presets for Talk Shows, Satire & Comedy, History, True Crime, Cooking, Health, and Kids.
- **Task Management & Progress Monitoring:**
  - Real-time progress bar with percentage tracking in the web dashboard.
  - Global task cancellation endpoint (`/api/cancel`) for active sync and download tasks.

---

## [1.2.0] - 2026-11-28

### Changed
- **Direct CDN Streaming (Direct Play):**
  - Standardized on direct HTTPS stream URLs inside `.strm` files.
  - Prevents HTTP 405 errors during `ffprobe` scans and relieves the host server of proxy video bandwidth.

### Fixed
- Fixed URL forwarding issues on external scraper links.
- Automatically filters out accessible duplicate streams (Audio Description / DGS sign language).

---

## [1.1.0] - 2026-11-28

### Added
- **3-Tier Thumbnail Engine:**
  1. Direct extraction of high-resolution stills from broadcast metadata.
  2. Fallback website crawler.
  3. Guaranteed video frame capture via `ffmpeg` at 00:01:00 for missing artwork.
- Automatic creation of `poster.jpg`, `backdrop.jpg`, and season posters (`seasonXX-poster.jpg`).
- Automatic German subtitle extraction (`.de.vtt` / `.de.srt`).

---

## [1.0.0] - 2026-11-27

### Initial Release
- FastAPI-based backend and web management interface.
- MediathekViewWeb API integration.
- Import media as 0 MB `.strm` stream pointers or local `.mp4` downloads.
- Automatic generation of Jellyfin/Kodi-compliant NFO metadata (`tvshow.nfo`, `episodedetails`, `movie`).
- Automated Jellyfin library refresh via API key.
