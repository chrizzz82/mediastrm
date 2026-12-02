# Changelog - Mediathek-STRM

All notable changes to this project will be documented in this file.  
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.6.0] - 2026-12-02 (Current: server-v29.py)

### Added
- **Subscription Health & Orphan Auto-Purge:**
  - `reconcile_state_with_disk()`: Automatically cleans orphaned entries from `state["entries"]` if physical `.strm` or `.mp4` files were manually deleted from storage.
  - `cleanup_inactive_subscriptions()`: Checks subscription validity against storage; if a subscription has zero media files on disk and zero entries, it is automatically terminated.
  - Automatically runs when loading the Library tab, running dead link sweeps, and cleaning duplicate files.
- **Subscription Management Controls:**
  - New UI button: `🧹 Inaktive Abos bereinigen` (instantly sweeps and removes all dead subscriptions with 0 local episodes).
  - New UI button: `❌ Alle kündigen` (allows one-click cancellation of all active subscriptions).
  - Status indicator in subscription table displaying exact local episode count (`N Folgen` in green vs `Inaktiv (0 Folgen)` in red).

---

## [1.5.0] - 2026-12-02 (Stand: server-v28.py)

### Added
- **Preserved Search Context:**
  - When importing a broadcast from the search view, the user remains on the search page (`?tab=search`) with the query string and selected channel preserved.
- **Dedicated Regional & Broadcaster Dropdown:**
  - Replaced the free-text channel input with a structured dropdown featuring German national networks, regional Third Programmes, and Alpine broadcasters.
- **Direct Live Input for Jellyfin Auth Verification:**
  - The test connection button reads the API key and URL directly from form fields in real-time, supporting `X-Emby-Token`, `Authorization: MediaBrowser Token="..."`, and `?api_key=...`.

### Changed
- **Opt-in Clean Slate on Fresh Install:**
  - Catalog presets and background synchronization disabled by default (`catalog_enabled: False`, `catalog_auto_sync: False`, `active_presets: []`).
- **Natural Terminology:**
  - Replaced `"Medien-Wurzelverzeichnis"` with `"Medien-Quelle (Jellyfin Speicherpfad)"`.

---

## [1.4.0] - 2026-12-01 (Stand: server-v27.py)

### Added
- **Dedicated Root Categories for Jellyfin:**
  - `Nachrichten`, `Regional`, `Krimis`, `Magazine`.
- **Year-Based Season Scheme for Daily Broadcasts:**
  - Organized under `Season YYYY` with `S{YYYY}E{MMDD} - YYYY-MM-DD - Title.strm`.
- **Dead Stream Scanner & Auto-Purge:**
  - Fast HTTP HEAD/Range health checks against CDN endpoints.

---

## [1.3.0] - 2026-11-30 (Stand: server-v26.py)

### Added
- Full DACH Public Broadcaster Coverage (ARD, ZDF, Arte, 3sat, KiKa, ORF, SRF).
- Extended catalog presets and real-time task progress bar.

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
