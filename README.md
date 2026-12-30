# CampusConnect API

Flask API backed by Supabase. The service reads its Supabase connection settings from environment variables.

## Run locally

1. Create a virtual environment and install `backend/requirements.txt`.
2. Copy `backend/.env.example` to `backend/.env` and fill in the Supabase URL and publishable key.
3. Start the API from the `backend` directory with `python app.py`.

The local server listens on `http://localhost:5000` by default. `PORT` can override the port.

## API and database setup

| Method | Endpoint | Notes |
| --- | --- | --- |
| GET | `/api/users` | List database users for the profile switcher |
| GET | `/api/events` | List events with organizer and live applicant counts |
| GET | `/api/events/<id>` | Get one event |
| POST | `/api/events` | Create an event |
| PATCH | `/api/events/<id>` | Edit title, capacity, or status |
| DELETE | `/api/events/<id>?organizer_id=<id>` | Delete an event and its registrations |
| POST | `/api/registrations` | JSON body: `{"user_id":"...", "event_id":"..."}`; returns 201 or 409 |
| DELETE | `/api/registrations/<event_id>/<user_id>` | Cancel a registration and restore one seat |
| GET | `/api/me/registrations?user_id=<id>` | List registrations for the supplied user ID; `X-User-Id` is also accepted |
| GET | `/api/events/<id>/registrations?organizer_id=<id>` | List registrations after checking supplied organizer ID against the event; `X-Organizer-Id` is also accepted |

All routes are unauthenticated and CORS allows every origin. User and organizer IDs are caller supplied; the organizer comparison does not establish identity or secure private data. Do not use this setup for sensitive or production data without adding server-enforced access control and suitable Supabase policies.

The React UI needs real rows in the existing `users` table. It treats role `student` or `attendee` as the Student view and `organizer` as the Organizer view; the profile switcher reads those rows directly through the Flask API. No sample users or events are created. Event cards use only the fields present in the supplied schema (`title`, `capacity`, `status`, and `organizer_id`).

Apply `backend/migrations/001_atomic_registration.sql` in the Supabase SQL Editor. It creates a unique `(user_id, event_id)` index and database functions that serialize register/cancel operations with an event-keyed transaction lock, preventing duplicate seats and overbooking under simultaneous requests. It also prevents lowering event capacity below existing registrations. The cancellation function runs with a fixed search path and only removes the specified user/event pair so the unauthenticated API can cancel despite a missing anon DELETE policy. The other API table reads and writes still need suitable grants and RLS policies.

## Frontend

The responsive React/Vite app is in `frontend/`. For local development, copy `frontend/.env.example` to `frontend/.env`, set `VITE_API_BASE_URL` to the Flask API (default `http://localhost:5000`), then run `npm install` and `npm run dev` inside `frontend/`. It polls the API every 12 seconds for cross-user updates.

## Deploy on Render

The root `render.yaml` defines the Flask API. Create a Render Blueprint from the GitHub repository and set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY`; the API `/` route is the health check.

## Deploy the frontend on Vercel

Import the GitHub repository in Vercel and set the project Root Directory to `frontend`. Use the Vite framework preset, install command `npm ci`, build command `npm run build`, and output directory `dist`. `frontend/vercel.json` rewrites SPA paths to `index.html`. Set `VITE_API_BASE_URL` in Vercel Project Settings → Environment Variables for Production (and Preview if needed) to `https://campusconnect-fw6l.onrender.com`; do not append `/api`. The same value is in `frontend/.env.production.example`. Redeploy after changing the variable because Vite embeds it during the build. Production requests reject missing or non-HTTPS API URLs.

The Supabase project must permit the requested table operations under its database grants and Row Level Security policies. Render deployment itself does not change those policies.

## Tests

Run API workflow tests from the repository root with `backend/venv` active, or use your Python executable: `python -m unittest discover -s backend/tests -v`. Build the frontend from `frontend/` with `npm ci && npm run build`.
