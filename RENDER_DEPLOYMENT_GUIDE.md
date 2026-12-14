# Deploy ASO A's CBT Exam Prep on Render

## Important: choose persistent storage
This build uses SQLite and stores the database, student photos, note attachments, backups, and login secret under `CBT_DATA_DIR`. The included `render.yaml` mounts a Render persistent disk at `/var/data` and sets `CBT_DATA_DIR=/var/data`. The disk requires a paid Render web service. Do not deploy this SQLite build on a Free web service: its filesystem is ephemeral, so uploaded files and the database can disappear on restart/redeploy.

## Deploy using the included Blueprint
1. Extract the ZIP and push the contents of `ASO_As_CBT_Exam_Prep` to a GitHub repository (or put this folder at the repository root).
2. In Render, choose **New → Blueprint** and connect the repository containing `render.yaml`.
3. Review the service. The blueprint configures a paid Starter web service, a 1 GB persistent disk mounted at `/var/data`, `CBT_DATA_DIR`, the build command, Gunicorn start command, and `/healthz` health check.
4. Deploy and wait for `/healthz` to report healthy.
5. Open the service URL and sign in with the initial administrator credentials only if this is a fresh database. Immediately change the default `admin` password. If you already have a database, use the portal's backup/restore process or migrate it before inviting students.

## Manual Render settings
- Runtime: Python 3
- Root directory: `ASO_As_CBT_Exam_Prep` (omit if the files are at repository root)
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --workers 1 --threads 8 --timeout 120 wsgi:app`
- Health check path: `/healthz`
- Persistent disk mount path: `/var/data` (paid service required)
- Environment variable: `CBT_DATA_DIR=/var/data`

## Why one worker?
The current portal uses SQLite. This deployment keeps one Gunicorn worker and uses request threads. Do not scale this SQLite deployment to multiple instances; Render persistent disks are attached to a single instance. For multi-instance growth, migrate the database to Render Postgres and move uploaded files to shared object storage.

## Backups
The portal's automatic and on-demand SQLite backups remain enabled and are stored under `/var/data/backups`. Download backups regularly and keep a separate copy outside Render. A persistent disk is not a substitute for an independent backup.

## Before going live
- Change the default administrator password immediately.
- Test student login, exam submission, released results, notes preview/download, student photos, analytics, question timing, and backup download/restore.
- Confirm uploaded notes and photos still exist after a manual restart/redeploy.
- Restrict admin accounts and use strong unique passwords.
- Keep a separate offline backup before each upgrade.

## Free plan warning
Render Free web services do not support persistent disks and spin down after 15 minutes of inactivity. This SQLite build is therefore not safe for real student records on a Free web service. Use a paid web service with a persistent disk, or ask for a Postgres-backed deployment variant.
