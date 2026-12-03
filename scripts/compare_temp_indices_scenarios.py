from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go


def standardize_year_column(df: pd.DataFrame, label: str) -> pd.DataFrame:
    if "year" in df.columns:
        df = df.rename(columns={"year": "Year"})
    elif "Year" not in df.columns:
        raise ValueError(f"CSV for {label} must contain a 'Year' or 'year' column.")
    return df.sort_values("Year").reset_index(drop=True)


def sanitize_filename(name: str) -> str:
    return "".join(
        ch if ch.isalnum() or ch in ("_", "-", ".") else "_" for ch in name
    )


def build_combined_table(
    df45: pd.DataFrame, df85: pd.DataFrame, vars_cols: list[str]
) -> pd.DataFrame:
    df45_all = df45.copy()
    df85_all = df85.copy()

    keep_cols_45 = ["Year"]
    if "Period" in df45_all.columns:
        keep_cols_45.append("Period")

    df45_all = df45_all[keep_cols_45 + vars_cols].rename(
        columns={c: f"{c}_historical_rcp45" for c in vars_cols}
    )
    df85_all = df85_all[["Year"] + vars_cols].rename(
        columns={c: f"{c}_historical_rcp85" for c in vars_cols}
    )

    df_all = pd.merge(df45_all, df85_all, on="Year", how="outer")
    return df_all.sort_values("Year").reset_index(drop=True)


def count_missing(values: np.ndarray) -> int:
    if np.issubdtype(values.dtype, np.number):
        return int(np.isnan(values).sum())
    return int(pd.isna(values).sum())


def save_index_bar_plot(
    col: str,
    years45: np.ndarray,
    y45: np.ndarray,
    years85: np.ndarray,
    y85: np.ndarray,
    color45: str,
    color85: str,
    out_png: Path,
) -> None:
    fig = go.Figure()

    fig.add_trace(
        go.Bar(
            x=years45,
            y=y45,
            name="Historical + RCP 4.5",
            marker_color=color45,
        )
    )

    fig.add_trace(
        go.Bar(
            x=years85,
            y=y85,
            name="Historical + RCP 8.5",
            marker_color=color85,
        )
    )

    fig.update_layout(
        title={
            "text": f"Annual spatial-mean time series<br>{col}",
            "x": 0.5,
            "xanchor": "center",
        },
        xaxis_title="Year",
        yaxis_title=f"{col} (days/year)",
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
        text="Source: annual spatial mean from TX/TN temperature indices",
    )

    fig.write_image(str(out_png), scale=2)


def main() -> None:
    cfg = snakemake.config
    out_dir = Path(snakemake.params.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    colors = cfg.get("scenario_colors", {"rcp_4.5": "blue", "rcp_8.5": "red"})
    color45 = str(colors.get("rcp_4.5", "blue"))
    color85 = str(colors.get("rcp_8.5", "red"))

    csv45_path = Path(snakemake.input.rcp45_csv)
    csv85_path = Path(snakemake.input.rcp85_csv)
    if not csv45_path.exists():
        raise FileNotFoundError(
            f"Missing CSV for rcp_4.5: {csv45_path}. "
            "Run the temperature-indices processing script first."
        )
    if not csv85_path.exists():
        raise FileNotFoundError(
            f"Missing CSV for rcp_8.5: {csv85_path}. "
            "Run the temperature-indices processing script first."
        )

    df45 = standardize_year_column(pd.read_csv(csv45_path), "rcp_4.5")
    df85 = standardize_year_column(pd.read_csv(csv85_path), "rcp_8.5")

    years45 = df45["Year"].to_numpy()
    years85 = df85["Year"].to_numpy()

    exclude_cols = ["Year", "Period"]
    vars45 = [c for c in df45.columns if c not in exclude_cols]
    vars85 = [c for c in df85.columns if c not in exclude_cols]
    vars_cols = sorted(list(set(vars45).intersection(set(vars85))))

    if len(vars_cols) == 0:
        raise ValueError("No common variables found between the two CSVs.")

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

    df_all = build_combined_table(df45, df85, vars_cols)
    out_all_txt = Path(snakemake.output.combined_txt)
    out_all_csv = Path(snakemake.output.combined_csv)

    df_all.to_csv(out_all_txt, sep="\t", index=False)
    df_all.to_csv(out_all_csv, index=False)

    print("Saved combined TXT:", out_all_txt.name)
    print("Saved combined CSV:", out_all_csv.name)

    for col in vars_cols:
        y45 = df45[col].to_numpy()
        y85 = df85[col].to_numpy()

        nan_count_45 = count_missing(y45)
        nan_count_85 = count_missing(y85)

        print(f"\n--- {col} ---")
        print("NaNs Historical + RCP 4.5:", nan_count_45)
        print("NaNs Historical + RCP 8.5:", nan_count_85)

        save_index_bar_plot(
            col=col,
            years45=years45,
            y45=y45,
            years85=years85,
            y85=y85,
            color45=color45,
            color85=color85,
            out_png=out_dir / f"{sanitize_filename(col)}_two_scenarios.png",
        )

        safe = sanitize_filename(col)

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

        df_single = (
            pd.merge(df_single_45, df_single_85, on="Year", how="outer")
            .sort_values("Year")
            .reset_index(drop=True)
        )

        out_txt = out_dir / f"{safe}_two_scenarios.txt"
        df_single.to_csv(out_txt, sep="\t", index=False)

        out_png = out_dir / f"{safe}_two_scenarios.png"
        print("Saved:", out_png.name, "|", out_txt.name)

    print("\nDone.")
    print("Outputs saved in:", out_dir)


if __name__ == "__main__":
    main()