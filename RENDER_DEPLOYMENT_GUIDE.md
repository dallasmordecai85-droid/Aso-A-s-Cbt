# Deploy ASO A's CBT Exam Prep on Render Free + Supabase

This deployment uses **Supabase PostgreSQL as the live database** when `DATABASE_URL` is set. SQLite remains available only for the local Windows/desktop build when `DATABASE_URL` is absent.

## 1. Prepare Supabase

1. Open your Supabase project and go to **Project Settings → Database → Connection string**.
2. Select the URI connection string. For Render, use the Supabase **Session pooler** connection if the direct database host is not reachable over IPv4.
3. Copy the connection URI and replace its password placeholder with your database password. Do not commit this URI to GitHub or paste it into public messages.

## 2. Deploy to Render Free

1. Push the contents of `ASO_As_CBT_Exam_Prep` to a GitHub repository.
2. In Render, choose **New → Blueprint** and connect that repository.
3. Render reads `render.yaml`, installs `requirements.txt`, and starts `gunicorn ... wsgi:app`.
4. In the Render service's **Environment** settings, add `DATABASE_URL` with the Supabase PostgreSQL URI. The Blueprint marks this value as secret/manual.
5. Deploy. The `/healthz` endpoint performs a real database ping; it will fail if Supabase is unreachable or the URI is wrong.

## 3. First login

On a brand-new Supabase database, the app creates the portal tables and seeds the default subjects and initial administrator account (`admin` / `admin123`). Change that password immediately. Do not use the default credentials for a public school deployment.

## 4. Important storage notes

- Student, teacher, question, exam, answer, attempt, and result records are stored in Supabase PostgreSQL.
- Render Free has an ephemeral filesystem. Existing local file uploads (student photos and note attachments) are **not** automatically moved into Supabase Storage by this database migration. They may be lost after a redeploy/restart. A separate Supabase Storage integration is required to make those uploaded files persistent.
- SQLite automatic file backups are disabled for the Supabase deployment. Use Supabase's database backup/export facilities and keep an independent backup.
- Render Free services can spin down after inactivity. The first request after spin-down may take time to start.

## 5. Local Windows build

If `DATABASE_URL` is not set, the desktop application continues to use its local SQLite `cbt.db` file. Do not set the hosted Supabase URI on a school computer unless you intentionally want that desktop installation to use the shared cloud database.

## 6. Pre-launch checks

Test administrator and student login, teacher permissions, student uploads/imports, question upload, exam creation, per-question timing, exam submission, theory marking, result publication, analytics, notes, and results exports before inviting candidates.


## Supabase-only database mode (required on Render)

This deployment is configured to use Supabase PostgreSQL exclusively. The `render.yaml` sets `ASO_REQUIRE_SUPABASE=1`; the application will fail at startup if `DATABASE_URL` is missing or is not a PostgreSQL URL. It will not create or fall back to `cbt.db` on Render.

In the Render dashboard, set `DATABASE_URL` to the PostgreSQL connection string from your Supabase project's **Connect** panel. Use the Supabase Session Pooler connection string if your network or IPv4 plan requires it, and keep SSL enabled. Do not use the Supabase project API URL or anon/service-role API key as `DATABASE_URL`.

The Windows desktop build continues to use its local SQLite database. This is separate from the hosted Render deployment.
