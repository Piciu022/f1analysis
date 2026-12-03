# 🏎️ F1 Analysis Platform

Analiza danych historycznych Formuły 1: pipeline pobierający dane z [OpenF1 API](https://openf1.org) do MongoDB oraz notebook z eksploracją danych i modelem ML przewidującym czas okrążenia.

![Ewolucja czasów okrążeń](docs/ewolucja_czasu_okrazen.png)

## Co potrafi

- **Pipeline danych** – pobiera sesje, kierowców, okrążenia, pit-stopy, pogodę, komunikaty race control i pozycje, a następnie zapisuje je do MongoDB (upsert, więc ponowne uruchomienie nie dubluje danych).
- **Eksploracja** – rozkład czasów okrążeń per kierowca, ewolucja tempa w trakcie wyścigu, analiza pit-stopów.
- **Modelowanie** – Random Forest i Gradient Boosting przewidujące czas okrążenia wyłącznie na podstawie informacji znanych przed okrążeniem (wiek opon, tempo z poprzednich okrążeń, pogoda). Podział train/test i walidacja są chronologiczne, a wynik porównywany jest z prostym baseline'em.

![Rozkład czasów okrążeń](docs/rozklad_czasow_okrazen.png)

## Stack

Python · MongoDB · pandas · scikit-learn · matplotlib / seaborn · Jupyter

## Instalacja

Wymagane: Python 3.10+ oraz MongoDB.

```bash
git clone https://github.com/Piciu022/f1analysis.git
cd f1analysis

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
```

MongoDB (macOS / Homebrew):

```bash
brew tap mongodb/brew
brew install mongodb-community
brew services start mongodb-community
```

## Użycie

### 1. Pobranie danych

```bash
# Dane dla 2023 i 2024 (domyślnie)
python data_pipeline/fetch_history.py

# Wybrany rok
python data_pipeline/fetch_history.py --years 2024

# Szybki test – tylko 1 sesja
python data_pipeline/fetch_history.py --test
```

Dane trafiają do bazy `f1analysis` na `mongodb://localhost:27017`. Podejrzeć je można np. w MongoDB Compass.

### 2. Notebook

```bash
cd notebooks
jupyter notebook f1_analysis_template.ipynb
```

Notebook łączy się z MongoDB, rysuje wykresy (czasy okrążeń, pit-stopy), buduje cechy i trenuje modele. Uruchomienie komórek z wykresami zapisuje też grafiki do `docs/`.

## Kolekcje MongoDB

| Kolekcja | Opis |
|---|---|
| `sessions` | Sesje F1 (FP1–3, kwalifikacje, wyścig) |
| `drivers` | Kierowcy per sesja |
| `laps` | Czasy okrążeń |
| `pit` | Pit-stopy |
| `race_control` | Flagi, Safety Car, VSC |
| `weather` | Temperatura, opady, wiatr |
| `position` | Pozycje podczas wyścigu |

## Struktura projektu

```
f1analysis/
├── data_pipeline/
│   └── fetch_history.py           # pipeline OpenF1 → MongoDB
├── notebooks/
│   └── f1_analysis_template.ipynb # eksploracja + modele ML
├── live_dashboard/                # szkielet UI (HTML/CSS) pod przyszły dashboard
├── docs/                          # grafiki do README
└── requirements.txt
```

## Plany

- [ ] Dashboard (Flask) czytający dane z MongoDB – szkielet UI jest w `live_dashboard/`
- [ ] Kompound opon jako cecha modelu (wymaga dociągnięcia endpointu `stints` w pipeline)
- [ ] Trenowanie na wielu wyścigach naraz, a nie na jednym

## Uwagi

Dane „live" z OpenF1 wymagają płatnego dostępu do API, dlatego projekt opiera się wyłącznie na danych historycznych, które są darmowe.

Dane pochodzą z [OpenF1](https://openf1.org). Projekt nie jest powiązany z Formula 1 ani FIA.
