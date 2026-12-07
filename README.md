# System Overview & Architecture: Mediathek-STRM

## Purpose

Mediathek-STRM bridges the gap between European public broadcasters, open video archives, and private media servers (Jellyfin/Emby). It eliminates the trade-off between wasting gigabytes of local storage for fleeting broadcasts and manually searching individual broadcaster apps.

---

## Architecture

The system consists of a single containerized FastAPI daemon with five core subsystems:

```text
┌────────────────────────────────────────────────────────┐
│                    Web UI (FastAPI)                    │
│  [Catalog]  [Discover & Channels]  [Search]  [Settings]│
└──────────────────────────┬─────────────────────────────┘
                           │
 ┌─────────────────────────┼─────────────────────────────┐
 │                         │                             │
 ▼                         ▼                             ▼
Broadcaster Engine       External Engine               Storage & Sync Engine
(MediathekViewWeb API)   (yt-dlp + Whitelist)          (Filesystem & Jellyfin)
 - ARD / ZDF / 3sat       - Netzkino / Moviedome       - .strm generator
 - Arte / KiKa            - CiNENET / Grjngo           - .mp4 background queue
 - ORF / SRF              - Archive.org                - .nfo & artwork writer
                          - 720p/1080p muxer           - Dead link cleaner
                                                       - Jellyfin API webhook
```

### 1. Broadcaster Indexing Engine
- Queries the open MediathekViewWeb API across all public service networks in the DACH region.
- Extracts native direct progressive MP4 URLs and HLS manifests (`.m3u8`).
- Generates 0-MB `.strm` text files directly pointing to broadcaster CDNs.

### 2. Verified External Movie Engine
- Scans selected video platforms using `yt-dlp`.
- **Zero-Trust Whitelist Filter:** Enforces a strict publisher verification layer. Only channels belonging to official distributors (Plaion, Koch Media, Spotfilm Networx, CiNENET) and public-domain archives pass through.
- **Title Sanitizer:** Normalizes video titles by stripping promotional emojis, clickbait strings, and year markers, falling back to official synopsis metadata when necessary.
- **Quality Lock:** Locks resolution to 720p/1080p (`bestvideo[height<=1080]+bestaudio`) and remuxes streams into clean `.mp4` containers.

### 3. Metadata & Artwork Pipeline
- Creates Kodi/Jellyfin compatible `.nfo` files adhering to the `<movie>` and `<episodedetails>` XML standards.
- Downloads high-resolution thumbnail artwork (`poster.jpg` / `<filename>-thumb.jpg`) with an automated fallback mechanism.

### 4. Background Queue & Synchronization
- Asynchronous multi-worker download queue (`ThreadPoolExecutor`) with real-time transfer tracking (speed, percentage, ETA).
- Scheduled synchronization daemon checks subscribed shows for new broadcast releases and removes expired links.
- Emits webhook notifications to the configured Jellyfin API to trigger non-intrusive partial library scans.

---

## Core Workflows

1. **Zero-Byte Strm Streaming:**
   - Selected title -> `.strm` written to `/media/...` -> Jellyfin reads URL -> Direct client playback from broadcaster CDN.
2. **Offline Archiving:**
   - Selected title -> Enqueued in background worker -> `yt-dlp` pulls and remuxes to `.mp4` -> NFO and poster generated -> Jellyfin library updated -> User notified.
3. **Daily Show Subscription:**
   - Configured preset (e.g. *Tagesschau*, *Tatort*) -> Background cron checks MediathekViewWeb -> Automatically adds latest broadcast under `Season YYYY / S{YYYY}E{MMDD}`.
