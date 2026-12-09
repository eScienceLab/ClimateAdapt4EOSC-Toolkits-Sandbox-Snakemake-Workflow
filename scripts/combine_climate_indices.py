from pathlib import Path
import argparse
import pandas as pd
import yaml


def load_config(config_path: Path) -> dict:
    if config_path is None:
        raise ValueError("A config.yaml path is required.")
    if not config_path.exists():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with open(config_path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)

    if not isinstance(cfg, dict) or not cfg:
        raise ValueError(f"Config file is empty or invalid YAML: {config_path}")

    return cfg


def _require_non_empty_str(mapping: dict, key: str, context: str) -> str:
    if key not in mapping or mapping[key] is None:
        raise KeyError(f"Missing required config key '{key}' in {context}.")
    val = str(mapping[key]).strip()
    if not val:
        raise ValueError(f"Config key '{key}' in {context} cannot be empty.")
    return val


def _require_non_empty_list(mapping: dict, key: str, context: str) -> list:
    if key not in mapping or mapping[key] is None:
        raise KeyError(f"Missing required config key '{key}' in {context}.")
    val = mapping[key]
    if not isinstance(val, list) or len(val) == 0:
        raise ValueError(f"Config key '{key}' in {context} must be a non-empty list.")
    return val


def get_combine_settings(cfg: dict) -> dict:
    merged_dir_str = _require_non_empty_str(cfg, "merged_out_dir", "root config")

    if "combine_indices" not in cfg or not isinstance(cfg["combine_indices"], dict):
        raise KeyError("Missing required 'combine_indices' mapping in config.yaml.")

    comb = cfg["combine_indices"]
    index_folders = [
        str(x).strip()
        for x in _require_non_empty_list(comb, "index_folders", "combine_indices")
        if str(x).strip()
    ]
    if not index_folders:
        raise ValueError(
            "'combine_indices.index_folders' must contain at least one folder name."
        )

    out_folder_name = _require_non_empty_str(comb, "out_folder_name", "combine_indices")
    out_txt_name = _require_non_empty_str(comb, "out_txt_name", "combine_indices")
    out_csv_name = _require_non_empty_str(comb, "out_csv_name", "combine_indices")

    skip_keywords = [
        str(k).strip().lower()
        for k in _require_non_empty_list(comb, "skip_keywords", "combine_indices")
        if str(k).strip()
    ]

    if (
        "period_order" not in comb
        or not isinstance(comb["period_order"], dict)
        or not comb["period_order"]
    ):
        raise KeyError(
            "Missing or invalid 'combine_indices.period_order' mapping in config.yaml."
        )

    period_order = {
        str(k).strip().upper(): int(v) for k, v in comb["period_order"].items()
    }

    return {
        "merged_dir": Path(merged_dir_str),
        "index_folders": index_folders,
        "out_folder_name": out_folder_name,
        "out_txt_name": out_txt_name,
        "out_csv_name": out_csv_name,
        "skip_keywords": skip_keywords,
        "period_order": period_order,
    }


def build_periods(cfg: dict) -> list[dict]:
    periods = []

    if bool(cfg.get("include_historical", False)):
        if "hist_start_year" not in cfg or "hist_end_year" not in cfg:
            raise KeyError(
                "'include_historical' is true, so 'hist_start_year' and 'hist_end_year' are required in config.yaml."
            )
        periods.append(
            {
                "period": "HIST",
                "start": int(cfg["hist_start_year"]),
                "end": int(cfg["hist_end_year"]),
            }
        )

    future_periods = _require_non_empty_list(cfg, "future_periods", "root config")
    for idx, p in enumerate(future_periods, start=1):
        if not isinstance(p, dict):
            raise ValueError(f"Entry #{idx} in 'future_periods' must be a mapping.")
        label = str(p.get("period") or p.get("name") or "").strip().upper()
        if not label:
            raise ValueError(
                f"Entry #{idx} in 'future_periods' is missing a 'period' label."
            )
        if "start" not in p or "end" not in p:
            raise KeyError(
                f"Entry #{idx} ('{label}') in 'future_periods' requires 'start' and 'end' years."
            )
        periods.append(
            {
                "period": label,
                "start": int(p["start"]),
                "end": int(p["end"]),
            }
        )

    return periods


def clean_colname(name) -> str:
    return str(name).strip()


def canonical_indicator_name(name) -> str:
    return str(name).strip().upper()


def period_for_year(year, periods: list[dict]) -> str:
    yr = int(year)
    for p in periods:
        if p["start"] <= yr <= p["end"]:
            return p["period"]
    return "unknown"


def normalize_period_value(value, periods: list[dict], year=None) -> str:
    if pd.isna(value) or str(value).strip() == "":
        if year is not None:
            return period_for_year(year, periods)
        return "unknown"

    v = str(value).strip().upper()

    for p in periods:
        label = str(p["period"]).strip().upper()
        if v == label or v == f"{p['start']}-{p['end']}":
            return label

    if v in {"HIST", "HISTORICAL"} and any(p["period"] == "HIST" for p in periods):
        return "HIST"

    if year is not None:
        return period_for_year(year, periods)

    return v


def should_skip_file(fp: Path, skip_keywords: list[str]) -> bool:
    name = fp.name.lower()
    return any(k in name for k in skip_keywords)


def read_index_txt(fp: Path, periods: list[dict]):
    df = pd.read_csv(fp, sep="\t")
    df.columns = [clean_colname(c) for c in df.columns]

    if "Year" not in df.columns:
        print(f"Skipping {fp.name}: missing 'Year' column.")
        return None

    df["Year"] = pd.to_numeric(df["Year"], errors="coerce")
    df = df.dropna(subset=["Year"])
    df["Year"] = df["Year"].astype(int)

    if "Period" not in df.columns:
        df.insert(1, "Period", df["Year"].apply(lambda y: period_for_year(y, periods)))
    else:
        df["Period"] = [
            normalize_period_value(period, periods, year)
            for period, year in zip(df["Period"], df["Year"])
        ]

    indicator_cols = [c for c in df.columns if c not in ["Year", "Period"]]
    if not indicator_cols:
        print(f"Skipping {fp.name}: no indicator columns found.")
        return None

    for col in indicator_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    df = df[["Year", "Period"] + indicator_cols]
    df = df.sort_values(["Year", "Period"]).reset_index(drop=True)
    return df


def combine_for_scenario(
    scenario: str,
    base_dir: Path,
    index_folders: list[str],
    out_folder_name: str,
    out_txt_name: str,
    out_csv_name: str,
    skip_keywords: list[str],
    period_order: dict[str, int],
    periods: list[dict],
    explicit_txt_files: list[Path] | None = None,
    out_txt_override: Path | None = None,
    out_csv_override: Path | None = None,
) -> bool:
    print()
    print("=" * 70)
    print(f"Scenario: {scenario}")
    print("=" * 70)

    scenario_dir = base_dir / scenario
    out_dir = scenario_dir / out_folder_name
    out_dir.mkdir(parents=True, exist_ok=True)

    out_txt = out_txt_override or (out_dir / out_txt_name)
    out_csv = out_csv_override or (out_dir / out_csv_name)

    if explicit_txt_files is not None:
        txt_files = [
            fp
            for fp in sorted(explicit_txt_files)
            if fp.suffix.lower() == ".txt"
            and fp.exists()
            and not should_skip_file(fp, skip_keywords)
        ]
    else:
        txt_files = []
        for folder_name in index_folders:
            folder = scenario_dir / folder_name
            if folder.exists():
                txt_files.extend(sorted(folder.glob("*.txt")))
            else:
                print(f"Folder not present (skipping): {folder}")
        txt_files = [fp for fp in txt_files if not should_skip_file(fp, skip_keywords)]

    if not txt_files:
        print(f"No eligible TXT index files found for {scenario}.")
        return False

    print("Found TXT files:")
    for fp in txt_files:
        print(f" - {fp}")

    indicator_frames = {}
    indicator_sources = {}

    for fp in txt_files:
        try:
            df = read_index_txt(fp, periods)
            if df is None:
                continue

            indicator_cols = [c for c in df.columns if c not in ["Year", "Period"]]
            for indicator_col in indicator_cols:
                indicator_key = canonical_indicator_name(indicator_col)
                if indicator_key in indicator_frames:
                    print(
                        f"Skipping duplicate indicator '{indicator_col}' from {fp.name} "
                        f"(already retained from {indicator_sources[indicator_key]})."
                    )
                    continue

                tmp = df[["Year", "Period", indicator_col]].copy()
                tmp = tmp.sort_values(["Year", "Period"]).reset_index(drop=True)
                indicator_frames[indicator_key] = tmp
                indicator_sources[indicator_key] = fp.name
                print(f"Retained indicator '{indicator_col}' from {fp.name}")

        except (
            OSError,
            pd.errors.EmptyDataError,
            pd.errors.ParserError,
            ValueError,
        ) as e:
            print(f"Error reading {fp.name}: {e}")

    if not indicator_frames:
        print(f"No valid indicators retained for {scenario}.")
        return False

    merged_df = None
    for _, df in indicator_frames.items():
        if merged_df is None:
            merged_df = df.copy()
        else:
            merged_df = pd.merge(merged_df, df, on=["Year", "Period"], how="outer")

    effective_order = dict(period_order)
    for idx, p in enumerate(periods, start=1):
        effective_order.setdefault(str(p["period"]).strip().upper(), idx)

    unknown_rank = effective_order.get("UNKNOWN", 99)
    merged_df["_period_rank"] = (
        merged_df["Period"]
        .astype(str)
        .str.strip()
        .str.upper()
        .map(effective_order)
        .fillna(unknown_rank)
    )

    merged_df = (
        merged_df.sort_values(["Year", "_period_rank"])
        .drop(columns=["_period_rank"])
        .reset_index(drop=True)
    )

    merged_df.to_csv(out_txt, sep="\t", index=False)
    merged_df.to_csv(out_csv, index=False)

    print()
    print("Completed.")
    print(f"Saved TXT: {out_txt}")
    print(f"Saved CSV: {out_csv}")
    print("Columns:", list(merged_df.columns))
    print(merged_df.head())
    return True


def run_from_snakemake(smk) -> None:
    if not hasattr(smk, "config") or not smk.config:
        raise RuntimeError(
            "Snakemake config is missing; config.yaml must be loaded by the workflow."
        )

    cfg = smk.config
    settings = get_combine_settings(cfg)
    periods = build_periods(cfg)

    scenario = str(smk.wildcards.scenario)
    base_dir = Path(getattr(smk.params, "base_dir", settings["merged_dir"]))
    index_folders = list(
        getattr(smk.params, "index_folders", settings["index_folders"])
    )
    out_folder_name = str(
        getattr(smk.params, "out_folder_name", settings["out_folder_name"])
    )
    out_txt = Path(smk.output.txt) if getattr(smk.output, "txt", None) else None
    out_csv = Path(smk.output.csv) if getattr(smk.output, "csv", None) else None
    input_files = [Path(p) for p in smk.input] if getattr(smk, "input", None) else None

    ok = combine_for_scenario(
        scenario=scenario,
        base_dir=base_dir,
        index_folders=index_folders,
        out_folder_name=out_folder_name,
        out_txt_name=out_txt.name if out_txt else settings["out_txt_name"],
        out_csv_name=out_csv.name if out_csv else settings["out_csv_name"],
        skip_keywords=settings["skip_keywords"],
        period_order=settings["period_order"],
        periods=periods,
        explicit_txt_files=input_files,
        out_txt_override=out_txt,
        out_csv_override=out_csv,
    )
    if not ok:
        raise RuntimeError(
            f"Failed to combine climate indices for scenario '{scenario}'."
        )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Combine annual climate index TXT files per scenario using config.yaml."
    )
    parser.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    parser.add_argument("--scenarios", nargs="+", default=None)
    args = parser.parse_args()

    cfg = load_config(args.config)
    settings = get_combine_settings(cfg)
    periods = build_periods(cfg)

    scenarios = args.scenarios or _require_non_empty_list(
        cfg, "selected_scenarios", "root config"
    )

    for scenario in scenarios:
        combine_for_scenario(
            scenario=str(scenario),
            base_dir=settings["merged_dir"],
            index_folders=settings["index_folders"],
            out_folder_name=settings["out_folder_name"],
            out_txt_name=settings["out_txt_name"],
            out_csv_name=settings["out_csv_name"],
            skip_keywords=settings["skip_keywords"],
            period_order=settings["period_order"],
            periods=periods,
        )


if __name__ == "__main__":
    if "snakemake" in globals():
        run_from_snakemake(snakemake)
    else:
        main()
