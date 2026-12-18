import argparse
import json
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--in-csv-45", required=True, type=Path)
    parser.add_argument("--in-csv-85", required=True, type=Path)
    parser.add_argument("--out-dir", required=True, type=Path)
    parser.add_argument("--combined-stem", default="CDD_HUMIDEX_WBGT_two_scenarios_all")
    parser.add_argument("--indices", nargs="+", default=["CDD", "HUMIDEX", "WBGT"])
    parser.add_argument("--label-45", default="Historical + RCP 4.5")
    parser.add_argument("--label-85", default="Historical + RCP 8.5")
    parser.add_argument("--color-45", default="blue")
    parser.add_argument("--color-85", default="red")
    parser.add_argument("--barmode", default="group", choices=["group", "overlay", "stack"])
    parser.add_argument("--save-png", action="store_true", default=True)
    parser.add_argument("--no-save-png", dest="save_png", action="store_false")
    parser.add_argument("--plot-width", type=int, default=1100)
    parser.add_argument("--plot-height", type=int, default=500)
    parser.add_argument("--plot-scale", type=float, default=2.0)
    parser.add_argument(
        "--source-annotation",
        default="Source: annual spatial mean from converted NetCDFs",
    )
    parser.add_argument("--config-json", type=Path, default=None)
    return parser.parse_args()


def load_and_standardise(csv_path: Path, label: str) -> pd.DataFrame:
    if not csv_path.exists():
        raise FileNotFoundError(f"Missing input CSV for {label}: {csv_path}")

    df = pd.read_csv(csv_path)
    if "year" in df.columns and "Year" not in df.columns:
        df = df.rename(columns={"year": "Year"})
    if "Year" not in df.columns:
        raise ValueError(f"{csv_path} must contain a 'Year' or 'year' column.")

    df["Year"] = pd.to_numeric(df["Year"], errors="coerce")
    df = df.dropna(subset=["Year"]).copy()
    df["Year"] = df["Year"].astype(int)
    return df.sort_values("Year").reset_index(drop=True)


def safe_filename(name: str) -> str:
    return "".join(ch if ch.isalnum() or ch in ("_", "-", ".") else "_" for ch in name)


def count_nans(series: np.ndarray) -> int:
    if np.issubdtype(series.dtype, np.number):
        return int(np.isnan(series).sum())
    return int(pd.isna(series).sum())


def main() -> None:
    args = parse_args()
    if args.config_json and args.config_json.exists():
        cfg = json.loads(args.config_json.read_text(encoding="utf-8"))
        for k, v in cfg.items():
            attr = k.replace("-", "_")
            if hasattr(args, attr) and v is not None:
                setattr(args, attr, v)

    out_dir: Path = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    df45 = load_and_standardise(args.in_csv_45, args.label_45)
    df85 = load_and_standardise(args.in_csv_85, args.label_85)

    vars45 = {c for c in df45.columns if c != "Year"}
    vars85 = {c for c in df85.columns if c != "Year"}
    common_vars = sorted(vars45.intersection(vars85))
    if args.indices:
        requested = [c for c in args.indices if c in vars45 and c in vars85]
        if requested:
            common_vars = requested

    if not common_vars:
        raise ValueError("No common climate index columns found between RCP 4.5 and RCP 8.5 CSVs.")

    print(f"{args.label_45} years: {df45['Year'].iloc[0]} -> {df45['Year'].iloc[-1]} | count: {len(df45)}")
    print(f"{args.label_85} years: {df85['Year'].iloc[0]} -> {df85['Year'].iloc[-1]} | count: {len(df85)}")
    print("Common variables:", common_vars)

    df45_all = df45[["Year"] + common_vars].rename(
        columns={c: f"{c}_historical_rcp45" for c in common_vars}
    )
    df85_all = df85[["Year"] + common_vars].rename(
        columns={c: f"{c}_historical_rcp85" for c in common_vars}
    )
    df_all = pd.merge(df45_all, df85_all, on="Year", how="outer").sort_values("Year").reset_index(drop=True)

    out_all_txt = out_dir / f"{args.combined_stem}.txt"
    out_all_csv = out_dir / f"{args.combined_stem}.csv"
    df_all.to_csv(out_all_txt, sep="\t", index=False)
    df_all.to_csv(out_all_csv, index=False)

    for col in common_vars:
        y45 = df45[col].to_numpy()
        y85 = df85[col].to_numpy()
        print(f"\n--- {col} ---")
        print(f"NaNs {args.label_45}: {count_nans(y45)}")
        print(f"NaNs {args.label_85}: {count_nans(y85)}")

        fig = go.Figure()
        fig.add_trace(go.Bar(x=df45["Year"].to_numpy(), y=y45, name=args.label_45, marker_color=args.color_45))
        fig.add_trace(go.Bar(x=df85["Year"].to_numpy(), y=y85, name=args.label_85, marker_color=args.color_85))
        fig.update_layout(
            title={"text": f"Annual spatial-mean time series<br>{col}", "x": 0.5, "xanchor": "center"},
            xaxis_title="Year",
            yaxis_title=col,
            legend=dict(orientation="h", x=0, y=1.12),
            barmode=args.barmode,
            width=args.plot_width,
            height=args.plot_height,
        )
        fig.add_annotation(
            xref="paper",
            yref="paper",
            x=1.02,
            y=-0.2,
            showarrow=False,
            text=args.source_annotation,
        )

        safe = safe_filename(col)
        df_single = pd.merge(
            pd.DataFrame({"Year": df45["Year"], f"{col}_historical_rcp45": y45}),
            pd.DataFrame({"Year": df85["Year"], f"{col}_historical_rcp85": y85}),
            on="Year",
            how="outer",
        ).sort_values("Year").reset_index(drop=True)

        out_txt = out_dir / f"{safe}_two_scenarios.txt"
        df_single.to_csv(out_txt, sep="\t", index=False)

        if args.save_png:
            out_png = out_dir / f"{safe}_two_scenarios.png"
            fig.write_image(str(out_png), scale=args.plot_scale)
            print(f"Saved: {out_png.name} | {out_txt.name}")
        else:
            print(f"Saved: {out_txt.name} (PNG skipped)")

    print("\nDone. Outputs saved in:", out_dir)


if __name__ == "__main__":
    main()