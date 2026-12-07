# Changelog

## [1.6.0] - 2026-12-07

### Added
- **Legal Channel Whitelist (Zero Trust):**
  - Restricted external movie discovery strictly to verified, officially licensed German distributors (Netzkino / Plaion Pictures, Moviedome DE, CiNENET Deutschland, Grjngo Western, Screamfest, Sci-Fi Central).
  - Hardcoded signature filtering to block unauthorized third-party uploads, pirate bot accounts, and warez domains.
- **Clean Movie Title Parser (`clean_movie_display_title`):**
  - Automated cleanup of promotional emojis and YouTube SEO clickbait strings (`New Full Movie in 2026`, `Best Action Movie`, `Ganzer Film Deutsch`, etc.).
  - Fallback parser extracting genuine movie titles from official distributor metadata descriptions.
- **Resolution Lock (720p–1080p Full-HD):**
  - Download pipeline strictly enforces `bestvideo[height<=1080]+bestaudio/best[height<=1080]/best` with automated MP4 remuxing to eliminate low-bitrate 360p streams and oversized 4K files.
- **Genre Matrix Filter:**
  - Integrated quick-filter genre tags (`Action & Thriller`, `Sci-Fi & Fantasy`, `Crime`, `Horror`, `Western`, `Comedy`, `Drama`, `Documentaries`) in the Discover view.
- **UI & Modal Improvements:**
  - Floating download progress modal is now vertically resizable via mouse grab handle (`resize: vertical`).
  - Dismissing (`✕`) or canceling downloads now runs asynchronously without triggering full page reloads or view resets.

### Changed
- **Direct MP4 Downloads for YouTube Sources:**
  - Replaced the `.strm` option on YouTube cards with a dedicated `[ ⬇️ Download MP4 ]` action to prevent playback failures caused by YouTube DASH audio/video separation in Jellyfin.
  - Public broadcaster (ARD, ZDF, Arte, 3sat) and Archive.org items retain both `[ ⚡ STRM (0 MB) ]` and `[ ⬇️ MP4 ]`.

### Fixed
- Fixed download failures on Moviedome and CiNENET caused by strict `m4a` audio filters; switched to universal `bv*+ba/b` stream combination.
- Fixed download progress hang at 0% by reading live stdout from `yt-dlp`.
- Fixed modal re-opening bug after manual dismissal using `sessionStorage`.
- Fixed broken public broadcaster poster URLs in the Discover view (`/api/oerr-cover`).

---

## [1.5.0] - 2026-12-04

### Added
- **Multi-Source Discover Engine:**
  - Integrated public broadcasters (ARD, ZDF, Arte, 3sat, KiKa, ORF, SRF), curated free movie channels, and Archive.org classic movies in a unified browsing view.
- **Base64 Payload Serialization:**
  - Completely hardened 1-click import actions against JSON syntax parsing errors caused by quotes, apostrophes, and special characters.

### Fixed
- Fixed missing series artwork fallback in Jellyfin by embedding category-level fallback posters.
- Resolved race conditions in multi-threaded catalog synchronization.

---

## [1.4.0] - 2026-12-01

### Added
- **Dedicated Jellyfin Library Categories:**
  - `Nachrichten`: Isolated library for daily news (*Tagesschau*, *Tagesthemen*, *heute*, *heute journal*, *ZDF spezial*, *Brennpunkt*).
  - `Regional`: Isolated storage for regional third-programme magazines (*WDR Lokalzeit*, *NDR Hamburg Journal*, *Hallo Niedersachsen*, *BR Abendschau*, etc.).
  - `Krimis`: Dedicated library for *Tatort*, *Polizeiruf 110*, and related crime series to keep the main series library clean.
  - `Magazine`: Dedicated section for consumer and investigative magazines (*WISO*, *Markt*, *Plusminus*, *c't magazin*).
- **Yearly Season System for Daily Broadcasts:**
  - Daily formats automatically structured under `Season YYYY`.
  - Chronological sorting schema: `S{YYYY}E{MMDD} - YYYY-MM-DD - Title.strm`.
- **Dead-Link Detection & Auto-Purge:**
  - Automated HTTP HEAD availability check detecting `404 Not Found`, `410 Gone`, and `403 Forbidden` responses.
  - Automatically unlinks expired `.strm` files, metadata `.nfo` files, and orphaned folders.
  - Added manual trigger button in Web UI: `🧹 Clean dead links`.

### Fixed
- Prevented regional broadcast variants (e.g., regional WDR editions) from polluting main series structures.
- Eliminated invalid phantom seasons on daily shows lacking traditional episode numbers.

---

## [1.3.0] - 2026-11-30

### Added
- **Full DACH Broadcaster Coverage:**
  - Seamless integration across ARD, ZDF, Arte, 3sat, KiKa, ORF (Austria), and SRF (Switzerland).
- **Curated Catalog Presets:**
  - Preconfigured sections for Talk Shows, Satire & Comedy, History, True Crime, Cooking, Health, and Kids.
- **Task Management & Progress:**
  - Real-time progress bar with percentage indicators in the web dashboard.
  - Global cancellation handler (`/api/cancel`) for active sync and import tasks.

---

## [1.2.0] - 2026-11-28

### Changed
- **Direct CDN Streaming (Direct Play):**
  - Standardized `.strm` generation using direct, unencrypted HTTPS CDN stream URLs.
  - Completely bypassed internal video proxying, eliminating HTTP 405 errors during Jellyfin `ffprobe` checks and offloading server CPU and bandwidth.

### Fixed
- Fixed stream redirection failures on external scraper links.
- Automated filtering of accessible duplicate audio streams (audio description / DGS sign language tracks) during import.

---

## [1.1.0] - 2026-11-28

### Added
- **Three-Tier Artwork Engine:**
  1. Native broadcast thumbnail extraction from API metadata.
  2. Web scraper fallback for official high-resolution show posters.
  3. Frame capture via `ffmpeg` at 00:01:00 for guaranteed thumbnails in Jellyfin.
- Automated creation of `poster.jpg`, `backdrop.jpg`, and season posters (`seasonXX-poster.jpg`).
- Automatic retrieval of German subtitle tracks (`.de.vtt` / `.de.srt`).

---

## [1.0.0] - 2026-11-27

### Initial Release
- FastAPI-powered web companion and sync manager.
- MediathekViewWeb API integration for German public broadcasting.
- Support for zero-byte `.strm` streaming pointers or offline `.mp4` downloads.
- Automatic creation of Kodi/Jellyfin-compliant XML metadata (`tvshow.nfo`, `episodedetails`, `movie`).
- Automated Jellyfin library refresh triggered via API token.
