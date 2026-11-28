# Mediathek-STRM

Jellyfin & OpenMediaVault Companion für Mediathek-Suche (ARD, ZDF, Arte, 3sat, SRF, ORF) & STRM/MP4-Erstellung.

## Struktur
- `server.py`: FastAPI Backend & Web-UI
- `Dockerfile`: Container-Image mit Python 3.12 & FFmpeg
- `docker-compose.yml`: Compose-Setup für OpenMediaVault
- `.github/workflows/docker-build.yml`: Multi-Arch Build & GHCR-Push
- `jellyfin-plugin/`: Natives Jellyfin-C#-Plugin & Manifest
