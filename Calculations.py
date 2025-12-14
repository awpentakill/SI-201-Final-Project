"""
calculations.py

Read-only calculations for the EV charging inequality project.

Assumes the following normalized schema in ev_inequality.db:

Dimension tables:
- Networks(id, name)
- Cities(id, name)
- States(id, code)
- Zips(id, code)
- StatusCodes(id, code)
- NeighborhoodNames(id, name)

Main tables:
- Stations(id, api_station_id, name, city_id, state_id, zip_id,
           latitude, longitude, network_id, status_id)
- Demographics(id, zip_id, name, population_total,
               median_household_income, white_count, black_count)
- Neighborhoods(id, neighborhood_id, city_id, zip_id)
- AirQuality(id, station_id, time, us_aqi, pm25, pm10)

This file DOES NOT call any external APIs. It only reads from the DB and
returns Python data structures you can use for plotting / analysis.
"""

import os
import sqlite3
import statistics
from typing import List, Dict, Any, Tuple


DB_NAME = "ev_inequality.db"
OUTPUT_FILE = "ev_calculated_data.txt"


def set_up_database(db_name=DB_NAME):
    path = os.path.dirname(os.path.abspath(__file__))
    conn = sqlite3.connect(os.path.join(path, db_name))
    cur = conn.cursor()
    return cur, conn


def rows_to_dicts(cur):
    rows = cur.fetchall()
    # cur.description holds metadata about the columns of the last SELECT
    cols = [desc[0] for desc in cur.description]
    return [dict(zip(cols, row)) for row in rows]


# =========================
# ZIP-level metrics
# =========================

def calculate_zip_metrics(cur):
    """
    One row per ZIP code with:
      - station_count
      - chargers_per_10k
      - income, population
      - race counts + majority_race_group
      - avg_us_aqi, avg_pm25 (from AirQuality via Stations)
    """
    query = """
        WITH aq_zip AS (
            SELECT
                S.zip_id,
                AVG(A.us_aqi) AS avg_us_aqi,
                AVG(A.pm25)   AS avg_pm25
            FROM Stations S
            JOIN AirQuality A
              ON A.station_id = S.id
            GROUP BY S.zip_id
        ),
        stations_per_zip AS (
            SELECT
                S.zip_id,
                COUNT(DISTINCT S.id) AS station_count
            FROM Stations S
            GROUP BY S.zip_id
        )
        SELECT
            Z.code AS zip_code,
            COALESCE(SZ.station_count, 0) AS station_count,
            D.population_total,
            CASE
                WHEN D.population_total IS NOT NULL
                     AND D.population_total > 0
                THEN COALESCE(SZ.station_count, 0) * 10000.0 / D.population_total
                ELSE 0.0
            END AS chargers_per_10k,
            D.median_household_income,
            D.white_count,
            D.black_count,
            AQZ.avg_us_aqi,
            AQZ.avg_pm25
        FROM Demographics D
        JOIN Zips Z
          ON D.zip_id = Z.id
        LEFT JOIN stations_per_zip SZ
          ON SZ.zip_id = Z.id
        LEFT JOIN aq_zip AQZ
          ON AQZ.zip_id = Z.id
        ORDER BY Z.code
    """
    cur.execute(query)
    rows = cur.fetchall()

    metrics = []
    for (
        zip_code,
        station_count,
        population_total,
        chargers_per_10k,
        median_income,
        white_count,
        black_count,
        avg_us_aqi,
        avg_pm25,
    ) in rows:

        # Safely handle None counts
        w = white_count or 0
        b = black_count or 0
        total_race = w + b

        if total_race > 0:
            pct_white = w * 100.0 / total_race
            pct_black = b * 100.0 / total_race
        else:
            pct_white = None
            pct_black = None

        # Majority race label
        if pct_white is None or pct_black is None:
            majority = "Other/No Majority"
        elif pct_white > 50 and pct_white >= pct_black:
            majority = "Majority White"
        elif pct_black > 50 and pct_black > pct_white:
            majority = "Majority Black"
        else:
            majority = "Other/No Majority"

        # Clean income: treat non-positive as missing
        if median_income is not None and median_income > 0:
            median_income_clean = median_income
        else:
            median_income_clean = None

        metrics.append({
            "zip_code": zip_code,
            "station_count": station_count,
            "population_total": population_total,
            "chargers_per_10k": chargers_per_10k,
            "median_household_income": median_income_clean,
            "white_count": white_count,
            "black_count": black_count,
            "avg_us_aqi": avg_us_aqi,
            "avg_pm25": avg_pm25,
            "pct_white": pct_white,
            "pct_black": pct_black,
            "majority_race_group": majority,
        })

    return metrics




# =========================
# Income group metrics
# =========================

def _assign_income_group(median_income: int, boundaries: List[float]) -> str:
    """
    Helper to assign an income group label based on quartile boundaries.

    boundaries = [q1, q2, q3]

    Returns one of:
        - "Q1 (Lowest income)"
        - "Q2"
        - "Q3"
        - "Q4 (Highest income)"
    """
    if median_income is None:
        return "Unknown income"

    q1, q2, q3 = boundaries

    if median_income <= q1:
        return "Q1 (Lowest income)"
    elif median_income <= q2:
        return "Q2"
    elif median_income <= q3:
        return "Q3"
    else:
        return "Q4 (Highest income)"


def calculate_income_group_stats(zip_metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Aggregate ZIP-level metrics into income groups based on quartiles.

    For each group, compute:
        - group_name
        - zip_count
        - avg_median_income
        - avg_chargers_per_10k
        - avg_us_aqi (optional, if present)
        - avg_pm25   (optional)
    """
    # Collect all valid incomes (ignore non-positive or None)
    incomes = [z["median_household_income"]
               for z in zip_metrics
               if z["median_household_income"] is not None
               and z["median_household_income"] > 0]

    if not incomes:
        return []

    # Compute quartiles (Q1, median, Q3)
    incomes_sorted = sorted(incomes)
    q1 = statistics.quantiles(incomes_sorted, n=4)[0]     # 25th percentile
    q2 = statistics.median(incomes_sorted)                # 50th percentile
    q3 = statistics.quantiles(incomes_sorted, n=4)[2]     # 75th percentile

    boundaries = [q1, q2, q3]

    # Assign each ZIP to a group
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for z in zip_metrics:
        group = _assign_income_group(z["median_household_income"], boundaries)
        groups.setdefault(group, []).append(z)

    # Compute averages per group
    stats: List[Dict[str, Any]] = []
    for group_name, zips in groups.items():
        valid_chargers = [
            z["chargers_per_10k"] for z in zips
            if z["chargers_per_10k"] is not None
        ]
        valid_income = [
            z["median_household_income"] for z in zips
            if z["median_household_income"] is not None
            and z["median_household_income"] > 0
        ]
        valid_aqi = [z["avg_us_aqi"] for z in zips if z["avg_us_aqi"] is not None]
        valid_pm25 = [z["avg_pm25"] for z in zips if z["avg_pm25"] is not None]

        avg_chargers = sum(valid_chargers) / len(valid_chargers) if valid_chargers else None
        avg_income = sum(valid_income) / len(valid_income) if valid_income else None
        avg_aqi = sum(valid_aqi) / len(valid_aqi) if valid_aqi else None
        avg_pm25 = sum(valid_pm25) / len(valid_pm25) if valid_pm25 else None

        stats.append({
            "income_group": group_name,
            "zip_count": len(zips),
            "avg_median_income": avg_income,
            "avg_chargers_per_10k": avg_chargers,
            "avg_us_aqi": avg_aqi,
            "avg_pm25": avg_pm25,
        })

    # (keep the sorting code you already had below this)
    order = {
        "Q1 (Lowest income)": 1,
        "Q2": 2,
        "Q3": 3,
        "Q4 (Highest income)": 4,
        "Unknown income": 99,
    }
    stats.sort(key=lambda d: order.get(d["income_group"], 99))

    return stats



# =========================
# Race group metrics
# =========================

def calculate_race_group_stats(zip_metrics: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Aggregate ZIP-level metrics by majority racial group.

    For each group ("Majority White", "Majority Black", "Other/No Majority"),
    compute:
        - race_group
        - zip_count
        - avg_chargers_per_10k
        - avg_median_income
        - avg_us_aqi (optional)
        - avg_pm25   (optional)
    """
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for z in zip_metrics:
        group = z["majority_race_group"]
        groups.setdefault(group, []).append(z)

    stats: List[Dict[str, Any]] = []
    for group_name, zips in groups.items():
        valid_chargers = [z["chargers_per_10k"] for z in zips if z["chargers_per_10k"] is not None]
        valid_income = [
            z["median_household_income"] for z in zips
            if z["median_household_income"] is not None
               and z["median_household_income"] > 0
        ]
        valid_aqi = [z["avg_us_aqi"] for z in zips if z["avg_us_aqi"] is not None]
        valid_pm25 = [z["avg_pm25"] for z in zips if z["avg_pm25"] is not None]

        avg_chargers = sum(valid_chargers) / len(valid_chargers) if valid_chargers else None
        avg_income = sum(valid_income) / len(valid_income) if valid_income else None
        avg_aqi = sum(valid_aqi) / len(valid_aqi) if valid_aqi else None
        avg_pm25 = sum(valid_pm25) / len(valid_pm25) if valid_pm25 else None

        stats.append({
            "race_group": group_name,
            "zip_count": len(zips),
            "avg_chargers_per_10k": avg_chargers,
            "avg_median_income": avg_income,
            "avg_us_aqi": avg_aqi,
            "avg_pm25": avg_pm25,
        })

    # Sort to keep a consistent order in charts
    order = {
        "Majority White": 1,
        "Majority Black": 2,
        "Other/No Majority": 3,
    }
    stats.sort(key=lambda d: order.get(d["race_group"], 99))

    return stats


# =========================
# Neighborhood-level metrics
# =========================

def calculate_neighborhood_metrics(cur):
    """
    One row per neighborhood with:
      - station_count
      - total population
      - chargers_per_10k
      - avg_median_income
      - avg_us_aqi, avg_pm25
    """
    query = """
        WITH neigh_zip AS (
            SELECT
                N.neighborhood_id,
                N.zip_id
            FROM Neighborhoods N
        ),
        stations_per_zip AS (
            SELECT
                S.zip_id,
                COUNT(DISTINCT S.id) AS station_count
            FROM Stations S
            GROUP BY S.zip_id
        ),
        aq_zip AS (
            SELECT
                S.zip_id,
                AVG(A.us_aqi) AS avg_us_aqi,
                AVG(A.pm25)   AS avg_pm25
            FROM Stations S
            JOIN AirQuality A
              ON A.station_id = S.id
            GROUP BY S.zip_id
        )
        SELECT
            NN.name AS neighborhood_name,
            COALESCE(SUM(SZ.station_count), 0) AS station_count,
            SUM(D.population_total) AS population_total,
            CASE
                WHEN SUM(D.population_total) IS NOT NULL
                     AND SUM(D.population_total) > 0
                THEN COALESCE(SUM(SZ.station_count), 0) * 10000.0
                     / SUM(D.population_total)
                ELSE 0.0
            END AS chargers_per_10k,
            AVG(D.median_household_income) AS avg_median_income,
            AVG(AQZ.avg_us_aqi) AS avg_us_aqi,
            AVG(AQZ.avg_pm25)   AS avg_pm25
        FROM neigh_zip NZ
        JOIN NeighborhoodNames NN
          ON NZ.neighborhood_id = NN.id
        LEFT JOIN Zips Z
          ON NZ.zip_id = Z.id
        LEFT JOIN Demographics D
          ON D.zip_id = Z.id
        LEFT JOIN stations_per_zip SZ
          ON SZ.zip_id = Z.id
        LEFT JOIN aq_zip AQZ
          ON AQZ.zip_id = Z.id
        GROUP BY NN.name
        ORDER BY NN.name
    """
    cur.execute(query)
    return rows_to_dicts(cur)

def write_calculated_data_to_file(output_path: str = OUTPUT_FILE):
    """
    Run all calculations and write the results to a plain text file.
    """

    cur, conn = set_up_database()

    # Run your existing calculations
    zip_metrics = calculate_zip_metrics(cur)
    income_stats = calculate_income_group_stats(zip_metrics)
    race_stats = calculate_race_group_stats(zip_metrics)
    neighborhood_stats = calculate_neighborhood_metrics(cur)

    # Make the path absolute (optional, but nice for debugging)
    out_full = os.path.join(os.path.dirname(os.path.abspath(__file__)), output_path)

    with open(out_full, "w", encoding="utf-8") as f:
        # --- ZIP-LEVEL METRICS ---
        f.write("=== ZIP-LEVEL METRICS ===\n")
        f.write("(one line per ZIP)\n\n")
        for z in zip_metrics:
            line = (
                f"ZIP {z['zip_code']}: "
                f"stations={z['station_count']}, "
                f"pop={z['population_total']}, "
                f"chargers_per_10k={z['chargers_per_10k']:.4f}, "
                f"median_income={z['median_household_income']}, "
                f"pct_white={z['pct_white']}, "
                f"pct_black={z['pct_black']}, "
                f"majority_race_group={z['majority_race_group']}, "
                f"avg_us_aqi={z['avg_us_aqi']}, "
                f"avg_pm25={z['avg_pm25']}"
            )
            f.write(line + "\n")

        f.write("\n\n=== INCOME GROUP STATS ===\n\n")
        for g in income_stats:
            line = (
                f"group={g['income_group']}, "
                f"zips={g['zip_count']}, "
                f"avg_median_income={g['avg_median_income']}, "
                f"avg_chargers_per_10k={g['avg_chargers_per_10k']}, "
                f"avg_us_aqi={g['avg_us_aqi']}, "
                f"avg_pm25={g['avg_pm25']}"
            )
            f.write(line + "\n")

        f.write("\n\n=== RACE GROUP STATS ===\n\n")
        for g in race_stats:
            line = (
                f"race_group={g['race_group']}, "
                f"zips={g['zip_count']}, "
                f"avg_median_income={g['avg_median_income']}, "
                f"avg_chargers_per_10k={g['avg_chargers_per_10k']}, "
                f"avg_us_aqi={g['avg_us_aqi']}, "
                f"avg_pm25={g['avg_pm25']}"
            )
            f.write(line + "\n")

        f.write("\n\n=== NEIGHBORHOOD METRICS ===\n\n")
        for n in neighborhood_stats:
            line = (
                f"neighborhood={n['neighborhood_name']}, "
                f"stations={n['station_count']}, "
                f"population_total={n['population_total']}, "
                f"chargers_per_10k={n['chargers_per_10k']}, "
                f"avg_median_income={n['avg_median_income']}, "
                f"avg_us_aqi={n['avg_us_aqi']}, "
                f"avg_pm25={n['avg_pm25']}"
            )
            f.write(line + "\n")

    conn.close()
    print(f"Wrote calculated data to: {out_full}")

# =========================
# Quick manual test
# =========================

if __name__ == "__main__":
    cur, conn = set_up_database()

    zip_metrics = calculate_zip_metrics(cur)
    print("ZIP metrics example (first 3 rows):")
    for row in zip_metrics[:3]:
        print(row)

    income_stats = calculate_income_group_stats(zip_metrics)
    print("\nIncome group stats:")
    for row in income_stats:
        print(row)

    race_stats = calculate_race_group_stats(zip_metrics)
    print("\nRace group stats:")
    for row in race_stats:
        print(row)

    neighborhood_stats = calculate_neighborhood_metrics(cur)
    neighborhoods_with_chargers = [
        n for n in neighborhood_stats
        if n["station_count"] > 0
    ]

    print("\nNeighborhoods with at least 1 station (up to 5):")
    for row in neighborhoods_with_chargers[:5]:
        print(row)

    conn.close()

    write_calculated_data_to_file()

