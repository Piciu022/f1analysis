#!/usr/bin/env python3
"""
F1 Analysis — Historical Data Pipeline
=======================================
Pobiera dane historyczne z OpenF1 API i zapisuje do MongoDB.

Użycie:
    python fetch_history.py                     # pobiera dane dla lat 2023–2024
    python fetch_history.py --years 2023        # tylko rok 2023
    python fetch_history.py --years 2023 2024   # lata 2023 i 2024
    python fetch_history.py --test              # pobiera tylko 1 sesję (tryb testowy)

Kolekcje MongoDB (baza: f1analysis):
    sessions     — wszystkie sesje (FP1, FP2, FP3, Quali, Race)
    drivers      — kierowcy per sesja
    laps         — czasy okrążeń
    pit          — pit-stopy
    race_control — flagi, safety car, VSC
    weather      — dane pogodowe
    position     — pozycje kierowców podczas wyścigu
"""

import argparse
import time
import sys
from datetime import datetime

import requests
from pymongo import MongoClient, UpdateOne
from pymongo.errors import ConnectionFailure

# ─── Konfiguracja ──────────────────────────────────────────────────────────────
OPENF1_BASE = "https://api.openf1.org/v1"
MONGO_URI = "mongodb://localhost:27017"
DB_NAME = "f1analysis"

# Endpointy do pobrania (poza sessions i drivers które pobieramy osobno)
ENDPOINTS = ["laps", "pit", "race_control", "weather", "position"]

# Opóźnienie między zapytaniami API (ms) — nie przeciążamy serwera
DELAY_BETWEEN_REQUESTS = 1.0  # sekundy


# ─── Pomocnicze funkcje ────────────────────────────────────────────────────────

def log(msg: str, level: str = "INFO"):
    """Wypisuje wiadomość z timestampem."""
    ts = datetime.now().strftime("%H:%M:%S")
    icons = {"INFO": "ℹ️ ", "OK": "✅", "WARN": "⚠️ ", "ERR": "❌", "DATA": "📦"}
    icon = icons.get(level, "  ")
    print(f"[{ts}] {icon} {msg}")


def openf1_get(endpoint: str, params: dict = None, retries: int = 5) -> list:
    """
    Wykonuje zapytanie GET do OpenF1 API z obsługą błędów i ponownymi próbami.
    Zwraca listę wyników (JSON).
    Obsługuje 429 (Too Many Requests) z exponential backoff.
    """
    url = f"{OPENF1_BASE}/{endpoint}"
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get(url, params=params, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            if isinstance(data, list):
                return data
            return []
        except requests.exceptions.Timeout:
            log(f"Timeout {endpoint} (próba {attempt}/{retries})", "WARN")
            time.sleep(5 * attempt)
        except requests.exceptions.HTTPError as e:
            if resp.status_code == 429:
                wait = 10 * attempt  # 10s, 20s, 30s, 40s...
                log(f"Rate limit 429 [{endpoint}] — czekam {wait}s (próba {attempt}/{retries})", "WARN")
                time.sleep(wait)
                continue
            elif resp.status_code == 404:
                return []
            else:
                log(f"HTTP error {endpoint}: {e}", "WARN")
                time.sleep(3)
                break
        except Exception as e:
            log(f"Błąd {endpoint}: {e} (próba {attempt}/{retries})", "WARN")
            time.sleep(3 * attempt)
    return []


def upsert_many(collection, records: list, key_fields: list):
    """
    Wstawia lub aktualizuje rekordy w kolekcji MongoDB.
    key_fields — lista pól tworzących unikalny klucz (np. ['session_key', 'lap_number', 'driver_number'])
    """
    if not records:
        return 0
    ops = []
    for rec in records:
        filter_doc = {k: rec.get(k) for k in key_fields}
        ops.append(UpdateOne(filter_doc, {"$set": rec}, upsert=True))
    result = collection.bulk_write(ops, ordered=False)
    return result.upserted_count + result.modified_count


# ─── Połączenie z MongoDB ──────────────────────────────────────────────────────

def connect_mongo():
    """Łączy się z MongoDB, zwraca bazę danych f1analysis."""
    log("Łączę z MongoDB...")
    try:
        client = MongoClient(MONGO_URI, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        db = client[DB_NAME]
        log(f"Połączono z MongoDB → baza: {DB_NAME}", "OK")
        return db
    except ConnectionFailure as e:
        log(f"Nie można połączyć z MongoDB: {e}", "ERR")
        log("Upewnij się, że MongoDB jest uruchomione (brew services start mongodb-community)", "ERR")
        sys.exit(1)


# ─── Główny pipeline ───────────────────────────────────────────────────────────

def fetch_sessions(years: list) -> list:
    """Pobiera listę sesji dla podanych lat."""
    all_sessions = []
    for year in years:
        log(f"Pobieranie sesji dla roku {year}...")
        sessions = openf1_get("sessions", {"year": year})
        log(f"  → {len(sessions)} sesji dla {year}", "DATA")
        all_sessions.extend(sessions)
        time.sleep(DELAY_BETWEEN_REQUESTS)
    return all_sessions


def save_sessions(db, sessions: list):
    """Zapisuje sesje do MongoDB."""
    count = upsert_many(db["sessions"], sessions, ["session_key"])
    log(f"Zapisano/zaktualizowano {count} sesji", "OK")


def fetch_and_save_drivers(db, sessions: list):
    """Pobiera i zapisuje kierowców dla każdej sesji."""
    log("Pobieranie kierowców...")
    total = 0
    for i, session in enumerate(sessions):
        sk = session.get("session_key")
        if not sk:
            continue
        drivers = openf1_get("drivers", {"session_key": sk})
        if drivers:
            count = upsert_many(db["drivers"], drivers, ["session_key", "driver_number"])
            total += count
        if (i + 1) % 10 == 0:
            log(f"  Kierowcy: {i + 1}/{len(sessions)} sesji przetworzonych...")
        time.sleep(DELAY_BETWEEN_REQUESTS)
    log(f"Zapisano/zaktualizowano {total} rekordów kierowców", "OK")


def fetch_and_save_endpoint(db, endpoint: str, sessions: list, key_fields: list):
    """Ogólna funkcja do pobierania i zapisywania dowolnego endpointu per sesja."""
    log(f"Pobieranie: {endpoint}...")
    total = 0
    for i, session in enumerate(sessions):
        sk = session.get("session_key")
        if not sk:
            continue
        records = openf1_get(endpoint, {"session_key": sk})
        if records:
            count = upsert_many(db[endpoint], records, key_fields)
            total += count
        if (i + 1) % 10 == 0:
            log(f"  {endpoint}: {i + 1}/{len(sessions)} sesji przetworzonych...")
        time.sleep(DELAY_BETWEEN_REQUESTS)
    log(f"Zapisano/zaktualizowano {total} rekordów [{endpoint}]", "OK")


def create_indexes(db):
    """Tworzy indeksy MongoDB dla szybszego wyszukiwania."""
    log("Tworzę indeksy MongoDB...")
    db["sessions"].create_index([("session_key", 1)], unique=True)
    db["sessions"].create_index([("year", 1), ("session_type", 1)])
    db["drivers"].create_index([("session_key", 1), ("driver_number", 1)])
    db["laps"].create_index([("session_key", 1), ("driver_number", 1), ("lap_number", 1)])
    db["pit"].create_index([("session_key", 1), ("driver_number", 1)])
    db["race_control"].create_index([("session_key", 1), ("date", 1)])
    db["weather"].create_index([("session_key", 1), ("date", 1)])
    db["position"].create_index([("session_key", 1), ("driver_number", 1), ("date", 1)])
    log("Indeksy utworzone", "OK")


def print_stats(db):
    """Wypisuje statystyki zapisanych danych."""
    print("\n" + "═" * 50)
    print("📊 STATYSTYKI BAZY DANYCH f1analysis")
    print("═" * 50)
    collections = ["sessions", "drivers", "laps", "pit", "race_control", "weather", "position"]
    for col in collections:
        count = db[col].count_documents({})
        print(f"  {col:<15} → {count:>8} rekordów")
    print("═" * 50)


# ─── Konfiguracja kluczy endpointów ───────────────────────────────────────────

ENDPOINT_KEYS = {
    "laps": ["session_key", "driver_number", "lap_number"],
    "pit": ["session_key", "driver_number", "pit_duration"],
    "race_control": ["session_key", "date", "message"],
    "weather": ["session_key", "date"],
    "position": ["session_key", "driver_number", "date"],
}


# ─── Entrypoint ───────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Pobiera dane F1 z OpenF1 API i zapisuje do MongoDB."
    )
    parser.add_argument(
        "--years", nargs="+", type=int, default=[2023, 2024],
        help="Lata do pobrania (domyślnie: 2023 2024)"
    )
    parser.add_argument(
        "--test", action="store_true",
        help="Tryb testowy — pobiera tylko pierwszą dostępną sesję"
    )
    args = parser.parse_args()

    print("\n" + "═" * 50)
    print("🏎️  F1 ANALYSIS — HISTORICAL DATA PIPELINE")
    print("═" * 50)

    db = connect_mongo()

    # 1. Sesje
    sessions = fetch_sessions(args.years)
    if not sessions:
        log("Nie znaleziono sesji! Sprawdź połączenie z internetem.", "ERR")
        sys.exit(1)

    if args.test:
        sessions = sessions[:1]
        log(f"Tryb testowy — przetwarzam tylko: {sessions[0].get('session_name', 'N/A')} ({sessions[0].get('session_key')})", "WARN")

    save_sessions(db, sessions)

    # 2. Kierowcy
    fetch_and_save_drivers(db, sessions)

    # 3. Pozostałe endpointy
    for endpoint in ENDPOINTS:
        key_fields = ENDPOINT_KEYS.get(endpoint, ["session_key"])
        fetch_and_save_endpoint(db, endpoint, sessions, key_fields)

    # 4. Indeksy
    create_indexes(db)

    # 5. Podsumowanie
    print_stats(db)

    print("\n✅ Gotowe! Otwórz MongoDB Compass i połącz się z: mongodb://localhost:27017")
    print("   Baza danych: f1analysis\n")


if __name__ == "__main__":
    main()
