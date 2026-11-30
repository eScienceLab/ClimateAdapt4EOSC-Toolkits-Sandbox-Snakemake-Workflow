from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go


def main():
    in_csv = Path(snakemake.input.csv)

    if not in_csv.exists():
        raise FileNotFoundError(
            f"❌ File not found: {in_csv}. "
            "Run the step that creates annual_timeseries_spatial_mean.csv first."
        )

    out_all_txt = Path(snakemake.output.all_txt)
    out_dir = out_all_txt.parent
    out_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(in_csv)

    if "year" not in df.columns:
        raise ValueError("❌ CSV must contain a 'year' column.")

    years = df["year"].to_numpy()
    vars_cols = [c for c in df.columns if c != "year"]

    if len(vars_cols) == 0:
        raise ValueError("❌ No variable columns found in CSV besides 'year'.")

    print("Years (min -> max):", years[0], "->", years[-1], "| count:", len(years))
    print("Variables found:", len(vars_cols))
    print("Variable names:", vars_cols)

    plot_kind = getattr(snakemake.params, "plot_kind", None)
    if plot_kind is None:
        plot_kind = snakemake.config.get("plot_kind", "bar")

    df_all = df.copy()
    df_all = df_all.rename(columns={"year": "Year"})
    df_all.to_csv(out_all_txt, sep="\t", index=False)
    print("Saved combined TXT:", out_all_txt.name)

    for col in vars_cols:
        y = df[col].to_numpy()

        if np.issubdtype(y.dtype, np.number):
            nan_count = np.isnan(y).sum()
        else:
            nan_count = pd.isna(y).sum()

        print(f"\n--- {col} ---")
        print("NaNs:", nan_count)

        fig = go.Figure()

        if plot_kind == "bar":
            fig.add_trace(
                go.Bar(
                    x=years,
                    y=y,
                    name=col,
                )
            )
        else:
            fig.add_trace(
                go.Scatter(
                    x=years,
                    y=y,
                    mode="lines+markers",
                    name=col,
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
            legend=dict(orientation="h", x=0, y=1),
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

        out_txt = out_dir / f"{safe}.txt"
        df_single = pd.DataFrame(
            {
                "Year": years,
                col: y,
            }
        )
        df_single.to_csv(out_txt, sep="\t", index=False)

        out_png = out_dir / f"{safe}.png"
        fig.write_image(str(out_png), scale=2)

        print("Saved:", out_png.name, "|", out_txt.name)

    print("\n🎉 Done.")
    print("Outputs saved in:", out_dir)


if __name__ == "__main__":
    main()
