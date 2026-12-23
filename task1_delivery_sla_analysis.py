"""
Task 1: Marketplace Delivery Performance Analysis
--------------------------------------------------
Question: For orders delivered in May 2026, what is the on-time delivery
rate by courier?

Run:
    python task1_delivery_sla_analysis.py

Outputs (written to ./outputs):
    courier_summary.csv         - final courier-level summary dataframe
    cleaned_orders.csv          - deduplicated, normalised orders + eligibility flags
    excluded_orders.csv         - orders left out of the metric with reasons
    data_cleaning_funnel.csv    - row counts at each cleaning step
    charts/chart1_*.png         - on-time rate by courier
    charts/chart2_*.png         - actual vs promised transit days by order
    charts/chart3_*.png         - eligible orders: on-time vs late counts by courier
    charts/chart4_*.png         - cleaning funnel
    charts/dashboard_all_charts.png - all four charts in one dashboard
"""

from __future__ import annotations

import os
from pathlib import Path

import matplotlib

# Show chart window when run normally. Set SHOW_CHARTS=0 for headless runs.
SHOW_CHARTS = os.environ.get("SHOW_CHARTS", "1").strip().lower() not in {"0", "false", "no"}
if not SHOW_CHARTS:
    matplotlib.use("Agg")

import matplotlib.pyplot as plt
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent
RAW_PATH = BASE_DIR / "data" / "task1_marketplace_delivery_sla_raw.csv"
OUT_DIR = BASE_DIR / "outputs"
CHART_DIR = OUT_DIR / "charts"

DATE_FORMAT = "%d-%m-%y"
REPORT_MONTH = pd.Period("2026-05", freq="M")

# Canonical courier names: normalised key -> display name
COURIER_MAP = {
    "shipquick": "ShipQuick",
    "fastbee": "FastBee",
    "bluedart": "Blue Dart",
    "blue dart": "Blue Dart",
}

CITY_MAP = {
    "bangalore": "Bengaluru",
    "bengaluru": "Bengaluru",
}

# Colour palette used across charts
COLOR_ON_TIME = "#2E8B57"
COLOR_LATE = "#D64545"
COLOR_NEUTRAL = "#4C6EF5"
COLOR_MUTED = "#9AA5B1"
COLOR_TEXT = "#1F2933"
COLOR_GRID = "#E4E7EB"


# ---------------------------------------------------------------------------
# Loading & cleaning
# ---------------------------------------------------------------------------
def load_raw(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    df.columns = [c.strip() for c in df.columns]
    return df


def clean_courier_key(value: str) -> str:
    return " ".join(value.strip().lower().split())


def build_cleaning_funnel(raw: pd.DataFrame) -> list[dict]:
    """Return the row counts at each stage of the cleaning pipeline."""
    funnel = [{"step": "Raw rows loaded", "rows_remaining": len(raw)}]

    deduped_exact = raw.drop_duplicates(subset=[c for c in raw.columns if c != "raw_row_number"])
    funnel.append(
        {
            "step": "Removed exact duplicate rows",
            "rows_remaining": len(deduped_exact),
            "rows_removed": len(raw) - len(deduped_exact),
        }
    )
    return funnel


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CHART_DIR.mkdir(parents=True, exist_ok=True)

    raw = load_raw(RAW_PATH)
    raw.insert(0, "raw_row_number", range(2, len(raw) + 2))  # Excel-style line no.

    # ------------------------------------------------------------------
    # 1. Cleaning funnel + dedupe
    # ------------------------------------------------------------------
    funnel = build_cleaning_funnel(raw)

    # 1a. Exact duplicate rows (e.g. O1006 appears twice, identical)
    df = raw.drop_duplicates(subset=[c for c in raw.columns if c != "raw_row_number"]).copy()
    dup_exact_rows = len(raw) - len(df)

    # 1b. Parse dates
    date_cols = ["order_date", "shipped_at", "delivered_at", "updated_at"]
    for col in date_cols:
        df[col + "_parsed"] = pd.to_datetime(
            df[col].str.strip(), format=DATE_FORMAT, errors="coerce"
        )

    # 1c. Normalise flags & categorical text
    df["is_test_order_norm"] = df["is_test_order"].str.strip().str.lower()
    df["is_test_order_norm"] = df["is_test_order_norm"].map({"yes": True, "no": False})

    df["courier_key"] = df["courier"].map(clean_courier_key)
    df["courier"] = df["courier_key"].map(COURIER_MAP)
    unknown_couriers = sorted(set(df.loc[df["courier"].isna(), "courier_key"]))
    if unknown_couriers:
        raise ValueError(f"Unmapped courier names: {unknown_couriers}")

    df["city"] = (
        df["city"].str.strip().str.lower().map(CITY_MAP).fillna(df["city"].str.strip().str.title())
    )
    df["payment_status"] = df["payment_status"].str.strip().str.title()
    df["order_status"] = df["order_status"].str.strip().str.title()

    df["promised_days"] = pd.to_numeric(df["promised_days"], errors="coerce")
    df["order_value"] = pd.to_numeric(df["order_value"], errors="coerce")

    # 1d. One row per order: keep the most recently updated version.
    #     O1002 has two versions (updated 07-05 vs 08-05); keep 08-05.
    before = len(df)
    df = df.sort_values(["order_id", "updated_at_parsed"]).drop_duplicates(
        subset="order_id", keep="last"
    )
    dup_conflicting_rows = before - len(df)
    df = df.sort_values("order_id").reset_index(drop=True)

    funnel.append(
        {
            "step": "De-duplicated to one latest row per order",
            "rows_remaining": len(df),
            "rows_removed": dup_conflicting_rows,
        }
    )

    # ------------------------------------------------------------------
    # 2. Eligibility & metric
    # ------------------------------------------------------------------
    df["actual_transit_days"] = (
        df["delivered_at_parsed"] - df["shipped_at_parsed"]
    ).dt.days.astype("Int64")

    df["exclusion_reason"] = ""

    def exclude(mask: pd.Series, reason: str) -> None:
        rows = mask & (df["exclusion_reason"] == "")
        df.loc[rows, "exclusion_reason"] = reason

    exclude(df["is_test_order_norm"] == True, "Test / internal order")  # noqa: E712
    exclude(
        (df["order_status"] != "Delivered") | df["delivered_at_parsed"].isna(),
        "Not delivered (cancelled / missing delivered_at)",
    )
    exclude(
        df["delivered_at_parsed"].notna()
        & (df["delivered_at_parsed"].dt.to_period("M") != REPORT_MONTH),
        "Delivered outside May 2026 (not in scope)",
    )
    exclude(
        (df["promised_days"].isna()) | (df["promised_days"] <= 0),
        "Invalid promised_days (<= 0 or missing)",
    )
    exclude(
        df["actual_transit_days"].isna() | (df["actual_transit_days"] < 0),
        "Invalid shipped/delivered dates",
    )

    df["eligible"] = df["exclusion_reason"] == ""
    df["delivery_status"] = ""
    elig_mask = df["eligible"]
    df.loc[elig_mask & (df["actual_transit_days"] <= df["promised_days"]), "delivery_status"] = "On Time"
    df.loc[elig_mask & (df["actual_transit_days"] > df["promised_days"]), "delivery_status"] = "Late"

    eligible = df[df["eligible"]].copy()

    # ------------------------------------------------------------------
    # 3. Courier-level summary
    # ------------------------------------------------------------------
    summary = (
        eligible.groupby("courier", as_index=False)
        .agg(
            eligible_orders=("order_id", "count"),
            on_time_orders=("delivery_status", lambda s: int((s == "On Time").sum())),
        )
    )
    summary["on_time_rate"] = (summary["on_time_orders"] / summary["eligible_orders"]).round(2)
    summary = summary.sort_values(
        ["on_time_rate", "eligible_orders", "courier"], ascending=[False, False, True]
    ).reset_index(drop=True)

    # Funnel continuation (order-level exclusions)
    funnel.append(
        {
            "step": "Removed test orders (is_test_order = Yes)",
            "rows_remaining": int((~df["is_test_order_norm"]).sum()),
            "rows_removed": int((df["is_test_order_norm"] == True).sum()),  # noqa: E712
        }
    )
    funnel.append(
        {
            "step": "Removed non-delivered orders",
            "rows_remaining": int(
                ((df["is_test_order_norm"] != True) & (df["delivered_at_parsed"].notna())).sum()  # noqa: E712
            ),
            "rows_removed": int(
                df["exclusion_reason"].eq("Not delivered (cancelled / missing delivered_at)").sum()
            ),
        }
    )
    funnel.append(
        {
            "step": "Kept deliveries in May 2026",
            "rows_remaining": int(
                (
                    (df["exclusion_reason"] == "")
                    | df["exclusion_reason"].str.contains("Invalid promised_days|Invalid shipped")
                ).sum()
            ),
            "rows_removed": int(
                df["exclusion_reason"].str.contains("Delivered outside May 2026").sum()
            ),
        }
    )
    funnel.append(
        {
            "step": "Removed invalid promised_days",
            "rows_remaining": len(eligible),
            "rows_removed": int(
                df["exclusion_reason"].str.contains("Invalid promised_days").sum()
            ),
        }
    )
    funnel_df = pd.DataFrame(funnel)

    # ------------------------------------------------------------------
    # 4. Save CSV outputs
    # ------------------------------------------------------------------
    export_cols = [
        "order_id",
        "customer_id",
        "order_date_parsed",
        "shipped_at_parsed",
        "delivered_at_parsed",
        "updated_at_parsed",
        "city",
        "courier",
        "payment_status",
        "order_status",
        "promised_days",
        "order_value",
        "is_test_order",
        "actual_transit_days",
        "delivery_status",
        "eligible",
        "exclusion_reason",
    ]
    df[export_cols].to_csv(OUT_DIR / "cleaned_orders.csv", index=False)
    df.loc[~df["eligible"], export_cols].to_csv(OUT_DIR / "excluded_orders.csv", index=False)
    summary.to_csv(OUT_DIR / "courier_summary.csv", index=False)
    funnel_df.to_csv(OUT_DIR / "data_cleaning_funnel.csv", index=False)

    # ------------------------------------------------------------------
    # 5. Console output (dataframe-style results)
    # ------------------------------------------------------------------
    pd.set_option("display.width", 120)
    print("\n=== Raw data quality audit ===")
    print(f"Raw rows: {len(raw)}")
    print(f"Exact duplicate rows removed: {dup_exact_rows}")
    print(f"Duplicate order_id versions removed (kept latest updated_at): {dup_conflicting_rows}")
    print("Unique orders after dedupe:", len(df))
    print("\nExcluded orders:")
    print(
        df.loc[~df["eligible"], ["order_id", "courier", "exclusion_reason"]].to_string(index=False)
    )
    print("\nEligible orders:")
    print(
        eligible[
            [
                "order_id",
                "courier",
                "shipped_at_parsed",
                "delivered_at_parsed",
                "promised_days",
                "actual_transit_days",
                "delivery_status",
            ]
        ]
        .rename(
            columns={
                "shipped_at_parsed": "shipped_at",
                "delivered_at_parsed": "delivered_at",
            }
        )
        .to_string(index=False)
    )
    print("\n=== Courier-level summary (May 2026 delivered orders) ===")
    print(summary.to_string(index=False))

    # ------------------------------------------------------------------
    # 6. Charts
    # ------------------------------------------------------------------
    setup_plot_style()
    overall_on_time = int(summary["on_time_orders"].sum())
    overall_eligible = int(summary["eligible_orders"].sum())
    overall_rate = overall_on_time / overall_eligible if overall_eligible else float("nan")

    plot_on_time_rate(summary)
    plot_actual_vs_promised(eligible)
    plot_volume_status(summary)
    plot_cleaning_funnel(funnel_df)
    dashboard = plot_dashboard()

    print(f"\nOverall May 2026 on-time rate: {overall_on_time}/{overall_eligible} = {overall_rate:.0%}")
    print(f"\nOutputs written to: {OUT_DIR}")
    print("Charts written to:", CHART_DIR)
    print("Dashboard saved to:", CHART_DIR / "dashboard_all_charts.png")

    if SHOW_CHARTS and matplotlib.get_backend().lower() not in {"agg", "pdf", "svg", "ps"}:
        print("\nOpening chart dashboard window... (close the window to finish)")
        plt.show()
    else:
        plt.close(dashboard)


# ---------------------------------------------------------------------------
# Plot helpers
# ---------------------------------------------------------------------------
def setup_plot_style() -> None:
    plt.rcParams.update(
        {
            "figure.dpi": 150,
            "savefig.dpi": 150,
            "font.family": "DejaVu Sans",
            "font.size": 10,
            "axes.titlesize": 14,
            "axes.titleweight": "bold",
            "axes.labelsize": 11,
            "axes.edgecolor": "#CBD2D9",
            "axes.labelcolor": COLOR_TEXT,
            "text.color": COLOR_TEXT,
            "xtick.color": "#52606D",
            "ytick.color": "#52606D",
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
        }
    )


def style_axes(ax: plt.Axes, grid_axis: str = "y") -> None:
    ax.grid(axis=grid_axis, color=COLOR_GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    ax.tick_params(length=0)


def plot_on_time_rate(summary: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(8, 4.8))
    colors = [
        COLOR_ON_TIME if r >= 1 else (COLOR_LATE if r <= 0.5 else "#F0A202")
        for r in summary["on_time_rate"]
    ]
    bars = ax.bar(
        summary["courier"],
        summary["on_time_rate"] * 100,
        color=colors,
        width=0.55,
        edgecolor="white",
    )
    for bar, (_, row) in zip(bars, summary.iterrows()):
        ax.text(
            bar.get_x() + bar.get_width() / 2,
            bar.get_height() + 3,
            f"{row['on_time_rate'] * 100:.0f}%\n({row['on_time_orders']}/{row['eligible_orders']})",
            ha="center",
            va="bottom",
            fontsize=10,
            fontweight="bold",
            color=COLOR_TEXT,
        )
    ax.set_ylim(0, 120)
    ax.set_yticks([0, 25, 50, 75, 100])
    ax.set_ylabel("On-time rate (%)")
    ax.set_title("On-time delivery rate by courier — May 2026", pad=32)
    ax.text(
        0,
        1.02,
        "Orders delivered in May 2026; excludes test, cancelled, out-of-month and invalid-SLA records.",
        transform=ax.transAxes,
        fontsize=9,
        color="#52606D",
    )
    style_axes(ax)
    fig.tight_layout()
    fig.savefig(CHART_DIR / "chart1_on_time_rate_by_courier.png", bbox_inches="tight")
    plt.close(fig)


def plot_actual_vs_promised(eligible: pd.DataFrame) -> None:
    ordered = eligible.sort_values(["courier", "order_id"]).reset_index(drop=True)
    labels = [f"{r.order_id}  ({r.courier})" for r in ordered.itertuples()]

    fig, ax = plt.subplots(figsize=(8.5, 4.8))
    y = list(range(len(ordered)))
    actual_colors = [
        COLOR_ON_TIME if s == "On Time" else COLOR_LATE for s in ordered["delivery_status"]
    ]
    ax.barh(
        y,
        ordered["actual_transit_days"],
        height=0.5,
        color=actual_colors,
        alpha=0.9,
        label="Actual transit days",
    )
    ax.scatter(
        ordered["promised_days"],
        y,
        marker="D",
        s=70,
        color="#1F2933",
        zorder=5,
        label="Promised days",
    )
    for i, row in ordered.iterrows():
        gap = row["actual_transit_days"] - row["promised_days"]
        status = "On time" if row["delivery_status"] == "On Time" else f"Late by {gap}d"
        x_pos = max(row["actual_transit_days"], row["promised_days"]) + 0.15
        ax.text(
            x_pos,
            i,
            f"{row['actual_transit_days']}d vs {row['promised_days']}d — {status}",
            va="center",
            fontsize=9,
            color=COLOR_TEXT,
        )
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.invert_yaxis()
    max_x = max(ordered["actual_transit_days"].max(), ordered["promised_days"].max())
    ax.set_xlim(0, max_x + 4.5)
    ax.set_xlabel("Days")
    ax.set_title("Actual vs promised transit days by eligible order")
    ax.legend(loc="lower right", frameon=False, fontsize=9)
    ax.set_xticks(range(0, int(max_x) + 2))
    style_axes(ax, grid_axis="x")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "chart2_actual_vs_promised_by_order.png", bbox_inches="tight")
    plt.close(fig)


def plot_volume_status(summary: pd.DataFrame) -> None:
    data = summary.sort_values("eligible_orders", ascending=True).reset_index(drop=True)
    late = data["eligible_orders"] - data["on_time_orders"]

    fig, ax = plt.subplots(figsize=(8, 4.4))
    y = range(len(data))
    ax.barh(y, data["on_time_orders"], color=COLOR_ON_TIME, height=0.5, label="On Time")
    ax.barh(
        y,
        late,
        left=data["on_time_orders"],
        color=COLOR_LATE,
        height=0.5,
        label="Late",
    )
    for i, row in data.iterrows():
        late_n = row["eligible_orders"] - row["on_time_orders"]
        ax.text(
            row["on_time_orders"] / 2 if row["on_time_orders"] else 0,
            i,
            f"{row['on_time_orders']} on time",
            va="center",
            ha="center",
            color="white",
            fontsize=9,
            fontweight="bold",
        )
        if late_n:
            ax.text(
                row["on_time_orders"] + late_n / 2,
                i,
                f"{late_n} late",
                va="center",
                ha="center",
                color="white",
                fontsize=9,
                fontweight="bold",
            )
    ax.set_yticks(list(y))
    ax.set_yticklabels(data["courier"])
    ax.set_xlabel("Eligible orders")
    ax.set_title("Eligible order volume: on-time vs late by courier (May 2026)")
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    ax.legend(loc="lower right", frameon=False, fontsize=9)
    style_axes(ax, grid_axis="x")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "chart3_volume_on_time_vs_late.png", bbox_inches="tight")
    plt.close(fig)


def plot_cleaning_funnel(funnel: pd.DataFrame) -> None:
    fig, ax = plt.subplots(figsize=(9, 4.8))
    y = list(range(len(funnel)))[::-1]  # first step at top
    colors = [COLOR_NEUTRAL] * (len(funnel) - 1) + [COLOR_ON_TIME]
    bars = ax.barh(y, funnel["rows_remaining"], color=colors, height=0.6)
    for bar, (_, row) in zip(bars, funnel.iterrows()):
        ax.text(
            bar.get_width() + 0.12,
            bar.get_y() + bar.get_height() / 2,
            f"{int(row['rows_remaining'])} rows",
            va="center",
            fontsize=9,
            fontweight="bold",
        )
    ax.set_yticks(y)
    ax.set_yticklabels(funnel["step"])
    ax.set_xlim(0, funnel["rows_remaining"].max() + 2.5)
    ax.set_xlabel("Rows remaining")
    ax.set_title("From raw file to eligible orders: cleaning funnel")
    style_axes(ax, grid_axis="x")
    fig.tight_layout()
    fig.savefig(CHART_DIR / "chart4_cleaning_funnel.png", bbox_inches="tight")
    plt.close(fig)


def plot_dashboard() -> plt.Figure:
    """Combine all four saved charts into one dashboard window and PNG."""
    charts = [
        ("chart1_on_time_rate_by_courier.png", "1. On-time delivery rate by courier"),
        ("chart2_actual_vs_promised_by_order.png", "2. Actual vs promised transit days"),
        ("chart3_volume_on_time_vs_late.png", "3. Eligible order volume: on time vs late"),
        ("chart4_cleaning_funnel.png", "4. Cleaning funnel: raw rows to eligible orders"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(16, 10.5))
    for ax, (filename, title) in zip(axes.flat, charts):
        ax.imshow(plt.imread(CHART_DIR / filename))
        ax.axis("off")
        ax.set_title(title, fontsize=12, fontweight="bold", pad=8)
    fig.suptitle(
        "Task 1 Dashboard — Marketplace Delivery SLA (May 2026)",
        fontsize=17,
        fontweight="bold",
        y=0.99,
    )
    fig.tight_layout(rect=(0, 0, 1, 0.96))
    fig.savefig(CHART_DIR / "dashboard_all_charts.png", dpi=150, bbox_inches="tight")
    return fig


if __name__ == "__main__":
    main()
