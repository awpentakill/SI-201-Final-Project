"""
ev_data_loader_normalized.py

Run this file multiple times to gradually populate your database.

Normalization:
- All repeated strings (network name, city, state, zip, status_code,
  neighborhood name) live in separate dimension tables.
- Main tables (Stations, Demographics, Neighborhoods, AirQuality) use
  INTEGER foreign keys instead of repeating strings.

Each run:
- Inserts at most 25 new rows from the EV stations API (OpenChargeMap)
- Inserts at most 25 new rows from the Census API
- Inserts at most 25 new rows from the neighborhood website
- Inserts at most 25 new rows from the Open-Meteo Air Quality API
"""

import os
import sqlite3
import requests
from bs4 import BeautifulSoup

# =========================
# CONFIG
# =========================

DB_NAME = "ev_inequality.db"

# Put your real keys here or import from a secrets.py file
# (Census key is still required; OpenChargeMap key is optional but recommended)
CENSUS_API_KEY = "8bcce3bbe73159e44a96af6b0c89760fbdf1e55c"
OPENCHARGEMAP_API_KEY = '18c16888-1f31-4f2a-855a-95bd32b06431'

STATE_FIPS = "26"  # 26 = Michigan
NEIGHBORHOOD_URL = "https://www.zipcodestogo.com/Michigan/"
AIR_QUALITY_BASE_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
CENSUS_BASE_URL = "https://api.census.gov/data/2022/acs/acs5"
OPENCHARGEMAP_BASE_URL = "https://api.openchargemap.io/v3/poi"


# =========================
# DB SETUP
# =========================

def set_up_database(db_name):
    path = os.path.dirname(os.path.abspath(__file__))
    conn = sqlite3.connect(os.path.join(path, db_name))
    cur = conn.cursor()
    return cur, conn


def create_tables(cur, conn):
    """
    Create all tables once. They are re-used across runs.

    Dimension tables hold strings once:
    - Networks
    - Cities
    - States
    - Zips
    - StatusCodes
    - NeighborhoodNames

    Main tables use only integer IDs for these.
    """

    # ----- Dimension tables -----

    cur.execute("""
        CREATE TABLE IF NOT EXISTS Networks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS Cities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS States (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS Zips (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS StatusCodes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            code TEXT UNIQUE
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS NeighborhoodNames (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE
        )
    """)

    # ----- Main tables -----

    # Stations from OpenChargeMap API
    cur.execute("""
        CREATE TABLE IF NOT EXISTS Stations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            api_station_id INTEGER UNIQUE,
            name TEXT,
            city_id INTEGER,
            state_id INTEGER,
            zip_id INTEGER,
            latitude REAL,
            longitude REAL,
            network_id INTEGER,
            status_id INTEGER,
            FOREIGN KEY (city_id) REFERENCES Cities(id),
            FOREIGN KEY (state_id) REFERENCES States(id),
            FOREIGN KEY (zip_id) REFERENCES Zips(id),
            FOREIGN KEY (network_id) REFERENCES Networks(id),
            FOREIGN KEY (status_id) REFERENCES StatusCodes(id)
        )
    """)

    # Demographics from Census API (one row per ZIP)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS Demographics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            zip_id INTEGER UNIQUE,
            name TEXT,
            population_total INTEGER,
            median_household_income INTEGER,
            white_count INTEGER,
            black_count INTEGER,
            FOREIGN KEY (zip_id) REFERENCES Zips(id)
        )
    """)

    # Neighborhood ZIPs from website
    cur.execute("""
        CREATE TABLE IF NOT EXISTS Neighborhoods (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            neighborhood_id INTEGER,
            city_id INTEGER,
            zip_id INTEGER,
            FOREIGN KEY (neighborhood_id) REFERENCES NeighborhoodNames(id),
            FOREIGN KEY (city_id) REFERENCES Cities(id),
            FOREIGN KEY (zip_id) REFERENCES Zips(id),
            UNIQUE(neighborhood_id, zip_id)
        )
    """)

    # NEW: dimension table for time strings
    cur.execute("""
            CREATE TABLE IF NOT EXISTS AirQualityTimes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                time TEXT UNIQUE
            )
        """)

    # UPDATED: AirQuality now stores time_id (INTEGER FK), not time TEXT
    cur.execute("""
            CREATE TABLE IF NOT EXISTS AirQuality (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                station_id INTEGER UNIQUE,
                time_id INTEGER,
                us_aqi INTEGER,
                pm25 REAL,
                pm10 REAL,
                FOREIGN KEY (station_id) REFERENCES Stations(id),
                FOREIGN KEY (time_id) REFERENCES AirQualityTimes(id)
            )
        """)

    conn.commit()


# =========================
# Dimension helpers
# =========================

def get_or_create_network(cur, name):
    if not name:
        name = "Unknown"
    cur.execute("INSERT OR IGNORE INTO Networks (name) VALUES (?)", (name,))
    cur.execute("SELECT id FROM Networks WHERE name = ?", (name,))
    return cur.fetchone()[0]


def get_or_create_city(cur, name):
    if not name:
        name = "Unknown"
    cur.execute("INSERT OR IGNORE INTO Cities (name) VALUES (?)", (name,))
    cur.execute("SELECT id FROM Cities WHERE name = ?", (name,))
    return cur.fetchone()[0]


def get_or_create_state(cur, code):
    if not code:
        code = "NA"
    cur.execute("INSERT OR IGNORE INTO States (code) VALUES (?)", (code,))
    cur.execute("SELECT id FROM States WHERE code = ?", (code,))
    return cur.fetchone()[0]


def get_or_create_zip(cur, code):
    if not code:
        code = "00000"
    code = str(code)[:5]  # normalize to 5-digit string
    cur.execute("INSERT OR IGNORE INTO Zips (code) VALUES (?)", (code,))
    cur.execute("SELECT id FROM Zips WHERE code = ?", (code,))
    return cur.fetchone()[0]


def get_or_create_status(cur, code):
    if not code:
        code = "Unknown"
    cur.execute("INSERT OR IGNORE INTO StatusCodes (code) VALUES (?)", (code,))
    cur.execute("SELECT id FROM StatusCodes WHERE code = ?", (code,))
    return cur.fetchone()[0]


def get_or_create_neighborhood_name(cur, name):
    if not name:
        name = "Unknown"
    cur.execute("INSERT OR IGNORE INTO NeighborhoodNames (name) VALUES (?)", (name,))
    cur.execute("SELECT id FROM NeighborhoodNames WHERE name = ?", (name,))
    return cur.fetchone()[0]



# =========================
# CENSUS / ACS API
# =========================

def fetch_demographics_for_state(state_fips):
    """
    Get ACS data for all ZIP Code Tabulation Areas in the U.S.
    Then filter to desired state using ZIP prefixes (48xxx/49xxx for MI).
    """
    params = {
        "get": "NAME,B01003_001E,B19013_001E,B02001_002E,B02001_003E",
        "for": "zip code tabulation area:*",
        "key": CENSUS_API_KEY
    }

    resp = requests.get(CENSUS_BASE_URL, params=params)
    print("Census request URL:", resp.url)
    print("Census status code:", resp.status_code)

    try:
        resp.raise_for_status()
    except requests.HTTPError:
        print("Error from Census API:")
        print(resp.text[:500])
        return []

    try:
        raw = resp.json()
    except ValueError:
        print("Census did not return JSON:")
        print(resp.text[:500])
        return []

    headers = raw[0]
    rows = raw[1:]

    data = []
    for row in rows:
        item = dict(zip(headers, row))
        zcta = item["zip code tabulation area"]
        name = item["NAME"]
        pop = item["B01003_001E"]
        income = item["B19013_001E"]
        white = item["B02001_002E"]
        black = item["B02001_003E"]

        # Filter to Michigan ZCTAs (48xxx, 49xxx)
        if state_fips == "26" and not zcta.startswith(("48", "49")):
            continue

        def safe_int(val):
            try:
                return int(val)
            except (TypeError, ValueError):
                return None

        data.append({
            "zip": zcta,
            "name": name,
            "population_total": safe_int(pop),
            "median_household_income": safe_int(income),
            "white_count": safe_int(white),
            "black_count": safe_int(black)
        })

    return data


def store_demographics_batch(cur, conn, state_fips="26", batch_size=25):
    """
    Insert at most `batch_size` new ZIP rows into Demographics.
    Uses zip_id foreign key, no repeated zip strings.
    """
    # Existing zip_ids
    cur.execute("SELECT zip_id FROM Demographics")
    existing_zip_ids = {row[0] for row in cur.fetchall()}

    all_rows = fetch_demographics_for_state(state_fips)

    inserted = 0
    for row in all_rows:
        if inserted >= batch_size:
            break

        zip_code = row["zip"]
        zip_id = get_or_create_zip(cur, zip_code)

        if zip_id in existing_zip_ids:
            continue

        cur.execute("""
            INSERT INTO Demographics
                (zip_id, name, population_total, median_household_income,
                 white_count, black_count)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            zip_id,
            row["name"],
            row["population_total"],
            row["median_household_income"],
            row["white_count"],
            row["black_count"]
        ))

        existing_zip_ids.add(zip_id)
        inserted += 1

    conn.commit()
    print(f"Inserted {inserted} new Demographics rows this run.")

    cur.execute("SELECT COUNT(*) FROM Demographics")
    total = cur.fetchone()[0]
    print(f"Total Demographics rows: {total}")


# =========================
# WEBSITE SCRAPING (NEIGHBORHOODS)
# =========================

def scrape_neighborhood_zip(url):
    """
    Scrape ZIP -> city -> county from ZipCodeToGo Michigan page
    and build a JSON-like list:

        {"neighborhood": "Algonac, Saint Clair County",
         "city": "Algonac",
         "zip": "48001"}

    We treat "City, County" as the neighborhood label.
    """
    resp = requests.get(url)
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")

    table = soup.find("table")
    if not table:
        return []

    rows = table.find_all("tr")[1:]  # skip header row
    data = []

    for row in rows:
        cols = [c.get_text(strip=True) for c in row.find_all("td")]
        if len(cols) < 3:
            continue

        zip_code = cols[0]          # e.g. "48001"
        city = cols[1]              # e.g. "Algonac"
        county = cols[2]            # e.g. "Saint Clair"

        neighborhood_label = f"{city}, {county} County"

        data.append({
            "neighborhood": neighborhood_label,
            "city": city,
            "zip": zip_code
        })

    return data


def store_neighborhoods_batch(cur, conn, url, batch_size=25):
    """
    Insert at most `batch_size` new rows into Neighborhoods.

    Neighborhoods table uses:
    - neighborhood_id (FK to NeighborhoodNames)
    - city_id (FK to Cities)
    - zip_id (FK to Zips)
    """
    # Get existing (neighborhood_id, zip_id) pairs
    cur.execute("SELECT neighborhood_id, zip_id FROM Neighborhoods")
    existing_pairs = {(row[0], row[1]) for row in cur.fetchall()}

    scraped = scrape_neighborhood_zip(url)

    inserted = 0
    for row in scraped:
        if inserted >= batch_size:
            break

        neighborhood_name_id = get_or_create_neighborhood_name(cur, row["neighborhood"])
        city_id = get_or_create_city(cur, row["city"])
        zip_id = get_or_create_zip(cur, row["zip"])

        pair = (neighborhood_name_id, zip_id)
        if pair in existing_pairs:
            continue

        cur.execute("""
            INSERT INTO Neighborhoods (neighborhood_id, city_id, zip_id)
            VALUES (?, ?, ?)
        """, (neighborhood_name_id, city_id, zip_id))

        existing_pairs.add(pair)
        inserted += 1

    conn.commit()
    print(f"Inserted {inserted} new Neighborhoods rows this run.")

    cur.execute("SELECT COUNT(*) FROM Neighborhoods")
    total = cur.fetchone()[0]
    print(f"Total Neighborhoods rows: {total}")

# =========================
# OPENCHARGEMAP EV STATIONS API
# =========================


def fetch_stations_from_openchargemap(api_key="", country_code="US", state="MI", max_results=5000):
    """
    Fetch EV charging locations from OpenChargeMap.

    Returns a list of station dicts from the API.
    """
    params = {
        "output": "json",
        "countrycode": country_code,
        "state": state,
        "maxresults": max_results,
        "compact": "true",
        "verbose": "false",
    }
    # API key is optional but recommended; only include if non-empty
    if api_key:
        params["key"] = api_key

    resp = requests.get(OPENCHARGEMAP_BASE_URL, params=params, timeout=30)
    resp.raise_for_status()
    data = resp.json()
    return data  # list of POIs


def store_stations_batch(cur, conn,
                         state="MI",
                         batch_size=25,
                         api_key=OPENCHARGEMAP_API_KEY):
    """
    Insert at most `batch_size` new stations into Stations + dimension tables
    from OpenChargeMap, filtered to Michigan.

    Important:
      - We allow stations to create new ZIPs via get_or_create_zip.
      - Alignment with Demographics is handled LATER via SQL joins:
        only ZIPs that appear in Demographics are analyzed in calculations.
    """
    try:
        stations = fetch_stations_from_openchargemap(
            api_key=api_key,
            country_code="US",
            state=state,
            max_results=1000
        )
    except (requests.HTTPError, RuntimeError) as e:
        print("Skipping station update due to error:", e)
        return

    # Already-seen station IDs
    cur.execute("SELECT api_station_id FROM Stations")
    existing_ids = {row[0] for row in cur.fetchall() if row[0] is not None}

    inserted = 0

    for poi in stations:
        if inserted >= batch_size:
            break

        address = poi.get("AddressInfo") or {}

        # Filter to Michigan only
        state_field = (address.get("StateOrProvince") or "").strip().upper()
        if state_field not in ("MI", "MICHIGAN"):
            continue

        station_id = poi.get("ID")
        if station_id is None or station_id in existing_ids:
            continue

        operator = poi.get("OperatorInfo") or {}
        status = poi.get("StatusType") or {}

        name = address.get("Title") or "Unknown station"
        city_name = address.get("Town") or "Unknown"
        state_code = "MI"  # we know it’s Michigan now
        postcode = address.get("Postcode")
        lat = address.get("Latitude")
        lon = address.get("Longitude")
        network_name = operator.get("Title") or "Unknown"
        status_title = status.get("Title") or "Unknown"

        # Normalize postcode → 5-digit ZIP string where possible
        zip_code = None
        if isinstance(postcode, str):
            digits = "".join(ch for ch in postcode if ch.isdigit())
            if len(digits) >= 5:
                zip_code = digits[:5]
            elif len(postcode) >= 5:
                zip_code = postcode[:5]
        elif isinstance(postcode, (int, float)):
            zip_code = str(int(postcode)).zfill(5)

        # 🔵 IMPORTANT: stations are allowed to create ZIPs here
        zip_id = get_or_create_zip(cur, zip_code) if zip_code else get_or_create_zip(cur, None)

        city_id = get_or_create_city(cur, city_name)
        state_id = get_or_create_state(cur, state_code)
        network_id = get_or_create_network(cur, network_name)
        status_id = get_or_create_status(cur, status_title)

        cur.execute("""
            INSERT INTO Stations
                (api_station_id, name, city_id, state_id, zip_id,
                 latitude, longitude, network_id, status_id)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            station_id,
            name,
            city_id,
            state_id,
            zip_id,
            lat,
            lon,
            network_id,
            status_id
        ))

        existing_ids.add(station_id)
        inserted += 1

    conn.commit()
    print(f"Inserted {inserted} new Michigan stations this run.")

    cur.execute("SELECT COUNT(*) FROM Stations")
    total = cur.fetchone()[0]
    print(f"Total Stations rows: {total}")





# =========================
# OPEN-METEO AIR QUALITY API
# =========================

def get_or_create_airquality_time(cur, time_str):
    """
    Normalize the time string for air quality into a dimension table.

    Returns:
        time_id (int) or None if time_str is falsy.
    """
    if not time_str:
        return None

    cur.execute("""
        INSERT OR IGNORE INTO AirQualityTimes (time)
        VALUES (?)
    """, (time_str,))
    cur.execute("SELECT id FROM AirQualityTimes WHERE time = ?", (time_str,))
    row = cur.fetchone()
    return row[0] if row else None


def fetch_air_quality_for_coord(lat, lon):
    """
    Call Open-Meteo Air Quality API for a single coordinate and
    return a snapshot: (time, us_aqi, pm25, pm10).
    """
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "us_aqi,pm2_5,pm10",
        "timezone": "auto"
    }

    resp = requests.get(AIR_QUALITY_BASE_URL, params=params)
    resp.raise_for_status()
    data = resp.json()

    current = data.get("current", {})
    time = current.get("time")
    us_aqi = current.get("us_aqi")
    pm25 = current.get("pm2_5")
    pm10 = current.get("pm10")

    return time, us_aqi, pm25, pm10


def store_air_quality_batch(cur, conn, batch_size=25):
    """
    Insert at most `batch_size` new air quality rows.

    - Find Stations with lat/lon that do NOT yet have an AirQuality record.
    - For each, call Open-Meteo and insert one row into AirQuality.
    """
    cur.execute("""
        SELECT id, latitude, longitude
        FROM Stations
        WHERE latitude IS NOT NULL
          AND longitude IS NOT NULL
          AND id NOT IN (SELECT station_id FROM AirQuality)
        LIMIT ?
    """, (batch_size,))

    stations_to_fetch = cur.fetchall()
    print(f"Stations without AirQuality rows: {len(stations_to_fetch)}")

    inserted = 0

    for station_id, lat, lon in stations_to_fetch:
        if lat is None or lon is None:
            continue

        try:
            time, us_aqi, pm25, pm10 = fetch_air_quality_for_coord(lat, lon)
        except requests.HTTPError as e:
            print(f"Air quality request failed for station {station_id}: {e}")
            continue
        except ValueError as e:
            print(f"Air quality JSON parse failed for station {station_id}: {e}")
            continue

        time_id = get_or_create_airquality_time(cur, time)

        cur.execute("""
            INSERT OR IGNORE INTO AirQuality (station_id, time_id, us_aqi, pm25, pm10)
            VALUES (?, ?, ?, ?, ?)
        """, (station_id, time_id, us_aqi, pm25, pm10))

        if cur.rowcount > 0:
            inserted += 1

    conn.commit()
    print(f"Inserted {inserted} new AirQuality rows this run.")

    cur.execute("SELECT COUNT(*) FROM AirQuality")
    total = cur.fetchone()[0]
    print(f"Total AirQuality rows: {total}")


# =========================
# MAIN
# =========================

def main():
    cur, conn = set_up_database(DB_NAME)
    create_tables(cur, conn)

    # 1. Demographics from Census (creates Zips for Census ZCTAs)
    store_demographics_batch(cur, conn, state_fips=STATE_FIPS, batch_size=25)

    # 2. EV Stations from OpenChargeMap, aligned to existing Zips
    store_stations_batch(cur, conn, state="MI", batch_size=25, api_key=OPENCHARGEMAP_API_KEY)

    # 3. Neighborhood ZIP mappings from website
    store_neighborhoods_batch(cur, conn, NEIGHBORHOOD_URL, batch_size=25)

    # 4. Air quality at station locations from Open-Meteo
    store_air_quality_batch(cur, conn, batch_size=25)

    conn.close()



if __name__ == "__main__":
    main()
