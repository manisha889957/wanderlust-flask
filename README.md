# Wanderlust (Flask + MongoDB + Socket.IO)

Listings, signup/login, bookings, a JSON API and real-time updates.

## Run

```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
python seed.py      # optional: loads sample listings (deletes existing ones)
python app.py
```

Open http://localhost:9995. MongoDB must be running on `mongodb://127.0.0.1:27017`.

## Environment variables (optional)

- `SECRET_KEY` – session secret (set a long random value outside development)
- `MONGO_URL`  – default `mongodb://127.0.0.1:27017`
- `DB_NAME`    – default `wanderlust_flask`

## JSON API

- `GET    /api/listings?q=beach`
- `GET    /api/listings/<id>`
- `POST   /api/listings`   (login required, JSON body: title, description, image, price, location, country)
- `DELETE /api/listings/<id>` (login required, owner only)

## Real time (Socket.IO events)

`listing_created`, `listing_updated`, `listing_deleted`, `booking_made`
