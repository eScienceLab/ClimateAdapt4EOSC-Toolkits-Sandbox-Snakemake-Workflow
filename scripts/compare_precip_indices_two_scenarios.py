from pathlib import Path
import pandas as pd
import numpy as np
import plotly.graph_objects as go


def main() -> None:
    out_root = Path("output_final_merged")

    base_dir_45 = out_root / "rcp_4.5" / "precip_indices"
    base_dir_85 = out_root / "rcp_8.5" / "precip_indices"

    in_csv_45 = base_dir_45 / "annual_precip_indices_spatial_mean.csv"
    in_csv_85 = base_dir_85 / "annual_precip_indices_spatial_mean.csv"

    if not in_csv_45.exists():
        raise FileNotFoundError(
            f"Missing {in_csv_45}. Run the precipitation indices rule for rcp_4.5 first."
        )

    if not in_csv_85.exists():
        raise FileNotFoundError(
            f"Missing {in_csv_85}. Run the precipitation indices rule for rcp_8.5 first."
        )

    out_dir = out_root / "timeseries_plots_precip_indices_two_scenarios_bars"
    out_dir.mkdir(parents=True, exist_ok=True)

    df45 = pd.read_csv(in_csv_45)
    df85 = pd.read_csv(in_csv_85)

    if "year" in df45.columns:
        df45 = df45.rename(columns={"year": "Year"})
    elif "Year" not in df45.columns:
        raise ValueError("rcp_4.5 CSV must contain a 'Year' or 'year' column.")

    if "year" in df85.columns:
        df85 = df85.rename(columns={"year": "Year"})
    elif "Year" not in df85.columns:
        raise ValueError("rcp_8.5 CSV must contain a 'Year' or 'year' column.")

    df45 = df45.sort_values("Year").reset_index(drop=True)
    df85 = df85.sort_values("Year").reset_index(drop=True)

    years45 = df45["Year"].to_numpy()
    years85 = df85["Year"].to_numpy()

    exclude_cols = ["Year", "Period"]
    vars45 = [c for c in df45.columns if c not in exclude_cols]
    vars85 = [c for c in df85.columns if c not in exclude_cols]

    vars_cols = sorted(list(set(vars45).intersection(set(vars85))))

    if len(vars_cols) == 0:
        raise ValueError("No common variables found between the two CSV files.")

    print(
        "Historical + RCP 4.5 years:",
        years45[0],
        "->",
        years45[-1],
        "| count:",
        len(years45),
    )
    print(
        "Historical + RCP 8.5 years:",
        years85[0],
        "->",
        years85[-1],
        "| count:",
        len(years85),
    )
    print("Common variables found:", len(vars_cols))
    print("Variable names:", vars_cols)

    df45_all = df45.copy()
    df85_all = df85.copy()

    keep_cols_45 = ["Year"]
    if "Period" in df45_all.columns:
        keep_cols_45.append("Period")

    df45_all = df45_all[keep_cols_45 + vars_cols]
    df85_all = df85_all[["Year"] + vars_cols]

    df45_all = df45_all.rename(columns={c: f"{c}_historical_rcp45" for c in vars_cols})
    df85_all = df85_all.rename(columns={c: f"{c}_historical_rcp85" for c in vars_cols})

    df_all = pd.merge(df45_all, df85_all, on="Year", how="outer")
    df_all = df_all.sort_values("Year").reset_index(drop=True)

    out_all_txt = out_dir / "precip_indices_two_scenarios_all.txt"
    out_all_csv = out_dir / "precip_indices_two_scenarios_all.csv"

    df_all.to_csv(out_all_txt, sep="\t", index=False)
    df_all.to_csv(out_all_csv, index=False)

    print("Saved combined TXT:", out_all_txt.name)
    print("Saved combined CSV:", out_all_csv.name)

    for col in vars_cols:
        y45 = df45[col].to_numpy()
        y85 = df85[col].to_numpy()

        if np.issubdtype(y45.dtype, np.number):
            nan_count_45 = np.isnan(y45).sum()
        else:
            nan_count_45 = pd.isna(y45).sum()

        if np.issubdtype(y85.dtype, np.number):
            nan_count_85 = np.isnan(y85).sum()
        else:
            nan_count_85 = pd.isna(y85).sum()

        print(f"\n--- {col} ---")
        print("NaNs Historical + RCP 4.5:", nan_count_45)
        print("NaNs Historical + RCP 8.5:", nan_count_85)

        fig = go.Figure()

        fig.add_trace(
            go.Bar(
                x=years45,
                y=y45,
                name="Historical + RCP 4.5",
                marker_color="blue",
            )
        )

        fig.add_trace(
            go.Bar(
                x=years85,
                y=y85,
                name="Historical + RCP 8.5",
                marker_color="red",
            )
        )

        if col == "Rx5day":
            yaxis_label = "Rx5day (mm)"
        elif col == "R20mm":
            yaxis_label = "R20mm (days/year)"
        elif col == "CDD":
            yaxis_label = "CDD (days)"
        else:
            yaxis_label = col

        fig.update_layout(
            title={
                "text": f"Annual spatial-mean time series<br>{col}",
                "x": 0.5,
                "xanchor": "center",
            },
            xaxis_title="Year",
            yaxis_title=yaxis_label,
            legend=dict(
                orientation="h",
                x=0,
                y=1.12,
            ),
            barmode="group",
            width=1100,
            height=500,
        )

        fig.add_annotation(
            xref="paper",
            yref="paper",
            x=1.02,
            y=-0.2,
            showarrow=False,
            text="Source: annual spatial mean from precipitation indices",
        )

        safe = "".join(
            ch if ch.isalnum() or ch in ("_", "-", ".") else "_" for ch in col
        )

        df_single_45 = pd.DataFrame(
            {
                "Year": years45,
                f"{col}_historical_rcp45": y45,
            }
        )

        df_single_85 = pd.DataFrame(
            {
                "Year": years85,
                f"{col}_historical_rcp85": y85,
            }
        )

        if "Period" in df45.columns:
            df_single_45.insert(1, "Period", df45["Period"].to_numpy())

        df_single = pd.merge(df_single_45, df_single_85, on="Year", how="outer")
        df_single = df_single.sort_values("Year").reset_index(drop=True)

        out_txt = out_dir / f"{safe}_two_scenarios.txt"
        df_single.to_csv(out_txt, sep="\t", index=False)

        out_png = out_dir / f"{safe}_two_scenarios.png"
        fig.write_image(str(out_png), scale=2)

        print("Saved:", out_png.name, "|", out_txt.name)

    print("\nDone.")
    print("Outputs saved in:", out_dir)


if __name__ == "__main__":
    main()
