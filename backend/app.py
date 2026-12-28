import os

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from supabase import Client, create_client

load_dotenv()

app = Flask(__name__)

supabase_url = os.environ.get("SUPABASE_URL") or os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
supabase_key = os.environ.get("SUPABASE_PUBLISHABLE_KEY") or os.environ.get(
    "NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY"
)
if not supabase_url or not supabase_key:
    raise RuntimeError("Supabase URL and publishable key must be configured in the environment")

supabase: Client = create_client(supabase_url, supabase_key)


@app.after_request
def add_cors_headers(response):
    # This API is intentionally open to browser requests from any origin.
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-User-Id, X-Organizer-Id"
    response.headers["Access-Control-Max-Age"] = "86400"
    return response


def error(message, status):
    return jsonify({"error": message}), status


@app.get("/")
def index():
    return jsonify({"service": "campusconnect-api", "status": "ok"})


@app.get("/api/events")
def list_events():
    result = supabase.table("events").select("*").execute()
    return jsonify(result.data)


@app.get("/api/events/<event_id>")
def get_event(event_id):
    result = (
        supabase.table("events")
        .select("*")
        .eq("id", event_id)
        .limit(1)
        .execute()
    )
    if not result.data:
        return error("Event not found", 404)
    return jsonify(result.data[0])


@app.post("/api/registrations")
def create_registration():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return error("Request body must be a JSON object", 400)

    user_id = payload.get("user_id")
    event_id = payload.get("event_id")
    if not user_id or not event_id:
        return error("user_id and event_id are required", 400)

    event_result = (
        supabase.table("events")
        .select("id, capacity")
        .eq("id", event_id)
        .limit(1)
        .execute()
    )
    if not event_result.data:
        return error("Event not found", 404)

    existing = (
        supabase.table("registrations")
        .select("id")
        .eq("user_id", user_id)
        .eq("event_id", event_id)
        .limit(1)
        .execute()
    )
    if existing.data:
        return error("User is already registered for this event", 409)

    capacity = event_result.data[0].get("capacity")
    if capacity is not None:
        count_result = (
            supabase.table("registrations")
            .select("id", count="exact")
            .eq("event_id", event_id)
            .execute()
        )
        if count_result.count is not None and count_result.count >= capacity:
            return error("Event is full", 409)

    inserted = (
        supabase.table("registrations")
        .insert({"user_id": user_id, "event_id": event_id})
        .execute()
    )
    if not inserted.data:
        return error("Registration could not be created", 500)
    return jsonify(inserted.data[0]), 201


@app.get("/api/me/registrations")
def my_registrations():
    # Without authentication there is no trustworthy server-side current user.
    user_id = request.args.get("user_id") or request.headers.get("X-User-Id")
    if not user_id:
        return error("Supply user_id as a query parameter or X-User-Id header", 400)

    result = (
        supabase.table("registrations")
        .select("*")
        .eq("user_id", user_id)
        .execute()
    )
    return jsonify(result.data)


@app.get("/api/events/<event_id>/registrations")
def event_registrations(event_id):
    # This is only an ownership consistency check; an unauthenticated caller can
    # claim any organizer_id, so it does not provide access control.
    organizer_id = request.args.get("organizer_id") or request.headers.get("X-Organizer-Id")
    if not organizer_id:
        return error("Supply organizer_id as a query parameter or X-Organizer-Id header", 400)

    event_result = (
        supabase.table("events")
        .select("id, organizer_id")
        .eq("id", event_id)
        .limit(1)
        .execute()
    )
    if not event_result.data:
        return error("Event not found", 404)
    if event_result.data[0].get("organizer_id") != organizer_id:
        return error("The supplied organizer_id does not own this event", 403)

    result = (
        supabase.table("registrations")
        .select("*")
        .eq("event_id", event_id)
        .execute()
    )
    return jsonify(result.data)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
