# Changelog - Mediathek-STRM

All notable changes to this project will be documented in this file.  
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.7.0] - 2026-12-02 (Current: server-v30.py)

### Added
- **Live Progress Bar for Deletion Operations:**
  - Deleting shows, individual episodes, or subscriptions with file cleanup now runs asynchronously with live progress tracking (`progress_state`), updating the top progress bar and displaying completion messages.
- **Cascading File & Folder Cleanup:**
  - When deleting an individual episode (`/delete/{entry_id}`), all matching `.strm`, `.mp4`, `.nfo`, `.de.srt`, `.de.vtt`, and `-thumb.jpg` files are deleted.
  - Automatically prunes empty `Season` folders and cleans show root folders (`tvshow.nfo`, `poster.jpg`, `backdrop.jpg`) if no media files remain.
- **Combined "Kündigen & Löschen" for Subscriptions:**
  - Added a dedicated button in the subscription table to terminate an ongoing subscription and delete all associated media files and directories from storage in one action.
- **Explicit Show Deletion:**
  - Renamed and restyled the show deletion button to `🗑️ Sendung & alle Dateien löschen` with comprehensive directory recursion to guarantee zero leftover files.

---

## [1.6.0] - 2026-12-02 (Stand: server-v29.py)

### Added
- **Subscription Health & Orphan Auto-Purge:**
  - Automatically cleans orphaned entries from `state["entries"]` if physical files were deleted.
  - Automatically purges subscriptions that have 0 episodes on disk and in database.
- **Subscription Status Column:**
  - Visual indicator showing local episode counts or `Inaktiv (0 Folgen)`.

---

## [1.5.0] - 2026-12-02 (Stand: server-v28.py)

### Added
- **Preserved Search Context:**
  - Search query and broadcaster selection persist after importing items.
- **Regional Broadcaster Dropdown:**
  - Fast selection for Third Programmes (WDR, NDR, MDR, BR, SWR, HR, rbb, etc.) and Alpine networks (ORF, SRF).
- **Direct Live Input for Jellyfin Auth:**
  - Fixed false `401 Unauthorized` responses by sending multi-method authentication headers.

---

## [1.4.0] - 2026-12-01 (Stand: server-v27.py)

### Added
- **Dedicated Root Categories:** `Nachrichten`, `Regional`, `Krimis`, `Magazine`.
- **Year-Based Season Scheme:** `S{YYYY}E{MMDD} - YYYY-MM-DD - Title.strm`.
- **Dead Stream Scanner & Auto-Purge:** HTTP HEAD/Range health checks.

---

## [1.3.0] - 2026-11-30

### Added
- Full DACH Public Broadcaster Coverage (ARD, ZDF, Arte, 3sat, KiKa, ORF, SRF).
