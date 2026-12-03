from pathlib import Path
import numpy as np
import pandas as pd
import xarray as xr


def build_scenario_periods(
    selected_scenarios: list,
    include_historical: bool,
    hist_start_year: int,
    hist_end_year: int,
    future_periods: list,
    hist_dir: Path,
    scenario_dirs: dict,
    tx_filename: str,
    tn_filename: str,
) -> dict:
    temp_scenario_periods = {}

    for scenario in selected_scenarios:
        if scenario not in scenario_dirs:
            raise ValueError(f"Unsupported scenario: {scenario}")

        periods = []
        scenario_suffix = scenario.replace(".", "")

        if include_historical:
            hist_tx = hist_dir / f"{tx_filename}-{hist_start_year}-{hist_end_year}.nc"
            hist_tn = hist_dir / f"{tn_filename}-{hist_start_year}-{hist_end_year}.nc"
            periods.append(
                {
                    "period": "HIST",
                    "start": int(hist_start_year),
                    "end": int(hist_end_year),
                    "tx_path": hist_tx,
                    "tn_path": hist_tn,
                }
            )

        scenario_dir = Path(scenario_dirs[scenario])
        for future in future_periods:
            start = int(future["start"])
            end = int(future["end"])
            nested_tx = scenario_dir / scenario / f"{tx_filename}-{start}-{end}.nc"
            nested_tn = scenario_dir / scenario / f"{tn_filename}-{start}-{end}.nc"
            flat_tx = scenario_dir / f"{tx_filename}-{start}-{end}_{scenario_suffix}.nc"
            flat_tn = scenario_dir / f"{tn_filename}-{start}-{end}_{scenario_suffix}.nc"

            periods.append(
                {
                    "period": str(future["period"]),
                    "start": start,
                    "end": end,
                    "tx_path": nested_tx if nested_tx.exists() else flat_tx,
                    "tn_path": nested_tn if nested_tn.exists() else flat_tn,
                }
            )

        temp_scenario_periods[scenario] = periods

    return temp_scenario_periods


def find_temperature_variable(ds: xr.Dataset, kind: str) -> str:
    candidates = [var for var in ds.data_vars if "time" in ds[var].dims]

    if not candidates:
        raise ValueError(
            f"❌ No variable with 'time' dimension found. Available variables: {list(ds.data_vars)}"
        )

    if len(candidates) == 1:
        return candidates[0]

    kind_upper = kind.upper()
    if kind_upper == "TX":
        preferred_keywords = [
            "maximum",
            "max",
            "tasmax",
            "tmax",
            "tx",
            "maximum_2m_temperature_in_the_last_24_hours",
        ]
    elif kind_upper == "TN":
        preferred_keywords = [
            "minimum",
            "min",
            "tasmin",
            "tmin",
            "tn",
            "minimum_2m_temperature_in_the_last_24_hours",
        ]
    else:
        preferred_keywords = ["temperature", "temp", "tas"]

    scored = []
    for var in candidates:
        text = " ".join(
            [
                var.lower(),
                str(ds[var].attrs.get("long_name", "")).lower(),
                str(ds[var].attrs.get("standard_name", "")).lower(),
            ]
        )
        score = sum(1 for kw in preferred_keywords if kw.lower() in text)
        scored.append((score, var))

    scored.sort(reverse=True)
    return scored[0][1]


def convert_temperature_to_celsius(da: xr.DataArray) -> xr.DataArray:
    units = str(da.attrs.get("units", "")).strip().lower()

    kelvin_units = {"k", "kelvin", "degrees_k", "degree_k"}
    celsius_units = {
        "c",
        "°c",
        "degc",
        "degree_celsius",
        "degrees_celsius",
        "celsius",
        "degree celsius",
        "degrees celsius",
    }

    if units in kelvin_units:
        out = da - 273.15
        out.attrs = dict(da.attrs)
        out.attrs["units"] = "degC"
        return out

    if units in celsius_units:
        out = da.copy()
        out.attrs = dict(da.attrs)
        out.attrs["units"] = "degC"
        return out

    if units == "":
        print("⚠️ No temperature units found. Continuing as if already in °C.")
        out = da.copy()
        out.attrs = dict(da.attrs)
        out.attrs["units"] = "degC"
        return out

    print(f"⚠️ Unknown temperature units: '{units}'. Continuing as if already in °C.")
    out = da.copy()
    out.attrs = dict(da.attrs)
    out.attrs["units"] = "degC"
    return out


def prepare_daily_temperature(da: xr.DataArray, kind: str) -> xr.DataArray:
    if "time" not in da.dims:
        raise ValueError("❌ Temperature variable does not have a 'time' dimension.")

    da = da.sortby("time")
    da = convert_temperature_to_celsius(da)

    kind_upper = kind.upper()
    if kind_upper == "TX":
        daily = da.resample(time="1D").max(skipna=True)
    elif kind_upper == "TN":
        daily = da.resample(time="1D").min(skipna=True)
    else:
        raise ValueError("❌ kind must be 'TX' or 'TN'.")

    daily.attrs = dict(da.attrs)
    daily.attrs["units"] = "degC"
    return daily


def compute_tx_indices_for_one_period(
    tx_path: Path,
    tn_path: Path,
    start_year: int,
    end_year: int,
    su_threshold: float,
    hd_threshold: float,
    tr_threshold: float,
) -> dict:
    if not tx_path.exists():
        raise FileNotFoundError(f"❌ TX file not found: {tx_path}")

    if not tn_path.exists():
        raise FileNotFoundError(f"❌ TN file not found: {tn_path}")

    ds_tx = xr.open_dataset(tx_path, decode_times=True)
    ds_tn = xr.open_dataset(tn_path, decode_times=True)

    try:
        print(f"      📄 TX file: {tx_path}")
        print(f"      📄 TN file: {tn_path}")
        print(f"      TX dataset variables: {list(ds_tx.data_vars)}")
        print(f"      TN dataset variables: {list(ds_tn.data_vars)}")

        tx_var = find_temperature_variable(ds_tx, kind="TX")
        tn_var = find_temperature_variable(ds_tn, kind="TN")

        print(f"      Using TX variable: {tx_var}")
        print(f"      Original TX units: {ds_tx[tx_var].attrs.get('units', 'UNKNOWN')}")
        print(f"      Using TN variable: {tn_var}")
        print(f"      Original TN units: {ds_tn[tn_var].attrs.get('units', 'UNKNOWN')}")

        tx = prepare_daily_temperature(ds_tx[tx_var], kind="TX")
        tn = prepare_daily_temperature(ds_tn[tn_var], kind="TN")

        tx = tx.sel(
            time=(tx["time.year"] >= start_year) & (tx["time.year"] <= end_year)
        )
        tn = tn.sel(
            time=(tn["time.year"] >= start_year) & (tn["time.year"] <= end_year)
        )

        if tx.sizes.get("time", 0) == 0:
            raise ValueError(
                f"❌ No TX data found in period {start_year}-{end_year} for file {tx_path}"
            )

        if tn.sizes.get("time", 0) == 0:
            raise ValueError(
                f"❌ No TN data found in period {start_year}-{end_year} for file {tn_path}"
            )

        print(f"      TX units after conversion: {tx.attrs.get('units', 'UNKNOWN')}")
        print(f"      TN units after conversion: {tn.attrs.get('units', 'UNKNOWN')}")

        su_annual = (tx > su_threshold).groupby("time.year").sum(dim="time")
        su_annual.name = "SU"
        su_annual.attrs["long_name"] = (
            f"Annual count of summer days with TX > {su_threshold:g}°C"
        )
        su_annual.attrs["units"] = "days/year"

        hd_annual = (tx > hd_threshold).groupby("time.year").sum(dim="time")
        hd_annual.name = "HD"
        hd_annual.attrs["long_name"] = (
            f"Annual count of hot days with TX > {hd_threshold:g}°C"
        )
        hd_annual.attrs["units"] = "days/year"

        tr_annual = (tn > tr_threshold).groupby("time.year").sum(dim="time")
        tr_annual.name = "TR"
        tr_annual.attrs["long_name"] = (
            f"Annual count of tropical nights with TN > {tr_threshold:g}°C"
        )
        tr_annual.attrs["units"] = "days/year"

        return {
            "SU": su_annual.load(),
            "HD": hd_annual.load(),
            "TR": tr_annual.load(),
        }
    finally:
        ds_tx.close()
        ds_tn.close()


def tx_sort_and_remove_duplicate_years(da: xr.DataArray) -> xr.DataArray:
    da = da.sortby("year")
    values = da["year"].values
    _, unique_idx = np.unique(values, return_index=True)
    unique_idx = np.sort(unique_idx)
    return da.isel(year=unique_idx)


def tx_combine_dataarrays(dataarrays: list) -> xr.DataArray:
    combined = xr.concat(
        dataarrays,
        dim="year",
        coords="minimal",
        compat="override",
        join="outer",
    )
    return tx_sort_and_remove_duplicate_years(combined)


def tx_spatial_mean_over_non_year_dims(da: xr.DataArray) -> xr.DataArray:
    dims_to_mean = [d for d in da.dims if d != "year"]
    if dims_to_mean:
        return da.mean(dim=dims_to_mean, skipna=True)
    return da


def tx_period_for_year(year: int, periods: list) -> str:
    for p in periods:
        if p["start"] <= int(year) <= p["end"]:
            return p["period"]
    return "unknown"


def tx_annual_points_to_dataframe(da: xr.DataArray, periods: list) -> pd.DataFrame:
    if "year" not in da.dims:
        raise ValueError("❌ DataArray does not have a 'year' dimension.")

    spatial_dims = [d for d in da.dims if d != "year"]

    if not spatial_dims:
        df = da.to_pandas().to_frame(name=da.name if da.name else "value")
    else:
        da2 = da.stack(point=spatial_dims)
        df = da2.to_pandas()
        df.columns = [f"point_{i}" for i in range(len(df.columns))]

    df.index.name = "Year"
    period_values = [tx_period_for_year(y, periods) for y in df.index.values]
    df.insert(0, "Period", period_values)
    return df


def tx_save_netcdf_compressed(ds: xr.Dataset, out_path: Path):
    encoding = {var: {"zlib": True, "complevel": 4} for var in ds.data_vars}
    ds.to_netcdf(out_path, encoding=encoding)


def run_for_scenario(
    scenario_name: str,
    periods: list,
    out_root: Path,
    require_all_periods: bool,
    su_threshold: float,
    hd_threshold: float,
    tr_threshold: float,
):
    print()
    print("=" * 70)
    print(f"🌡️ Scenario: {scenario_name}")
    print("=" * 70)

    scenario_out_dir = out_root / scenario_name / "tx_indices"
    scenario_out_dir.mkdir(parents=True, exist_ok=True)

    su_list = []
    hd_list = []
    tr_list = []
    used_periods = []

    for p in periods:
        period_label = p["period"]
        start_year = p["start"]
        end_year = p["end"]
        tx_path = p["tx_path"]
        tn_path = p["tn_path"]

        print()
        print(f"   📌 Period: {period_label} ({start_year}-{end_year})")

        missing_files = []
        if not tx_path.exists():
            missing_files.append(str(tx_path))
        if not tn_path.exists():
            missing_files.append(str(tn_path))

        if missing_files:
            message = (
                f"❌ Missing files for {scenario_name} / "
                f"{period_label} ({start_year}-{end_year}):\n"
                + "\n".join([f"   - {f}" for f in missing_files])
            )
            if require_all_periods:
                raise FileNotFoundError(message)
            print(message)
            print("   ⚠️ Skipping this period.")
            continue

        result = compute_tx_indices_for_one_period(
            tx_path=tx_path,
            tn_path=tn_path,
            start_year=start_year,
            end_year=end_year,
            su_threshold=su_threshold,
            hd_threshold=hd_threshold,
            tr_threshold=tr_threshold,
        )
        su_list.append(result["SU"])
        hd_list.append(result["HD"])
        tr_list.append(result["TR"])
        used_periods.append(p)

    if not used_periods:
        raise ValueError(f"❌ No periods computed for {scenario_name}.")

    su_all = tx_combine_dataarrays(su_list)
    hd_all = tx_combine_dataarrays(hd_list)
    tr_all = tx_combine_dataarrays(tr_list)

    su_ts = tx_spatial_mean_over_non_year_dims(su_all)
    hd_ts = tx_spatial_mean_over_non_year_dims(hd_all)
    tr_ts = tx_spatial_mean_over_non_year_dims(tr_all)

    years = su_ts["year"].values

    if not np.array_equal(years, hd_ts["year"].values):
        raise ValueError("❌ HD years do not match SU years.")

    if not np.array_equal(years, tr_ts["year"].values):
        raise ValueError("❌ TR years do not match SU years.")

    period_col = [tx_period_for_year(y, used_periods) for y in years]

    df_all = pd.DataFrame(
        {
            "Year": years,
            "Period": period_col,
            "SU": su_ts.values,
            "HD": hd_ts.values,
            "TR": tr_ts.values,
        }
    )

    out_all_csv = scenario_out_dir / "annual_temp_indices_spatial_mean.csv"
    out_all_txt = scenario_out_dir / "annual_temp_indices_spatial_mean.txt"

    df_all.to_csv(out_all_csv, index=False)
    df_all.to_csv(out_all_txt, sep="\t", index=False)

    print()
    print("✅ Saved combined spatial mean:")
    print("   -", out_all_csv)
    print("   -", out_all_txt)

    for idx_name in ("SU", "HD", "TR"):
        df_idx = df_all[["Year", "Period", idx_name]]
        df_idx.to_csv(
            scenario_out_dir / f"{idx_name}_annual_spatial_mean.csv", index=False
        )
        df_idx.to_csv(
            scenario_out_dir / f"{idx_name}_annual_spatial_mean.txt",
            sep="\t",
            index=False,
        )

    print("✅ Saved separate spatial mean files.")

    su_points_df = tx_annual_points_to_dataframe(su_all, used_periods)
    hd_points_df = tx_annual_points_to_dataframe(hd_all, used_periods)
    tr_points_df = tx_annual_points_to_dataframe(tr_all, used_periods)

    su_points_df.to_csv(scenario_out_dir / "SU_annual_by_point.csv")
    su_points_df.to_csv(scenario_out_dir / "SU_annual_by_point.txt", sep="\t")

    hd_points_df.to_csv(scenario_out_dir / "HD_annual_by_point.csv")
    hd_points_df.to_csv(scenario_out_dir / "HD_annual_by_point.txt", sep="\t")

    tr_points_df.to_csv(scenario_out_dir / "TR_annual_by_point.csv")
    tr_points_df.to_csv(scenario_out_dir / "TR_annual_by_point.txt", sep="\t")

    print("✅ Saved point-level annual files.")

    out_ds = xr.Dataset(
        {
            "SU": su_all,
            "HD": hd_all,
            "TR": tr_all,
        }
    )
    out_ds.attrs["scenario"] = scenario_name
    out_ds.attrs["periods"] = ", ".join(
        [f"{p['period']} ({p['start']}-{p['end']})" for p in used_periods]
    )
    out_ds.attrs["description"] = (
        "Annual temperature indices computed from TX and TN files. "
        f"SU: annual count of days with TX > {su_threshold:g}°C. "
        f"HD: annual count of days with TX > {hd_threshold:g}°C. "
        f"TR: annual count of tropical nights with TN > {tr_threshold:g}°C."
    )

    out_nc = scenario_out_dir / "annual_temp_indices_by_gridpoint.nc"
    tx_save_netcdf_compressed(out_ds, out_nc)
    out_ds.close()

    print("✅ Saved NetCDF:")
    print("   -", out_nc)

    print()
    print("📊 Diagnostics")
    print("Years:", int(years[0]), "→", int(years[-1]), "| count:", len(years))
    print(
        "Periods used:",
        ", ".join([f"{p['period']} ({p['start']}-{p['end']})" for p in used_periods]),
    )
    print("SU min/max:", float(np.nanmin(su_ts.values)), float(np.nanmax(su_ts.values)))
    print("HD min/max:", float(np.nanmin(hd_ts.values)), float(np.nanmax(hd_ts.values)))
    print("TR min/max:", float(np.nanmin(tr_ts.values)), float(np.nanmax(tr_ts.values)))


def main():
    cfg = snakemake.config

    selected_scenarios = list(snakemake.params.selected_scenarios)
    include_historical = bool(snakemake.params.include_historical)
    hist_start_year = int(snakemake.params.hist_start_year)
    hist_end_year = int(snakemake.params.hist_end_year)
    future_periods = list(snakemake.params.future_periods)
    require_all_periods = bool(snakemake.params.require_all_periods)
    hist_dir = Path(snakemake.params.hist_dir)
    scenario_dirs = dict(snakemake.params.scenario_dirs)
    out_root = Path(snakemake.params.out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    tx_filename = str(cfg["tx_filename"])
    tn_filename = str(cfg["tn_filename"])
    su_threshold = float(cfg["su_threshold"])
    hd_threshold = float(cfg["hd_threshold"])
    tr_threshold = float(cfg["tr_threshold"])

    temp_scenario_periods = build_scenario_periods(
        selected_scenarios=selected_scenarios,
        include_historical=include_historical,
        hist_start_year=hist_start_year,
        hist_end_year=hist_end_year,
        future_periods=future_periods,
        hist_dir=hist_dir,
        scenario_dirs=scenario_dirs,
        tx_filename=tx_filename,
        tn_filename=tn_filename,
    )

    for scenario_name, periods in temp_scenario_periods.items():
        run_for_scenario(
            scenario_name=scenario_name,
            periods=periods,
            out_root=out_root,
            require_all_periods=require_all_periods,
            su_threshold=su_threshold,
            hd_threshold=hd_threshold,
            tr_threshold=tr_threshold,
        )

    print()
    print("🎉 Temperature indices done.")
    print("Outputs saved under:", out_root.resolve())


if __name__ == "__main__":
    main()
