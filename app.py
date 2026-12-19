import os
import time
from datetime import datetime
from functools import wraps

import requests
from bson import ObjectId
from bson.errors import InvalidId
from flask import (Flask, render_template, request, redirect, session,
                   jsonify, abort, flash)
from flask_socketio import SocketIO
from pymongo import MongoClient
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

MONGO_URL = os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017")
# db = MongoClient(MONGO_URL)[os.environ.get("DB_NAME", "wanderlust")]
db = MongoClient(MONGO_URL)[os.environ.get("DB_NAME", "wanderlust_flask")]
listings, users, bookings = db.listings, db.users, db.bookings

DEFAULT_IMAGE = ("https://images.unsplash.com/photo-1625505826533-5c80aca7d157"
                 "?auto=format&fit=crop&w=800&q=60")


#  helpers
def to_oid(value):
    try:
        return ObjectId(value)
    except (InvalidId, TypeError):
        abort(404)


def listing_dict(l):
    img = l.get("image")
    url = img.get("url") if isinstance(img, dict) else img
    return {
        "id": str(l["_id"]),
        "title": l.get("title", ""),
        "description": l.get("description", ""),
        "price": l.get("price") or 0,
        "location": l.get("location", ""),
        "country": l.get("country", ""),
        "image": url or DEFAULT_IMAGE,
        "owner": str(l["owner"]) if l.get("owner") else None,
    }


def listing_from_form(form):
    title = (form.get("title") or "").strip()
    if not title:
        return None
    try:
        price = float(form.get("price") or 0)
    except ValueError:
        price = 0
    return {
        "title": title,
        "description": form.get("description", "").strip(),
        "image": {"filename": "listingimage",
                  "url": (form.get("image_url") or form.get("image") or "").strip() or DEFAULT_IMAGE},
        "price": price,
        "location": form.get("location", "").strip(),
        "country": form.get("country", "").strip(),
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if "user" not in session:
            session["return_to"] = request.path
            return redirect("/login")
        return view(*args, **kwargs)
    return wrapped


def can_modify(listing_doc):
    """Owner can edit/delete. Old listings with no owner can be changed by any logged-in user."""
    owner = listing_doc.get("owner")
    return owner is None or str(owner) == session["user"]["id"]


@app.context_processor
def inject_user():
    return {"current_user": session.get("user")}


# ---------------------------------------------------------------- pages
@app.route("/")
def home():
    featured = [listing_dict(l) for l in listings.find().limit(4)]
    return render_template("home.html", featured=featured)


@app.route("/listings")
def listings_index():
    items = [listing_dict(l) for l in listings.find()]
    return render_template("listings/index.html", listings=items)


@app.route("/listings/new")
@login_required
def listings_new():
    return render_template("listings/new.html")


@app.route("/listings", methods=["POST"])
@login_required
def listings_create():
    doc = listing_from_form(request.form)
    if not doc:
        flash("Title is required.")
        return redirect("/listings/new")
    doc["owner"] = ObjectId(session["user"]["id"])
    doc["_id"] = listings.insert_one(doc).inserted_id
    socketio.emit("listing_created", listing_dict(doc))
    return redirect("/listings")


@app.route("/listings/<id>")
def listings_show(id):
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    owns = "user" in session and can_modify(l)
    return render_template("listings/show.html", listing=listing_dict(l), owns=owns)


@app.route("/listings/<id>/edit")
@login_required
def listings_edit(id):
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    if not can_modify(l):
        abort(403)
    return render_template("listings/edit.html", listing=listing_dict(l))


@app.route("/listings/<id>/update", methods=["POST"])
@login_required
def listings_update(id):
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    if not can_modify(l):
        abort(403)
    doc = listing_from_form(request.form)
    if not doc:
        flash("Title is required.")
        return redirect(f"/listings/{id}/edit")
    listings.update_one({"_id": l["_id"]}, {"$set": doc})
    socketio.emit("listing_updated", listing_dict({**l, **doc}))
    return redirect(f"/listings/{id}")


@app.route("/listings/<id>/delete", methods=["POST"])
@login_required
def listings_delete(id):
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    if not can_modify(l):
        abort(403)
    listings.delete_one({"_id": l["_id"]})
    bookings.delete_many({"listing": l["_id"]})
    socketio.emit("listing_deleted", {"id": id})
    return redirect("/listings")


# ---------------------------------------------------------------- auth
@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or len(password) < 6:
            flash("Fill all fields. Password must be at least 6 characters.")
        elif users.find_one({"email": email}):
            flash("That email is already registered.")
        else:
            uid = users.insert_one({
                "name": name, "email": email,
                "password": generate_password_hash(password),
                "createdAt": datetime.utcnow(),
            }).inserted_id
            session["user"] = {"id": str(uid), "name": name}
            return redirect("/listings")
    return render_template("users/signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        u = users.find_one({"email": email})
        if u and check_password_hash(u["password"], request.form.get("password", "")):
            session["user"] = {"id": str(u["_id"]), "name": u["name"]}
            return redirect(session.pop("return_to", "/listings"))
        flash("Wrong email or password.")
    return render_template("users/login.html")


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


# ---------------------------------------------------------------- bookings
@app.route("/listings/<id>/book", methods=["POST"])
@login_required
def book(id):
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    try:
        check_in = datetime.strptime(request.form["check_in"], "%Y-%m-%d")
        check_out = datetime.strptime(request.form["check_out"], "%Y-%m-%d")
        guests = max(1, int(request.form.get("guests", 1)))
    except (KeyError, ValueError):
        abort(400)

    today = datetime.combine(datetime.today(), datetime.min.time())
    if check_in < today or check_out <= check_in:
        flash("Check-out must be after check-in, and dates can't be in the past.")
        return redirect(f"/listings/{id}")

    clash = bookings.find_one({"listing": l["_id"],
                               "checkIn": {"$lt": check_out},
                               "checkOut": {"$gt": check_in}})
    if clash:
        flash("Sorry, those dates are already booked.")
        return redirect(f"/listings/{id}")

    nights = (check_out - check_in).days
    bookings.insert_one({
        "user": ObjectId(session["user"]["id"]), "listing": l["_id"],
        "checkIn": check_in, "checkOut": check_out, "guests": guests,
        "nights": nights, "totalPrice": nights * (l.get("price") or 0),
        "createdAt": datetime.utcnow(),
    })
    socketio.emit("booking_made", {"title": l.get("title"),
                                   "who": session["user"]["name"],
                                   "listing_id": id})
    return redirect("/bookings")


@app.route("/bookings")
@login_required
def my_bookings():
    rows = []
    for b in bookings.find({"user": ObjectId(session["user"]["id"])}).sort("createdAt", -1):
        l = listings.find_one({"_id": b["listing"]})
        if l:
            rows.append({**b, "id": str(b["_id"]), "listing": listing_dict(l)})
    return render_template("bookings/index.html", bookings=rows)


@app.route("/bookings/<id>/cancel", methods=["POST"])
@login_required
def cancel_booking(id):
    bookings.delete_one({"_id": to_oid(id), "user": ObjectId(session["user"]["id"])})
    return redirect("/bookings")


# ---------------------------------------------------------------- real-world APIs
# All three are free and need no API key:
#   Open-Meteo geocoding + forecast  -> https://open-meteo.com
#   Frankfurter currency rates       -> https://frankfurter.dev
_cache = {}


def cached(key, ttl, fetch):
    """Tiny in-memory cache so we don't hit the public APIs on every page view."""
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    value = fetch()
    _cache[key] = (time.time(), value)
    return value


def http_json(url, params):
    r = requests.get(url, params=params, timeout=6)
    r.raise_for_status()
    return r.json()


def geocode(place):
    def fetch():
        data = http_json("https://geocoding-api.open-meteo.com/v1/search",
                         {"name": place, "count": 1, "language": "en"})
        res = (data.get("results") or [None])[0]
        return {"lat": res["latitude"], "lon": res["longitude"],
                "name": res.get("name"), "country": res.get("country")} if res else None
    return cached(("geo", place.lower()), 24 * 3600, fetch)


WEATHER_CODES = {
    0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
    45: "Fog", 48: "Fog", 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain", 71: "Light snow", 73: "Snow",
    75: "Heavy snow", 80: "Rain showers", 81: "Rain showers", 82: "Violent showers",
    95: "Thunderstorm", 96: "Thunderstorm with hail", 99: "Thunderstorm with hail",
}


def get_weather(lat, lon):
    def fetch():
        d = http_json("https://api.open-meteo.com/v1/forecast", {
            "latitude": lat, "longitude": lon, "timezone": "auto", "forecast_days": 4,
            "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m,relative_humidity_2m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
        })
        cur, daily = d["current"], d["daily"]
        return {
            "temp": cur["temperature_2m"], "feels": cur["apparent_temperature"],
            "wind": cur["wind_speed_10m"], "humidity": cur["relative_humidity_2m"],
            "summary": WEATHER_CODES.get(cur["weather_code"], "Unknown"),
            "forecast": [{"date": daily["time"][i],
                          "max": daily["temperature_2m_max"][i],
                          "min": daily["temperature_2m_min"][i],
                          "summary": WEATHER_CODES.get(daily["weather_code"][i], "")}
                         for i in range(len(daily["time"]))],
        }
    return cached(("wx", round(lat, 2), round(lon, 2)), 600, fetch)


def get_rates():
    def fetch():
        d = http_json("https://api.frankfurter.dev/v1/latest",
                      {"base": "INR", "symbols": "USD,EUR,GBP,AED"})
        return {"date": d["date"], "rates": d["rates"]}
    return cached(("fx",), 3600, fetch)


# ---------------------------------------------------------------- REST API
@app.get("/api/listings")
def api_listings():
    q = request.args.get("q", "").strip()
    filt = {}
    if q:
        rx = {"$regex": q, "$options": "i"}
        filt = {"$or": [{"title": rx}, {"location": rx}, {"country": rx}]}
    return jsonify([listing_dict(l) for l in listings.find(filt)])


@app.get("/api/listings/<id>")
def api_listing(id):
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    return jsonify(listing_dict(l))


@app.post("/api/listings")
def api_create():
    if "user" not in session:
        return jsonify(error="login required"), 401
    data = request.get_json(silent=True) or {}
    doc = listing_from_form(data)
    if not doc:
        return jsonify(error="title is required"), 400
    doc["owner"] = ObjectId(session["user"]["id"])
    doc["_id"] = listings.insert_one(doc).inserted_id
    socketio.emit("listing_created", listing_dict(doc))
    return jsonify(listing_dict(doc)), 201


@app.delete("/api/listings/<id>")
def api_delete(id):
    if "user" not in session:
        return jsonify(error="login required"), 401
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    if not can_modify(l):
        return jsonify(error="not allowed"), 403
    listings.delete_one({"_id": l["_id"]})
    socketio.emit("listing_deleted", {"id": id})
    return "", 204


@app.get("/api/listings/<id>/info")
def api_listing_info(id):
    """Live location, weather and currency data for one listing (real-world APIs)."""
    l = listings.find_one({"_id": to_oid(id)}) or abort(404)
    d = listing_dict(l)
    place = ", ".join(x for x in (d["location"], d["country"]) if x)
    out = {"place": place, "geo": None, "weather": None, "currency": None, "errors": []}
    try:
        out["geo"] = geocode(place) if place else None
        if out["geo"]:
            out["weather"] = get_weather(out["geo"]["lat"], out["geo"]["lon"])
        elif place:
            out["errors"].append("location not found")
    except (requests.RequestException, KeyError, ValueError):
        out["errors"].append("weather unavailable")
    try:
        fx = get_rates()
        out["currency"] = {"date": fx["date"],
                           "prices": {c: round(d["price"] * r, 2) for c, r in fx["rates"].items()}}
    except (requests.RequestException, KeyError, ValueError):
        out["errors"].append("currency rates unavailable")
    return jsonify(out)


if __name__ == "__main__":
    socketio.run(app, host="127.0.0.1", port=9995, debug=True,
                 allow_unsafe_werkzeug=True)
