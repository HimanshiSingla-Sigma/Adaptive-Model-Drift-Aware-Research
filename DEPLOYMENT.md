# Deploying AMDA (Vercel + Render + Supabase)

```
Browser ──► Vercel   frontend (React/Vite, global CDN)        https://<project>.vercel.app
   └──────► Render   backend (FastAPI in Docker, 1 instance)   https://<service>.onrender.com/api/v1
                └──► Supabase  Postgres (AMDA tables + private mlflow schema) and Storage (amda-files, amda-mlflow)
```

## 0. Before you start

- Supabase is already set up: AMDA tables, `20261029_*` migrations, `mlflow_user`, buckets. Nothing to redo.
- **Rotate the secrets that were pasted in chat** (they must be treated as exposed):
  1. Supabase → Project Settings → Database → **Reset database password** (the `postgres` user; AMDA no longer uses it).
  2. Supabase → Storage → S3 Connection → **new access key**; update `AWS_ACCESS_KEY_ID` / `AWS_SECRET_ACCESS_KEY`; delete the old key.
  3. New **`AMDA_JWT_SECRET`** (at least 32 characters): `python3 -c "import secrets; print(secrets.token_urlsafe(48))"`.
     Changing it signs everyone out once.
- Upload the models and datasets created on this machine to Supabase Storage (reads local files only):
  ```bash
  .venv/bin/python scripts/migrate_files_to_storage.py --apply --include-mlflow-archive
  ```

## 1. Commit and push to GitHub

Render and Vercel build from the repository, so everything they need must be committed.
`.gitignore` already keeps out `.env`, local models, uploads and MLflow databases, and keeps in what the server needs
(`data/samples`, the ELEC2 benchmark model and CSV).

Review personal folders before adding everything; these are **not needed** for deployment and should usually stay out
of a public repository: `research_papers_google_scholar/` (third-party PDFs), `faltu/`, `.claude/`.

```bash
git checkout -b deploy
git add -A -- . ':!research_papers_google_scholar' ':!faltu' ':!.claude'
git status            # check nothing secret is staged (.env must not appear)
git commit -m "Deployment: Dockerfile, Render blueprint, Vercel config, Supabase storage and MLflow"
git push -u origin deploy
```

## 2. Backend on Render

1. Render → **New → Blueprint** → select the repository and branch. Render reads `render.yaml`:
   Docker, **Standard plan (2 GB RAM)**, region Singapore (closest to the Supabase project in Tokyo), **1 instance**,
   health check `/api/v1/health`.
2. Render asks for every value marked `sync: false`. Copy them from your local `.env` (rotated values):

   | Variable | Value |
   |---|---|
   | `AMDA_ALLOWED_ORIGINS` | your Vercel address, e.g. `https://amda.vercel.app` (set a placeholder first, fix in step 4) |
   | `AMDA_JWT_SECRET` | the new secret |
   | `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` | from `.env` |
   | `MLFLOW_TRACKING_URI` | from `.env` (`postgresql+psycopg2://mlflow_user.<ref>:...@...pooler.supabase.com:5432/postgres`) |
   | `MLFLOW_S3_ENDPOINT_URL`, `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_DEFAULT_REGION` | from `.env` |
   | `GROQ_API_KEY`, `GROQ_MODEL` | from `.env` (optional) |
   | `GOOGLE_CLIENT_ID` | optional; enables "Continue with Google" (see below) |

   `AMDA_ENV=production`, `AMDA_STORAGE_BACKEND=supabase`, the bucket names and MLflow settings are preset.
3. Deploy. The first build installs ~135 prebuilt packages (several minutes). Then open
   `https://<service>.onrender.com/api/v1/health` → `"mode": "supabase_cloud"`, `"supabase_connected": true`.

Production refuses to start (see the deploy log) if `AMDA_ALLOWED_ORIGINS` is missing, contains `*` or lacks
`https://`, or if `AMDA_JWT_SECRET` is missing or shorter than 32 characters. That is intentional.

## 3. Frontend on Vercel

1. Vercel → **Add New → Project** → import the repository.
2. **Root Directory: `frontend`**. Framework, install, build and output come from `frontend/vercel.json`
   (`npm ci`, `npm run build`, `dist`, page-reload rewrites).
3. Environment variable (Production): `VITE_API_BASE_URL = https://<service>.onrender.com/api/v1`
   It is read at build time, so redeploy after changing it.
4. Deploy and note the address, e.g. `https://amda.vercel.app`.

## 4. Connect them

Render → service → Environment → set `AMDA_ALLOWED_ORIGINS` to the exact Vercel address (comma-separate several,
e.g. a custom domain too; no trailing slash). Save; Render redeploys. Vercel preview addresses are not allowed
unless you add them.

## 5. Check the live site

On the live address: create an account, train on Telecom Churn, evaluate the drifted batch,
open the Decision Center, approve → run → promote, and check Supabase (Table Editor: `projects`, `model_versions`;
schema `mlflow`: `runs`; Storage: `amda-files`, `amda-mlflow`).

## Google sign-in (optional)

1. Google Cloud Console → APIs & Services → **OAuth consent screen**: app name, support email, scopes `openid`,
   `email`, `profile` (publish it so any Google account can sign in).
2. **Credentials → Create credentials → OAuth client ID → Web application.** Under *Authorized JavaScript origins* add
   every address the frontend runs on: `http://localhost:5173`, `https://<project>.vercel.app`, any custom domain.
   No redirect URI is needed (popup sign-in).
3. Put the client ID in `GOOGLE_CLIENT_ID` (local `.env` and Render). It is public; there is no client secret to store.
   The backend publishes it at `/api/v1/auth/providers`, so Vercel needs no extra variable.

A Google account whose verified email matches an existing AMDA account signs in to that account; otherwise a new
account with its own workspace is created. Google-only accounts cannot sign in with a password.

## Operating notes

- **One instance only.** The model-registry lock and background adaptation runs are in-process; do not scale Render
  horizontally. Scale up (more RAM/CPU) instead.
- **Local disk is a cache.** Render's disk is wiped on every deploy; models, preprocessors, the registry index and
  uploads are restored from Supabase Storage on demand and verified against their SHA-256.
- **Secrets live only in the Render / Vercel dashboards and your local `.env`**, never in git or the Docker image
  (`.dockerignore` excludes `.env`).
- Not verified before first deploy: the Docker build itself (Docker is not installed on the development Mac). The
  same files and pinned packages were run in production mode locally, and every pinned package has a prebuilt Linux
  wheel for Python 3.14.
