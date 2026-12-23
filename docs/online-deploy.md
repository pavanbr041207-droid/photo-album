# Free online deploy on Render

The repository root has a `Dockerfile`, so Render can build it directly. Render's free web service is small
(512 MB RAM, 0.1 CPU), so the defaults are tuned for small albums.

1. Put this repository on GitHub (public).
2. On https://render.com choose New, then Web Service, then Public Git Repository, paste the repository URL, Connect.
3. Settings: Language **Docker**, Branch **main**, Instance Type **Free**. Health Check Path `/healthz`.
4. Optional environment variable `ALBUM_ACCESS_CODE` (visitors must type it).
5. Deploy. Public-repository deploys are not automatic: use Manual Deploy, then Deploy latest commit, after each update.

Environment variables (defaults in the Dockerfile):

| Variable | Default | Meaning |
|---|---|---|
| `ALBUM_WORKERS` | 1 | threads used for analysis and PDF images |
| `ALBUM_MAX_FILES` | 80 | photos per album |
| `ALBUM_MAX_SESSION_MB` | 500 | total upload per album |
| `ALBUM_MAX_FILE_MB` | 40 | size of one photo |
| `ALBUM_MAX_SESSIONS` | 2 | albums on the server at once |
| `ALBUM_MAX_BUILDS` / `ALBUM_MAX_RENDERS` | 1 / 1 | albums built / PDFs made at once |
| `ALBUM_TTL_HOURS` | 3 | hours before a session and its photos are deleted |
| `ALBUM_MIN_FREE_MB` | 300 | refuse new albums when the disk has less free space |
| `ALBUM_ACCESS_CODE` | none | code needed to start an album |

A free instance sleeps after about 15 minutes without visitors and wakes in about a minute. Measured with one worker:
building 40 full-size (12 MP) photos used about 180 MB of memory.
