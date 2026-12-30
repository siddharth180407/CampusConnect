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
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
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
    query = supabase.table("events").select("*")
    organizer_id = request.args.get("organizer_id")
    if organizer_id:
        query = query.eq("organizer_id", organizer_id)
    result = query.execute()
    users = supabase.table("users").select("id, email, role").execute().data
    users_by_id = {user["id"]: user for user in users}
    registrations = supabase.table("registrations").select("event_id").execute().data
    counts = {}
    for registration in registrations:
        counts[registration["event_id"]] = counts.get(registration["event_id"], 0) + 1
    return jsonify([
        {
            **event,
            "organizer": users_by_id.get(event.get("organizer_id")),
            "registration_count": counts.get(event["id"], 0),
        }
        for event in result.data
    ])


@app.get("/api/users")
def list_users():
    query = supabase.table("users").select("id, email, role").order("email")
    role = request.args.get("role")
    if role:
        query = query.ilike("role", role)
    return jsonify(query.execute().data)


def valid_organizer(event_or_payload, organizer_id):
    return bool(organizer_id and event_or_payload.get("organizer_id") == organizer_id)


@app.post("/api/events")
def create_event():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return error("Request body must be a JSON object", 400)
    title = (payload.get("title") or "").strip()
    organizer_id = payload.get("organizer_id")
    try:
        capacity = int(payload.get("capacity"))
    except (TypeError, ValueError):
        return error("capacity must be a positive integer", 400)
    if not title or not organizer_id or capacity < 1:
        return error("title, organizer_id, and a positive capacity are required", 400)
    organizer = (
        supabase.table("users").select("id, role").eq("id", organizer_id).limit(1).execute()
    )
    if not organizer.data or (organizer.data[0].get("role") or "").lower() != "organizer":
        return error("A valid organizer user is required", 400)
    inserted = supabase.table("events").insert(
        {"title": title, "capacity": capacity, "status": "open", "organizer_id": organizer_id}
    ).execute()
    return (jsonify(inserted.data[0]), 201) if inserted.data else error("Event could not be created", 500)


@app.patch("/api/events/<event_id>")
def update_event(event_id):
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return error("Request body must be a JSON object", 400)
    organizer_id = payload.get("organizer_id")
    event_result = supabase.table("events").select("*").eq("id", event_id).limit(1).execute()
    if not event_result.data:
        return error("Event not found", 404)
    event = event_result.data[0]
    if not valid_organizer(event, organizer_id):
        return error("The supplied organizer_id does not own this event", 403)

    changes = {}
    if "title" in payload:
        title = (payload.get("title") or "").strip()
        if not title:
            return error("title cannot be empty", 400)
        changes["title"] = title
    if "status" in payload:
        status = (payload.get("status") or "").strip().lower()
        if status not in {"open", "upcoming", "closed", "completed"}:
            return error("status must be open, upcoming, closed, or completed", 400)
        changes["status"] = status
    if "capacity" in payload:
        try:
            capacity = int(payload["capacity"])
        except (TypeError, ValueError):
            return error("capacity must be a positive integer", 400)
        count = supabase.table("registrations").select("id", count="exact").eq("event_id", event_id).execute()
        if capacity < 1 or (count.count is not None and capacity < count.count):
            return error("capacity cannot be lower than the current registration count", 409)
        changes["capacity"] = capacity
    if not changes:
        return error("Provide title, capacity, or status to update", 400)
    updated = supabase.table("events").update(changes).eq("id", event_id).execute()
    return jsonify(updated.data[0]) if updated.data else error("Event could not be updated", 500)


@app.delete("/api/events/<event_id>")
def delete_event(event_id):
    organizer_id = request.args.get("organizer_id")
    event_result = supabase.table("events").select("id, organizer_id").eq("id", event_id).limit(1).execute()
    if not event_result.data:
        return error("Event not found", 404)
    if not valid_organizer(event_result.data[0], organizer_id):
        return error("The supplied organizer_id does not own this event", 403)
    try:
        supabase.rpc(
            "delete_event_and_registrations",
            {"p_event_id": event_id, "p_organizer_id": organizer_id},
        ).execute()
    except Exception as exc:
        message = str(exc).lower()
        if "delete_event_and_registrations" in message and ("function" in message or "schema cache" in message):
            return error("Event deletion database function is not installed; apply backend/migrations/001_atomic_registration.sql", 503)
        raise
    return jsonify({"deleted": True})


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

    try:
        result = supabase.rpc(
            "register_for_event", {"p_user_id": user_id, "p_event_id": event_id}
        ).execute()
    except Exception as exc:
        message = str(exc).lower()
        if "already registered" in message or "duplicate" in message or "full" in message or "closed" in message:
            return error(str(exc), 409)
        if "event not found" in message:
            return error("Event not found", 404)
        if "valid student" in message:
            return error(str(exc), 400)
        if "register_for_event" in message and ("function" in message or "schema cache" in message):
            return error("Atomic registration database function is not installed; apply backend/migrations/001_atomic_registration.sql", 503)
        raise
    result_data = result.data
    if isinstance(result_data, list):
        result_data = result_data[0] if result_data else None
    if not result_data:
        return error("Registration could not be created", 500)
    return jsonify(result_data), 201


@app.delete("/api/registrations/<event_id>/<user_id>")
def delete_registration(event_id, user_id):
    try:
        result = supabase.rpc(
            "cancel_event_registration", {"p_user_id": user_id, "p_event_id": event_id}
        ).execute()
    except Exception as exc:
        message = str(exc).lower()
        if "cancel_event_registration" in message and ("function" in message or "schema cache" in message):
            return error("Atomic cancellation database function is not installed; apply backend/migrations/001_atomic_registration.sql", 503)
        if "not registered" in message or "registration not found" in message:
            return error("Registration not found", 404)
        if "event not found" in message:
            return error("Event not found", 404)
        raise
    data = result.data
    if isinstance(data, list):
        data = data[0] if data else None
    if not data or (isinstance(data, dict) and not data.get("deleted")):
        return error("Registration not found", 404)
    return jsonify({"deleted": True})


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
    events = supabase.table("events").select("id, title, capacity, status").execute().data
    events_by_id = {event["id"]: event for event in events}
    return jsonify([
        {**registration, "event": events_by_id.get(registration.get("event_id"))}
        for registration in result.data
    ])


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
    users = supabase.table("users").select("id, email, role").execute().data
    users_by_id = {user["id"]: user for user in users}
    return jsonify([
        {**registration, "user": users_by_id.get(registration.get("user_id"))}
        for registration in result.data
    ])


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", "5000")), debug=False)
