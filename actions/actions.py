from typing import Any, Dict, List, Text, Optional
import requests

from rasa_sdk import Action, Tracker
from rasa_sdk.events import SlotSet
from rasa_sdk.executor import CollectingDispatcher


# API endpoint configuration
API_BASE_URL = "http://localhost:5001"
API_TIMEOUT = 10  # seconds


def fetch_restaurants(query: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
    """Fetch restaurants from API endpoint."""
    try:
        params = {"limit": limit, "offset": 0}
        if query:
            params["q"] = query
        
        response = requests.get(
            f"{API_BASE_URL}/restaurants",
            params=params,
            timeout=API_TIMEOUT
        )
        response.raise_for_status()
        
        data = response.json()
        restaurants = data.get("data", [])
        
        # Normalize data format
        for r in restaurants:
            # Convert menu string to list if needed
            if isinstance(r.get("menu"), str):
                r["menu"] = [item.strip() for item in r["menu"].split(",")]
            # Convert tags string to list if needed
            if isinstance(r.get("tags"), str):
                r["tags"] = [tag.strip() for tag in r["tags"].split(",")]
            # Convert halal_certified to boolean if needed
            if isinstance(r.get("halal_certified"), int):
                r["halal_certified"] = bool(r["halal_certified"])
        
        return restaurants
    except requests.exceptions.RequestException as e:
        print(f"Error fetching restaurants from API: {e}")
        return []


def find_restaurant_by_name(name: Text) -> Optional[Dict[str, Any]]:
    """Find a specific restaurant by name from API."""
    if not name:
        return None
    
    restaurants = fetch_restaurants()
    lower = name.strip().lower()
    
    for r in restaurants:
        if r.get("name", "").lower() == lower:
            return r
    return None


def resolve_restaurant(tracker: Tracker) -> Optional[Dict[str, Any]]:
    """Resolve restaurant from tracker slots."""
    name = tracker.get_slot("restaurant") or tracker.get_slot("selected_restaurant")
    return find_restaurant_by_name(name) if name else None


class ActionRecommendHalal(Action):
    def name(self) -> Text:
        return "action_recommend_halal"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        cuisine = tracker.get_slot("cuisine")
        dietary = (tracker.get_slot("dietary_preference") or "").lower()

        # Fetch restaurants from API
        restaurants = fetch_restaurants()
        
        if not restaurants:
            dispatcher.utter_message(
                text="Maaf, tidak bisa mengambil data restoran saat ini. Silakan coba lagi nanti."
            )
            return []

        # Filter hanya restoran halal
        results = [r for r in restaurants if r.get("halal_certified", False)]

        if cuisine:
            results = [r for r in results if r.get("cuisine", "").lower() == str(cuisine).lower()]

        if "vegetarian" in dietary:
            results = [r for r in results if "vegetarian" in r.get("tags", [])]
        elif "vegan" in dietary:
            results = [r for r in results if "vegan" in r.get("tags", [])]
        elif "non-pedas" in dietary or "tidak pedas" in dietary:
            results = [r for r in results if "non-pedas" in r.get("tags", [])]

        if not results: 
            dispatcher.utter_message(
                text="Maaf, belum ada rekomendasi yang cocok. Silakan coba jenis masakan atau preferensi lain."
            )
            return []

        # Urutkan sederhana: rating desc, lalu jarak asc
        def safe_float(val, default=0.0):
            try:
                return float(val)
            except (TypeError, ValueError):
                return default

        results = sorted(
            results,
            key=lambda r: (-safe_float(r.get("rating", 0)), safe_float(r.get("distance_km", 999)))
        )
        top = results[:5]

        lines = []
        for r in top:
            lines.append(
                f"- {r.get('name', 'N/A')} ({r.get('cuisine', 'N/A')}) • ⭐ {r.get('rating', 0)} • {r.get('price_range', 'N/A')}"
            )

        dispatcher.utter_message(
            text="Rekomendasi halal untukmu:\n" + "\n".join(lines)
        )

        # Simpan pilihan pertama sebagai konteks selanjutnya
        return [SlotSet("selected_restaurant", top[0].get("name", ""))]


class ActionFindNearby(Action):
    def name(self) -> Text:
        return "action_find_nearby"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        # Fetch restaurants from API
        restaurants = fetch_restaurants()
        
        if not restaurants:
            dispatcher.utter_message(
                text="Maaf, tidak bisa mengambil data restoran saat ini. Silakan coba lagi nanti."
            )
            return []
        
        nearby = sorted(restaurants, key=lambda r: r.get("distance_km", 999))[:3]
        lines = []
        for r in nearby:
            halal = "Halal" if r.get("halal_certified", False) else "Non-halal"
            lines.append(
                f"- {r.get('name', 'N/A')} • {r.get('cuisine', 'N/A')} • {r.get('distance_km', 0):.1f} km • {halal}"
            )

        dispatcher.utter_message(
            text="Ini beberapa tempat terdekat:\n" + "\n".join(lines)
        )
        return [SlotSet("selected_restaurant", nearby[0].get("name", "") if nearby else "")]


class ActionProvideLocation(Action):
    def name(self) -> Text:
        return "action_provide_location"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        r = resolve_restaurant(tracker)
        if not r:
            dispatcher.utter_message(text="Nama restoran yang dimaksud apa ya?")
            return []
        dispatcher.utter_message(text=f"Lokasi {r.get('name', 'N/A')}: {r.get('location', 'Tidak tersedia')}.")
        return []


class ActionGetOpeningHours(Action):
    def name(self) -> Text:
        return "action_get_opening_hours"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        r = resolve_restaurant(tracker)
        if not r:
            dispatcher.utter_message(text="Untuk jam operasional, sebutkan nama restorannya.")
            return []
        dispatcher.utter_message(
            text=f"Jam operasional {r.get('name', 'N/A')}: {r.get('opening_hours', 'Tidak tersedia')}."
        )
        return []


class ActionGetPriceInfo(Action):
    def name(self) -> Text:
        return "action_get_price_info"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        r = resolve_restaurant(tracker)
        if not r:
            dispatcher.utter_message(text="Restoran mana yang ingin kamu cek harganya?")
            return []
        dispatcher.utter_message(
            text=f"Kisaran harga di {r.get('name', 'N/A')}: {r.get('price_range', 'Tidak tersedia')}."
        )
        return []


class ActionDescribeMenu(Action):
    def name(self) -> Text:
        return "action_describe_menu"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        r = resolve_restaurant(tracker)
        if not r:
            dispatcher.utter_message(text="Sebutkan nama restoran untuk melihat menunya.")
            return []
        menu_list = r.get("menu", [])
        menu = ", ".join(menu_list) if isinstance(menu_list, list) else str(menu_list)
        dispatcher.utter_message(text=f"Menu unggulan di {r.get('name', 'N/A')}: {menu}.")
        return []


class ActionCheckCertificate(Action):
    def name(self) -> Text:
        return "action_check_certificate"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        r = resolve_restaurant(tracker)
        if not r:
            dispatcher.utter_message(text="Restoran mana yang ingin kamu cek sertifikat halalnya?")
            return []
        halal_cert = r.get("halal_certified", False)
        if halal_cert:
            dispatcher.utter_message(text=f"{r.get('name', 'N/A')} bersertifikat halal.")
        else:
            dispatcher.utter_message(text=f"{r.get('name', 'N/A')} belum bersertifikat halal.")
        return [SlotSet("has_halal_certificate", halal_cert)]


class ActionGetRating(Action):
    def name(self) -> Text:
        return "action_get_rating"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        r = resolve_restaurant(tracker)
        if not r:
            dispatcher.utter_message(text="Sebutkan nama restoran yang ingin dilihat ratingnya.")
            return []
        dispatcher.utter_message(text=f"Rating {r.get('name', 'N/A')}: ⭐ {r.get('rating', 0)}.")
        return []


class ActionLogComplaint(Action):
    def name(self) -> Text:
        return "action_log_complaint"

    def run(
        self, dispatcher: CollectingDispatcher, tracker: Tracker, domain: Dict[Text, Any]
    ) -> List[Dict[Text, Any]]:
        # Ambil pesan terakhir sebagai isi keluhan (sederhana)
        complaint_text = tracker.latest_message.get("text", "")
        dispatcher.utter_message(text="Keluhanmu sudah dicatat. Terima kasih atas laporannya.")
        return [SlotSet("last_complaint", complaint_text)]


# Contoh bawaan (tidak digunakan di cerita, dibiarkan untuk referensi)
class ActionCheckSufficientFunds(Action):
    def name(self) -> Text:
        return "action_check_sufficient_funds"

    def run(
        self,
        dispatcher: CollectingDispatcher,
        tracker: Tracker,
        domain: Dict[Text, Any],
    ) -> List[Dict[Text, Any]]:
        balance = 1000
        transfer_amount = tracker.get_slot("amount") or 0
        try:
            has_sufficient_funds = float(transfer_amount) <= balance
        except Exception:
            has_sufficient_funds = False
        return [SlotSet("has_sufficient_funds", has_sufficient_funds)]
