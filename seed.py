"""Load sample listings into MongoDB.  Run:  python seed.py
WARNING: this deletes all existing listings first."""
import os
from pymongo import MongoClient

db = MongoClient(os.environ.get("MONGO_URL", "mongodb://127.0.0.1:27017"))[
    os.environ.get("DB_NAME", "wanderlust_flask")]

IMG = {
    "beach": "https://images.unsplash.com/photo-1552733407-5d5c46c3bb3b?auto=format&fit=crop&w=800&q=60",
    "default": "https://images.unsplash.com/photo-1625505826533-5c80aca7d157?auto=format&fit=crop&w=800&q=60",
}

SAMPLE = [
    ("Cozy Beachfront Cottage", "Wake up to waves outside your door.", 1500, "Malibu", "United States"),
    ("Modern Loft in Downtown", "Stylish loft close to cafes and nightlife.", 1200, "New York City", "United States"),
    ("Mountain Retreat", "Quiet cabin with mountain views.", 1000, "Aspen", "United States"),
    ("Historic Villa in Tuscany", "Stone villa surrounded by vineyards.", 2500, "Florence", "Italy"),
    ("Secluded Treehouse Getaway", "Sleep among the treetops.", 800, "Portland", "United States"),
    ("Beachfront Paradise", "Private beach access and sunset deck.", 2000, "Cancun", "Mexico"),
    ("Rustic Cabin by the Lake", "Fireplace, kayaks and a lake view.", 900, "Lake Tahoe", "United States"),
    ("Luxury Penthouse with City Views", "Top-floor penthouse with a terrace.", 3500, "Los Angeles", "United States"),
    ("Safari Lodge in the Serengeti", "Wildlife at your doorstep.", 4000, "Serengeti", "Tanzania"),
    ("Tropical Villa in Phuket", "Pool villa minutes from the beach.", 1500, "Phuket", "Thailand"),
    ("Desert Oasis in Dubai", "Luxury stay with desert views.", 5000, "Dubai", "United Arab Emirates"),
    ("Beachfront Bungalow in Bali", "Thatched bungalow by the ocean.", 1800, "Bali", "Indonesia"),
]

docs = []
for i, (title, desc, price, loc, country) in enumerate(SAMPLE):
    docs.append({
        "title": title, "description": desc, "price": price,
        "location": loc, "country": country,
        "image": {"filename": "listingimage",
                  "url": IMG["beach"] if i % 2 == 0 else IMG["default"]},
    })

db.listings.delete_many({})
db.listings.insert_many(docs)
print(f"Inserted {len(docs)} listings.")
