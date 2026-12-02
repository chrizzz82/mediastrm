# Changelog - Mediathek-STRM

All notable changes to this project will be documented in this file.  
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.6.0] - 2026-12-02 (Current: server-v31.py)

### Added
- **Paused Subscriptions Management ("Angehaltene Abonnements"):**
  - Subscriptions can now be paused via `⏸️ Anhalten` without deleting files on disk or losing the subscription tracking.
  - Dedicated secondary table for **Angehaltene Abonnements** directly beneath active subscriptions.
  - Reactivation button `▶️ Wieder aktivieren` seamlessly restores paused subscriptions to active state.
  - Background synchronization (`run_subscription_sync`) and orphan auto-purging (`cleanup_inactive_subscriptions`) safely ignore paused subscriptions.
- **Instant Deletion Feedback & Persistent Progress Bar:**
  - `showInstantProgress()`: Triggers instant client-side feedback the millisecond a deletion or pause action is clicked.
  - Server-side asynchronous execution (`safe_remove_path`) with step-by-step progress tracking, permission pre-checks (`0o777` chmod), and empty folder cleanup.
  - Visual completion banner displayed for 3 seconds upon finishing with success status (`✓ ...`).
- **Deep Recursive Deletion for Entire Shows & Folders:**
  - Deleting a show sweeps matching directories across the whole `/media` tree, including category subfolders and root-level directories.
  - Cascading cleanup: When all episodes in a season or show are deleted, the parent `Season` and show folders (`tvshow.nfo`, posters, backdrops) are purged automatically.
- **Broadcaster & Channel Selection Context:**
  - Search query strings and regional broadcaster filters persist upon importing broadcasts.
  - Complete coverage for German regional Third Programmes (WDR, NDR, MDR, BR, SWR, HR, rbb, Radio Bremen, SR) and Alpine channels (ORF, SRF).
- **Direct Live Authentication for Jellyfin:**
  - Live inspection of Jellyfin parameters with multi-method headers (`X-Emby-Token`, `Authorization: MediaBrowser Token="..."`, and query params).

---

## [1.4.0] - 2026-12-01 (Stand: server-v27.py)

### Added
- Dedicated Root Categories: `Nachrichten`, `Regional`, `Krimis`, `Magazine`.
- Year-Based Season Scheme: `S{YYYY}E{MMDD} - YYYY-MM-DD - Title.strm`.
- Dead Stream Scanner & Auto-Purge via HTTP HEAD/Range requests.

---

## [1.3.0] - 2026-11-30 (Stand: server-v26.py)

### Added
- Full DACH Public Broadcaster Coverage (ARD, ZDF, Arte, 3sat, KiKa, ORF, SRF).
- Real-time task progress bar and global task cancellation.

---

## [1.2.0] - 2026-11-28

### Changed
- Direct CDN streaming without proxy overhead by default.

---

## [1.1.0] - 2026-11-28

### Added
- 3-tier thumbnail extraction engine and subtitle download.

---

## [1.0.0] - 2026-11-27

### Initial Release
- FastAPI web service, MediathekViewWeb integration, STRM pointer generation, and Jellyfin NFO creation.
