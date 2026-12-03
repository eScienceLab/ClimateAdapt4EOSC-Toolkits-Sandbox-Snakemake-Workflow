from pathlib import Path
import pandas as pd
import plotly.graph_objects as go


def main():
    root_dir = Path(snakemake.params.root_dir)
    selected_scenarios = list(snakemake.config.get("selected_scenarios", []))

    if not selected_scenarios:
        raise ValueError("No scenarios selected. Check selected_scenarios in config.")

    in_csv_paths = {
        scenario: root_dir / scenario / "annual_timeseries_spatial_mean.csv"
        for scenario in selected_scenarios
    }

    for scenario, csv_path in in_csv_paths.items():
        if not csv_path.exists():
            raise FileNotFoundError(
                f"CSV not found: {csv_path}. "
                f"Generate the annual timeseries CSV for {scenario} first."
            )

    out_all_txt = Path(snakemake.output.all_txt)
    out_dir = out_all_txt.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    dfs = {
        scenario: pd.read_csv(csv_path) for scenario, csv_path in in_csv_paths.items()
    }

    for scenario, df in dfs.items():
        if "year" not in df.columns:
            raise ValueError(f"CSV for {scenario} must contain a 'year' column.")

        df["year"] = pd.to_numeric(df["year"], errors="raise")
        dfs[scenario] = df.sort_values("year").reset_index(drop=True)

    vars_sets = [set(df.columns) - {"year"} for df in dfs.values()]
    vars_cols = sorted(set.intersection(*vars_sets))

    if not vars_cols:
        raise ValueError("No common variables found across the selected scenarios.")

    print("Selected scenarios:", list(dfs.keys()))
    for scenario, df in dfs.items():
        print(
            f"{scenario} years: {df['year'].min()} -> {df['year'].max()} | count: {len(df)}"
        )

    print("Common variables:", vars_cols)

    combined = None

    for scenario, df in dfs.items():
        suffix = scenario.replace(".", "").replace("-", "_")
        df_scenario = df[["year"] + vars_cols].copy()
        df_scenario = df_scenario.rename(
            columns={
                "year": "Year",
                **{col: f"{col}_{suffix}" for col in vars_cols},
            }
        )

        combined = (
            df_scenario
            if combined is None
            else pd.merge(combined, df_scenario, on="Year", how="outer")
        )

    combined = combined.sort_values("Year").reset_index(drop=True)
    combined.to_csv(out_all_txt, sep="\t", index=False)
    print("Saved combined TXT:", out_all_txt)

    scenario_colours = {
        "rcp_4.5": "blue",
        "rcp_8.5": "red",
    }

    for col in vars_cols:
        fig = go.Figure()

        for scenario, df in dfs.items():
            y = df[col].to_numpy()
            nan_count = pd.isna(y).sum()
            print(f"{col} | {scenario} | missing values: {nan_count}")

            fig.add_trace(
                go.Bar(
                    x=df["year"],
                    y=y,
                    name=scenario,
                    marker_color=scenario_colours.get(scenario),
                )
            )

        fig.update_layout(
            title={
                "text": f"Annual spatial-mean time series<br>{col}",
                "x": 0.5,
                "xanchor": "center",
            },
            xaxis_title="Year",
            yaxis_title=col,
            legend=dict(orientation="h", x=0, y=1.12),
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
            text="Source: annual spatial mean from cropped NetCDFs",
        )

        safe = "".join(
            ch if ch.isalnum() or ch in ("_", "-", ".") else "_" for ch in col
        )

        variable_frames = []

        for scenario, df in dfs.items():
            suffix = scenario.replace(".", "").replace("-", "_")
            frame = df[["year", col]].rename(
                columns={
                    "year": "Year",
                    col: f"{col}_{suffix}",
                }
            )
            variable_frames.append(frame)

        df_single = variable_frames[0]
        for frame in variable_frames[1:]:
            df_single = pd.merge(df_single, frame, on="Year", how="outer")

        df_single = df_single.sort_values("Year").reset_index(drop=True)
        out_txt = out_dir / f"{safe}_selected_scenarios.txt"
        df_single.to_csv(out_txt, sep="\t", index=False)

        out_png = out_dir / f"{safe}_selected_scenarios.png"
        try:
            fig.write_image(str(out_png), scale=2)
            print("Saved:", out_png.name, "|", out_txt.name)
        except (ValueError, ImportError) as exc:
            print(f"PNG export failed ({exc}). TXT saved: {out_txt.name}")

    print("\nDone.")
    print("Outputs saved in:", out_dir)


if __name__ == "__main__":
    main()
