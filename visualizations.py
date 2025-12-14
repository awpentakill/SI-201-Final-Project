"""
visualizations.py

Use Matplotlib to create four meaningful visualizations from the
calculated EV inequality data.

Assumes you have Calculations.py in the same folder with:

    - set_up_database
    - calculate_zip_metrics
    - calculate_income_group_stats
    - calculate_race_group_stats
    - calculate_neighborhood_metrics
"""

import matplotlib.pyplot as plt
import numpy as np


from Calculations import (
    set_up_database,
    calculate_zip_metrics,
    calculate_income_group_stats,
    calculate_race_group_stats,
    calculate_neighborhood_metrics,
)


# =========================
# PLOT 1: Chargers per 10k by income group
# =========================

def plot_chargers_by_income_group(income_stats):
    """
    Bar chart:
        x-axis: income_group (Q1 ... Q4)
        y-axis: avg_chargers_per_10k
    """
    # Filter out any groups with no chargers data
    groups = [
        g for g in income_stats
        if g["avg_chargers_per_10k"] is not None
    ]

    labels = [g["income_group"] for g in groups]
    values = [g["avg_chargers_per_10k"] for g in groups]

    plt.figure()
    plt.bar(labels, values)
    plt.title("Average Chargers per 10,000 People by Income Group")
    plt.xlabel("Income Group (Quartiles)")
    plt.ylabel("Average Chargers per 10,000 People")
    plt.xticks(rotation=20)
    plt.tight_layout()
    plt.show()


# =========================
# PLOT 2: Chargers per 10k by majority race group
# =========================

def plot_chargers_by_race_group(race_stats):
    """
    Bar chart:
        x-axis: race_group
        y-axis: avg_chargers_per_10k
    """
    groups = [
        g for g in race_stats
        if g["avg_chargers_per_10k"] is not None
    ]

    labels = [g["race_group"] for g in groups]
    values = [g["avg_chargers_per_10k"] for g in groups]

    plt.figure()
    plt.bar(labels, values)
    plt.title("Average Chargers per 10,000 People by Majority Race Group")
    plt.xlabel("Majority Race Group in ZIP")
    plt.ylabel("Average Chargers per 10,000 People")
    plt.xticks(rotation=15)
    plt.tight_layout()
    plt.show()


# =========================
# PLOT 3: ZIP-level scatter – income vs chargers per 10k
# =========================

def plot_zip_income_vs_chargers(zip_metrics):
    """
    Scatter plot:
        x-axis: median_household_income
        y-axis: chargers_per_10k
    Only for ZIPs that have chargers (>0).
    Adds a best-fit linear regression line and shows
    the regression equation + R^2 on the plot.
    """
    xs = []
    ys = []

    for z in zip_metrics:
        income = z["median_household_income"]
        chargers = z["chargers_per_10k"]
        stations = z["station_count"]

        # Only keep ZIPs that actually have chargers and valid income
        if (
            income is not None and income > 0 and
            chargers is not None and chargers > 0 and
            stations is not None and stations > 0
        ):
            xs.append(income)
            ys.append(chargers)

    if not xs:
        print("No ZIPs with both income and chargers to plot.")
        return

    xs_arr = np.array(xs, dtype=float)
    ys_arr = np.array(ys, dtype=float)

    fig, ax = plt.subplots()
    ax.scatter(xs_arr, ys_arr, s=20)

    title = "ZIPs with Chargers: Income vs Chargers per 10,000"

    if len(xs_arr) >= 2:
        # Fit y = m*x + b using least squares
        m, b = np.polyfit(xs_arr, ys_arr, 1)

        # Build line endpoints
        x_min, x_max = xs_arr.min(), xs_arr.max()
        x_line = np.array([x_min, x_max])
        y_line = m * x_line + b

        # Plot regression line
        ax.plot(x_line, y_line)

        # Compute R^2
        y_pred = m * xs_arr + b
        ss_res = np.sum((ys_arr - y_pred) ** 2)
        ss_tot = np.sum((ys_arr - ys_arr.mean()) ** 2)
        r2 = 1 - ss_res / ss_tot if ss_tot > 0 else float("nan")

        # Put regression metrics on the plot (top-left in axes coords)
        eq_text = (
            f"y = {m:.3e} x + {b:.3f}\n"
            f"R² = {r2:.3f}"
        )
        ax.text(
            0.05, 0.95,
            eq_text,
            transform=ax.transAxes,
            va="top"
        )

        title += "\n(with Best-Fit Line)"
    else:
        print("Not enough points for regression line (need at least 2).")

    ax.set_title(title)
    ax.set_xlabel("Median Household Income (USD)")
    ax.set_ylabel("Chargers per 10,000 People")
    fig.tight_layout()
    plt.show()



# =========================
# PLOT 4: Top 10 neighborhoods by chargers per 10k
# =========================

def plot_top_neighborhoods_by_chargers(neighborhood_stats, top_n=10):
    """
    Bar chart:
        x-axis: neighborhood (top N with highest chargers_per_10k)
        y-axis: chargers_per_10k
    Only includes neighborhoods with at least 1 station and a
    non-null chargers_per_10k.
    """
    # Filter to neighborhoods that actually have stations and valid metric
    valid = [
        n for n in neighborhood_stats
        if n["station_count"] is not None
        and n["station_count"] > 0
        and n["chargers_per_10k"] is not None
    ]

    # Sort descending by chargers_per_10k
    valid.sort(key=lambda n: n["chargers_per_10k"], reverse=True)

    top = valid[:top_n]

    labels = [n["neighborhood_name"] for n in top]
    values = [n["chargers_per_10k"] for n in top]

    plt.figure(figsize=(10, 5))
    plt.bar(labels, values)
    plt.title(f"Top {len(top)} Neighborhoods by Chargers per 10,000 People")
    plt.xlabel("Neighborhood")
    plt.ylabel("Chargers per 10,000 People")
    plt.xticks(rotation=45, ha="right")
    plt.tight_layout()
    plt.show()


# =========================
# MAIN: run all four plots
# =========================

def main():
    # Connect to DB and compute metrics once
    cur, conn = set_up_database()

    zip_metrics = calculate_zip_metrics(cur)
    income_stats = calculate_income_group_stats(zip_metrics)
    race_stats = calculate_race_group_stats(zip_metrics)
    neighborhood_stats = calculate_neighborhood_metrics(cur)

    # 1) Chargers per 10k by income group
    plot_chargers_by_income_group(income_stats)

    # 2) Chargers per 10k by majority race group
    plot_chargers_by_race_group(race_stats)

    # 3) ZIP-level scatter: income vs chargers per 10k
    plot_zip_income_vs_chargers(zip_metrics)

    # 4) Top 10 neighborhoods by chargers per 10k
    plot_top_neighborhoods_by_chargers(neighborhood_stats, top_n=10)

    conn.close()


if __name__ == "__main__":
    main()
