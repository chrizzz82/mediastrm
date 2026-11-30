# Mediathek-STRM for Jellyfin



Bring German, Austrian, and Swiss public broadcasting archives (ARD, ZDF, Arte, 3sat, KiKa, ORF, SRF) into Jellyfin and Emby without eating up local disk space.



Mediathek-STRM runs as a self-hosted web app and sync manager that creates .strm files or downloads .mp4 files on demand.



## Features



- Zero-byte streaming (.strm): Streams directly from broadcaster CDNs in 1080p/720p without storing video files locally.

- Optional MP4 downloads: Switch individual episodes from .strm to .mp4 with one click when you want a permanent local copy.

- Seasons & episodes: Parses seasons (Season 01, Season 02) and SxxExx patterns so Jellyfin matches shows cleanly.

- Metadata & artwork: Writes .nfo files for Kodi/Jellyfin, episode thumbnails, and folder posters (folder.jpg, poster.jpg), with an ffmpeg frame-grab fallback.

- 21 DACH presets: Built-in categories for crime/Tatort, documentaries, talk shows, comedy/satire, history, cooking, kids, and ORF/SRF programming.

- Background sync: Checks subscribed shows for new episodes and cleans up expired links.

- Duplicate janitor: Cleans up leftover files, mismatched names, and orphaned metadata on disk.

- Direct Play: Avoids forced server-side transcoding and keeps CPU load low during playback.



## Quick Start (Docker Compose)



```yaml

services:

  mediathek-strm:

    image: ghcr.io/chrizzz82/mediathek-strm:latest

    container_name: mediathek-strm

    restart: unless-stopped

    ports:

      - "8082:8082"

    environment:

      - BASE_URL=http://<YOUR_SERVER_IP>:8082

      - JELLYFIN_URL=http://<YOUR_SERVER_IP>:8096

      - JELLYFIN_API_KEY=<YOUR_JELLYFIN_API_KEY>

      - MEDIA_ROOT=/media

    volumes:

      - /path/to/media:/media

      - ./data:/data

```



The web UI listens on port 8082.



## Jellyfin Library Setup



Map separate Jellyfin libraries to the generated folders so your content stays organized:



- Movies (Type: Movies) -> /media/Filme

- Series & Crime (Type: Shows) -> /media/Serien

- Documentaries & Knowledge (Type: Shows) -> /media/Dokus, /media/Wissen

- Kids & Family (Type: Shows) -> /media/Kinder



## Legal Note



Streams come from publicly reachable endpoints of German, Austrian, and Swiss public broadcasters indexed via MediathekViewWeb, with no DRM circumvention or decryption involved.
