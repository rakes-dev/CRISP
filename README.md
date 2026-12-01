# CRISP — Crowd Recognition & Intelligent Surveillance Platform (Version 1.0)

A demonstration-ready control-room surveillance prototype built around face recognition
with **mandatory human-in-the-loop verification**. CRISP implements the frozen v1.0–v1.3
design baseline: one recognition engine driving multiple operational workflows, gated by
a monitoring session, with a full alert lifecycle and audit trail.

> Prototype scope. Uses **simulated data only**. Not connected to any real or government
> system. Age/gender produced by the model are treated as passive metadata and drive no
> feature.

---

## Architecture at a glance

```
                         ┌──────────────────────────────────────────┐
   Smartphone (BWC sim)  │  CameraStream  ──►  RuntimeState (frame)  │
        MJPEG / webcam ──►│      │                     │             │
                         │      ▼                     ▼             │
                         │  RecognitionWorker  ──►  Recognition     │
                         │  (samples @ N fps)        Engine         │
                         │      │                 (buffalo_l)       │
                         │      ▼                                   │
                         │  One engine ─► three target sets:        │
                         │   • Watchlist      (+ Handled suppress)  │
                         │   • Missing Person (own lifecycle)       │
                         │   • Observation    (own lifecycle)       │
                         │      │                                   │
                         │      ▼  candidate ≥ threshold            │
                         │  Snapshot + Pending-Review Alert  ──────►│──► Verification popup
                         └──────────────────────────────────────────┘     (Confirm / Dismiss)
```

- **Backend:** FastAPI (single process), server-rendered Jinja templates, vanilla JS.
- **Database:** SQLite (stdlib `sqlite3`, WAL mode) — full v1.2 schema.
- **Recognition:** InsightFace **buffalo_l** (512-dim embeddings, cosine similarity,
  configurable threshold 0.60) behind a single engine interface. Treated as a validated
  dependency; the app degrades gracefully and still runs if it is not installed.
- **Auth:** session cookies (Starlette `SessionMiddleware`), PBKDF2 password hashing.

## Modules (all seven implemented)

| # | Module | Where |
|---|--------|-------|
| 1 | Authentication & Access Control | `routers/auth.py`, `routers/admin_users.py`, `core/deps.py`, `core/security.py` |
| 2 | Watchlist Management | `routers/watchlist.py`, `repositories/watchlist.py` |
| 3 | Watchlist Identification (+ Handled suppression) | `recognition/worker.py`, `routers/alerts.py`, `repositories/handled.py` |
| 4 | Missing Person Search | `routers/missing_person.py`, `repositories/missing_person.py` |
| 5 | Observation Watchlist | `routers/observation.py`, `repositories/observation.py` |
| 6 | Alert System (lifecycle + verification) | `routers/alerts.py`, `static/js/alerts.js`, `repositories/alerts.py` |
| 7 | Logging & Audit | `routers/logs.py`, `repositories/logs.py` |
| + | Monitoring Session model | `routers/sessions.py`, `repositories/sessions.py` |
| + | Live Feed & Face Detection | `recognition/camera.py`, `routers/live.py` |

---

## Quick start

```bash
# 1. (recommended) create a virtual environment with Python 3.11+
python -m venv .venv && source .venv/bin/activate

# 2. install dependencies (includes the buffalo_l recognition stack)
pip install -r requirements.txt

# 3. run — the database is created and seeded automatically on first start
python run.py
```

Open http://127.0.0.1:8000 and sign in.

### Demo accounts (seeded on first run)

| Role | Username | Password |
|------|----------|----------|
| Admin | `admin` | `admin123` |
| Authority | `authority` | `authority123` |
| Staff (Operator) | `operator` | `operator123` |

A small simulated watchlist is also seeded. If InsightFace is installed when you first
run, embeddings are computed for the seeded faces so identification can be demonstrated
end to end.

---

## Connecting the camera (BWC simulation)

With `CRISP_CAMERA_SOURCE=auto` (the default), CRISP tries a device camera
visible to the server and then the stream URL in `CRISP_CAMERA_IP_URL`.
If neither supplies frames, open Live Surveillance on localhost or over
HTTPS and click **Open webcam controls**. In the camera window, click
**Enable browser webcam** and grant permission. Keep the camera window open
while switching between Observation and other CRISP pages. Stop the feed
from the camera window or close it when finished.
CRISP retries the server sources in the background and switches back when
one delivers a frame. Live Surveillance shows the active source.

To pin a single source, set `CRISP_CAMERA_SOURCE` to a camera index such as
`0`, a stream URL such as `http://192.168.1.50:8080/video`, or `browser`.

---

## Operating flow

1. **Operator** starts a **monitoring session** (dashboard or live screen) — this gates surveillance.
2. **Operator** starts **surveillance** on the live screen. The worker samples the feed,
   detects faces, and matches them against the three target sets using the one engine.
3. A candidate match opens the **verification popup** (reference vs. live capture, with the
   confidence score). The operator **Confirms** or **Dismisses**.
4. For a confirmed **Watchlist** match, the operator may **Mark as Handled** — suppressing
   further alerts for that individual **for the rest of this session only**. The watchlist
   record is never modified, so the person matches normally in any future session.
5. Alerts proceed through **Acknowledged → Archived**. Everything is written to the audit log.

---

## Configuration

All settings have safe defaults; copy `.env.example` to `.env` to override. Key tunables:

| Variable | Default | Meaning |
|----------|---------|---------|
| `CRISP_SIMILARITY_THRESHOLD` | `0.60` | Cosine threshold for a candidate match |
| `CRISP_PROCESSING_FPS` | `4` | Frames per second actually processed (not every frame) |
| `CRISP_CAMERA_SOURCE` | `auto` | Automatic selection, webcam index, stream URL, or `browser` |
| `CRISP_CAMERA_IP_URL` | Empty | IP webcam stream used in automatic mode |
| `CRISP_ALERT_COOLDOWN_SECONDS` | `20` | Debounce before re-alerting the same target |
| `CRISP_ONNX_PROVIDERS` | `CPUExecutionProvider` | Add `CUDAExecutionProvider` for GPU |

---

## Database / seed maintenance

```bash
python -m app.database.seed            # seed only if empty
python -m app.database.seed --reset    # wipe all data and reseed
```

## Smoke test

```bash
python smoke_test.py
```

Exercises login/RBAC, every page, and the full alert lifecycle including Handled
suppression — with no camera or InsightFace required.

---

## Design mapping notes

- **`facial_reference_data` → two columns.** The design's conceptual reference-data field
  ("image path + face encoding") is stored physically as `reference_image_path` (display /
  enrollment) and `face_embedding` (JSON 512-dim, used for matching). This is the
  embedding-first decision from v1.3, not a redesign.
- **Handled suppression is the only suppression mechanism**, applies to Watchlist
  Identification only, and is a row-existence check on
  `session_handled_matches (session_id, watchlist_record_id)`.
- **Confidence score = cosine similarity** from the engine, surfaced consistently in the
  popup, alerts and logs.
- **Observation entries are human-originated only** — captured by operator action from the
  live feed with a typed reason. CRISP performs no behaviour, threat or
  suspicious-activity analysis.

## Project layout

```
crisp/
├── run.py                 # launcher
├── requirements.txt
├── .env.example
├── smoke_test.py
└── app/
    ├── main.py            # app wiring, lifespan, middleware
    ├── config.py
    ├── database/          # schema.sql, db layer, seed
    ├── core/              # security, deps (RBAC), media, templating
    ├── recognition/       # engine, matcher, camera, worker, state
    ├── repositories/      # one module per table/domain
    ├── routers/           # auth, pages, sessions, watchlist, live,
    │                      #   alerts, missing_person, observation,
    │                      #   admin_users, logs
    ├── templates/         # Jinja screens (control-room console)
    └── static/            # crisp.css, crisp.js, live.js, alerts.js
```
## Docker

Run CRISP with Docker Engine in Linux container mode and Docker Compose.
Create `.env` from `.env.example` if it does not exist, then set a unique
`CRISP_SECRET_KEY` and the appropriate `CRISP_CAMERA_SOURCE`.

```sh
docker compose up --build --detach --wait --wait-timeout 330
docker compose logs --follow crisp
```

Open http://127.0.0.1:8000/login. Set `CRISP_HTTP_PORT` in `.env` to change
the host port. Compose sets the container's listen address, port, database
path, and media path. It starts one application process and stores SQLite
and media in the `data` volume and InsightFace models in the `models` volume.
Existing local databases and media remain on the host. Back up the volumes
before deleting them or running `docker compose down --volumes`.

Use a stream URL reachable from the container for an IP camera. For a local
webcam on a Linux Docker host, map the appropriate `/dev/video*` device in a
Compose override and grant the container user access to the device's group.
Use the browser webcam option for a Windows webcam outside the Docker Desktop
Linux container. Run `docker compose up -d` after changing camera settings. The first
start can take several minutes while InsightFace attempts to download the
model. The health check confirms the login page responds. Camera and model
availability are reported separately by the app.

## GitLab CI/CD

Push the repository to a GitLab project with its Container Registry enabled.
The build job uses a Linux Docker runner with privileged Docker-in-Docker
support. It builds the image, verifies the recognition dependencies import,
and checks that the app serves its login page without a camera or network.
Protected default-branch and protected tag pipelines publish the tested
image to the GitLab Container Registry under the full commit SHA.

To enable deployment, register a dedicated protected Linux shell runner on
the destination host with the `crisp-deploy` tag and access to Docker and
Docker Compose. Make `/etc/crisp/crisp.env` readable by that runner and
populate it from `.env.example` with the deployment's own secret key and
camera settings. Set the protected GitLab variable `CRISP_DEPLOY_ENV_FILE`
if you use a different location.

Create a protected release tag and run its manual `deploy` job. The job
pulls the digest recorded by that pipeline and updates the single `crisp`
Compose project, preserving its named volumes. The published port binds to
localhost on the destination host. Change the seeded demo passwords before
making a fresh instance reachable from outside that host.
