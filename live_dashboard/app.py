#!/usr/bin/env python3
"""
F1 Analysis — Live Dashboard Server
=====================================
Serwer Flask odpytujący OpenF1 API co 5 sekund i serwujący dashboard.

Uruchomienie:
    cd live_dashboard
    python app.py

Następnie otwórz: http://localhost:5000
"""

from flask import Flask, jsonify, render_template
import requests
import time
import threading
from datetime import datetime

app = Flask(__name__)

OPENF1_BASE = "https://api.openf1.org/v1"

# Cache — przechowuje ostatnio pobrane dane (odświeżane w tle)
_cache = {
    "session": None,
    "drivers": {},
    "laps": [],
    "positions": [],
    "pit": [],
    "race_control": [],
    "weather": None,
    "last_update": None,
    "error": None,
}
_cache_lock = threading.Lock()


# ─── OpenF1 helpers ────────────────────────────────────────────────────────────

def openf1_get(endpoint: str, params: dict = None) -> list | dict | None:
    try:
        resp = requests.get(f"{OPENF1_BASE}/{endpoint}", params=params, timeout=10)
        resp.raise_for_status()
        return resp.json()
    except Exception as e:
        print(f"[OpenF1] Error {endpoint}: {e}")
        return None


def get_latest_session():
    """Pobiera aktualną/ostatnią sesję."""
    data = openf1_get("sessions", {"session_key": "latest"})
    if data and isinstance(data, list):
        return data[0]
    return None


def get_drivers_map(session_key: int) -> dict:
    """Zwraca słownik {driver_number: driver_info}."""
    data = openf1_get("drivers", {"session_key": session_key})
    if not data:
        return {}
    return {d.get("driver_number"): d for d in data}


def get_latest_laps(session_key: int) -> list:
    """Pobiera czasy okrążeń — ostatnie okrążenie każdego kierowcy."""
    data = openf1_get("laps", {"session_key": session_key})
    if not data:
        return []
    # Grupuj po kierowcy, bierz ostatnie okrążenie
    drivers_laps = {}
    for lap in data:
        dn = lap.get("driver_number")
        lap_num = lap.get("lap_number", 0)
        if dn not in drivers_laps or lap_num > drivers_laps[dn].get("lap_number", 0):
            drivers_laps[dn] = lap
    return list(drivers_laps.values())


def get_positions(session_key: int) -> list:
    """Pobiera aktualne pozycje wszystkich kierowców."""
    data = openf1_get("position", {"session_key": session_key})
    if not data:
        return []
    # Bierz ostatnią pozycję per kierowca
    pos_map = {}
    for p in data:
        dn = p.get("driver_number")
        if dn not in pos_map or p.get("date", "") > pos_map[dn].get("date", ""):
            pos_map[dn] = p
    return sorted(pos_map.values(), key=lambda x: x.get("position", 99))


def get_pit_stops(session_key: int) -> list:
    """Pobiera pit-stopy z aktualnej sesji."""
    data = openf1_get("pit", {"session_key": session_key})
    return data or []


def get_race_control(session_key: int) -> list:
    """Pobiera ostatnie 10 komunikatów race control (flagi, SC, VSC)."""
    data = openf1_get("race_control", {"session_key": session_key})
    if not data:
        return []
    return sorted(data, key=lambda x: x.get("date", ""), reverse=True)[:10]


def get_weather(session_key: int) -> dict | None:
    """Pobiera ostatni rekord pogodowy."""
    data = openf1_get("weather", {"session_key": session_key})
    if not data:
        return None
    return sorted(data, key=lambda x: x.get("date", ""), reverse=True)[0]


# ─── Background refresh ────────────────────────────────────────────────────────

def refresh_cache():
    """Odświeża cache w tle co 5 sekund."""
    while True:
        try:
            session = get_latest_session()
            if not session:
                with _cache_lock:
                    _cache["error"] = "Brak aktywnej sesji F1"
                time.sleep(10)
                continue

            sk = session.get("session_key")

            drivers = get_drivers_map(sk)
            laps = get_latest_laps(sk)
            positions = get_positions(sk)
            pit = get_pit_stops(sk)
            race_control = get_race_control(sk)
            weather = get_weather(sk)

            # Wzbogać okrążenia o dane kierowcy i pozycję
            pos_map = {p.get("driver_number"): p.get("position", "?") for p in positions}
            enriched_laps = []
            for lap in laps:
                dn = lap.get("driver_number")
                driver = drivers.get(dn, {})
                enriched_laps.append({
                    **lap,
                    "full_name": driver.get("full_name", f"#{dn}"),
                    "team_name": driver.get("team_name", ""),
                    "team_colour": driver.get("team_colour", "AAAAAA"),
                    "name_acronym": driver.get("name_acronym", "???"),
                    "headshot_url": driver.get("headshot_url", ""),
                    "current_position": pos_map.get(dn, "?"),
                })

            # Wzbogać pit-stopy o dane kierowcy
            enriched_pit = []
            for p in pit:
                dn = p.get("driver_number")
                driver = drivers.get(dn, {})
                enriched_pit.append({
                    **p,
                    "name_acronym": driver.get("name_acronym", f"#{dn}"),
                    "team_colour": driver.get("team_colour", "AAAAAA"),
                })

            with _cache_lock:
                _cache["session"] = session
                _cache["drivers"] = drivers
                _cache["laps"] = sorted(enriched_laps, key=lambda x: x.get("lap_duration") or 999)
                _cache["positions"] = positions
                _cache["pit"] = enriched_pit
                _cache["race_control"] = race_control
                _cache["weather"] = weather
                _cache["last_update"] = datetime.now().isoformat()
                _cache["error"] = None

        except Exception as e:
            with _cache_lock:
                _cache["error"] = str(e)
            print(f"[Cache] Refresh error: {e}")

        time.sleep(5)


# ─── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/live")
def api_live():
    with _cache_lock:
        return jsonify(dict(_cache))


@app.route("/api/session")
def api_session():
    with _cache_lock:
        return jsonify(_cache.get("session"))


# ─── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("\n🏎️  F1 LIVE DASHBOARD")
    print("=" * 40)
    print("Uruchamiam serwer na: http://localhost:5000")
    print("Odświeżanie danych co 5 sekund z OpenF1 API")
    print("=" * 40 + "\n")

    # Uruchom refresh w tle
    thread = threading.Thread(target=refresh_cache, daemon=True)
    thread.start()

    # Pierwsze odświeżenie — poczekaj chwilę
    time.sleep(2)

    app.run(debug=False, host="0.0.0.0", port=5000, use_reloader=False)
