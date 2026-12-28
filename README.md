# CampusConnect API

Flask API backed by Supabase. The service reads its Supabase connection settings from environment variables.

## Run locally

1. Create a virtual environment and install `backend/requirements.txt`.
2. Copy `backend/.env.example` to `backend/.env` and fill in the Supabase URL and publishable key.
3. Start the API from the `backend` directory with `python app.py`.

The local server listens on `http://localhost:5000` by default. `PORT` can override the port.

## API

| Method | Endpoint | Notes |
| --- | --- | --- |
| GET | `/api/events` | List events |
| GET | `/api/events/<id>` | Get one event |
| POST | `/api/registrations` | JSON body: `{"user_id":"...", "event_id":"..."}`; returns 201 or 409 |
| GET | `/api/me/registrations?user_id=<id>` | List registrations for the supplied user ID; `X-User-Id` is also accepted |
| GET | `/api/events/<id>/registrations?organizer_id=<id>` | List registrations after checking supplied organizer ID against the event; `X-Organizer-Id` is also accepted |

All routes are unauthenticated and CORS allows every origin. User and organizer IDs are caller supplied; the organizer comparison does not establish identity or secure private data. Do not use this setup for sensitive or production data without adding server-enforced access control and suitable Supabase policies.

## Deploy on Render

The root `render.yaml` defines a Python web service using `backend` as its source directory. Push the repository to GitHub, create a Render Blueprint from that repository, and set `SUPABASE_URL` and `SUPABASE_PUBLISHABLE_KEY` when prompted. The `/` route is the health check.

The Supabase project must permit the requested table operations under its database grants and Row Level Security policies. Render deployment itself does not change those policies.
