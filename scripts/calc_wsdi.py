from pathlib import Path
import xarray as xr
import pandas as pd
import numpy as np


def find_main_variable(ds: xr.Dataset) -> str:
    candidates = [var for var in ds.data_vars if "time" in ds[var].dims]
    if not candidates:
        raise ValueError(
            f"No data variable with dimension 'time' found. Available variables: {list(ds.data_vars)}"
        )
    if len(candidates) == 1:
        return candidates[0]

    preferred_keywords = ["temperature", "maximum", "2m", "tmax", "tasmax"]
    scored = []
    for var in candidates:
        score = sum(1 for kw in preferred_keywords if kw.lower() in var.lower())
        scored.append((score, var))
    scored.sort(reverse=True)
    return scored[0][1]


def to_celsius_if_needed(da: xr.DataArray) -> xr.DataArray:
    units = str(da.attrs.get("units", "")).strip().lower()
    if units in {"k", "kelvin"}:
        out = da - 273.15
        out.attrs = dict(da.attrs)
        out.attrs["units"] = "C"
        return out

    try:
        sample_mean = float(da.isel(time=0).mean(skipna=True).values)
        if sample_mean > 100:
            out = da - 273.15
            out.attrs = dict(da.attrs)
            out.attrs["units"] = "C"
            return out
    except (ValueError, 
            TypeError, 
            KeyError, IndexError) as e:
        print(f"Could not auto-detect Kelvin units from sample mean: {e}")

    return da


def remove_leap_day_if_needed(
    da: xr.DataArray, drop_leap_day: bool = True
) -> xr.DataArray:
    if not drop_leap_day:
        return da

    is_feb29 = (da["time"].dt.month == 2) & (da["time"].dt.day == 29)
    removed = int(is_feb29.sum().values)
    if removed > 0:
        print(f"      Leap days removed: {removed}")
    return da.sel(time=~is_feb29)


def add_noleap_dayofyear(da: xr.DataArray) -> xr.DataArray:
    month = da["time"].dt.month
    doy = da["time"].dt.dayofyear
    is_leap = da["time"].dt.is_leap_year
    after_feb = month > 2
    doy_noleap = xr.where(is_leap & after_feb, doy - 1, doy)
    return da.assign_coords(doy_noleap=doy_noleap)


def spatial_mean_over_non_year_dims(da: xr.DataArray) -> xr.DataArray:
    dims_to_mean = [d for d in da.dims if d != "year"]
    if dims_to_mean:
        return da.mean(dim=dims_to_mean, skipna=True)
    return da


def count_days_in_runs(bool_1d: np.ndarray, min_run: int = 6) -> int:
    total = 0
    run_len = 0

    for v in bool_1d:
        if bool(v):
            run_len += 1
        else:
            if run_len >= min_run:
                total += run_len
            run_len = 0

    if run_len >= min_run:
        total += run_len

    return int(total)


def build_smoothed_percentile_threshold(
    tx_da: xr.DataArray,
    percentile: float = 90,
    window: int = 5,
) -> xr.DataArray:
    if "doy_noleap" not in tx_da.coords:
        tx_da = add_noleap_dayofyear(tx_da)

    tx_doy_pct = tx_da.groupby("doy_noleap").quantile(
        percentile / 100.0,
        dim="time",
        skipna=True,
    )

    if "quantile" in tx_doy_pct.dims:
        tx_doy_pct = tx_doy_pct.squeeze("quantile", drop=True)

    half = window // 2
    left = tx_doy_pct.isel(doy_noleap=slice(-half, None))
    right = tx_doy_pct.isel(doy_noleap=slice(0, half))

    left = left.assign_coords(doy_noleap=np.arange(1 - half, 1))
    right = right.assign_coords(
        doy_noleap=np.arange(
            tx_doy_pct.sizes["doy_noleap"] + 1,
            tx_doy_pct.sizes["doy_noleap"] + half + 1,
        )
    )

    extended = xr.concat([left, tx_doy_pct, right], dim="doy_noleap")
    smoothed = extended.rolling(
        doy_noleap=window,
        center=True,
        min_periods=window,
    ).mean()
    smoothed = smoothed.sel(doy_noleap=slice(1, tx_doy_pct.sizes["doy_noleap"]))

    smoothed.name = "TX90p_threshold"
    smoothed.attrs["long_name"] = (
        "90th percentile threshold of daily maximum temperature"
    )
    smoothed.attrs["units"] = tx_da.attrs.get("units", "C")
    return smoothed


def open_temperature_file(
    nc_path: Path,
    start_year: int,
    end_year: int,
    drop_leap_day: bool = True,
) -> xr.DataArray:
    if not nc_path.exists():
        raise FileNotFoundError(f"Missing file: {nc_path}")

    ds = xr.open_dataset(nc_path, decode_times=True)
    try:
        print(f"      File: {nc_path}")
        print(f"      Dataset variables: {list(ds.data_vars)}")
        print(f"      Dataset dims: {dict(ds.sizes)}")

        var_name = find_main_variable(ds)
        tx = ds[var_name]
        if "time" not in tx.dims:
            raise ValueError(f"Variable '{var_name}' does not have a 'time' dimension.")

        print(f"      Using variable: {var_name}")
        print(f"      Original units: {tx.attrs.get('units', 'UNKNOWN')}")

        tx = to_celsius_if_needed(tx)
        tx = remove_leap_day_if_needed(tx, drop_leap_day=drop_leap_day)
        tx = add_noleap_dayofyear(tx)

        tx = tx.sel(
            time=(tx["time.year"] >= start_year) & (tx["time.year"] <= end_year)
        )
        if tx.sizes.get("time", 0) == 0:
            raise ValueError(
                f"No time steps found in period {start_year}-{end_year} for file {nc_path}"
            )

        print(f"      Units after conversion: {tx.attrs.get('units', 'UNKNOWN')}")
        return tx.load()
    finally:
        ds.close()


def compute_wsdi_with_threshold(
    tx: xr.DataArray,
    threshold_doy: xr.DataArray,
    min_run: int = 6,
) -> xr.DataArray:
    if "doy_noleap" not in tx.coords:
        tx = add_noleap_dayofyear(tx)

    threshold_daily = threshold_doy.sel(doy_noleap=tx["doy_noleap"])
    warm_mask = tx > threshold_daily

    other_dims = [d for d in tx.dims if d != "time"]
    if len(other_dims) == 0:
        raise ValueError("No spatial/point dimension found beyond 'time'.")

    warm_mask = warm_mask.transpose("time", *other_dims)
    years = np.unique(warm_mask["time.year"].values)

    wsdi_list = []
    for y in years:
        warm_year = warm_mask.sel(time=warm_mask["time.year"] == y)
        arr = warm_year.values
        arr_2d = arr.reshape(arr.shape[0], -1)
        wsdi_year = np.zeros(arr_2d.shape[1], dtype=np.float32)

        for i in range(arr_2d.shape[1]):
            wsdi_year[i] = count_days_in_runs(
                arr_2d[:, i],
                min_run=min_run,
            )

        wsdi_year = wsdi_year.reshape(arr.shape[1:])
        wsdi_list.append(wsdi_year)

    coords = {"year": years}
    for d in other_dims:
        if d in tx.coords:
            coords[d] = tx.coords[d]

    wsdi_annual = xr.DataArray(
        data=np.stack(wsdi_list, axis=0),
        coords=coords,
        dims=["year"] + other_dims,
        name="WSDI",
    )
    wsdi_annual.attrs["long_name"] = (
        "Warm Spell Duration Index: annual count of days in periods "
        "of at least 6 consecutive days with TX above the historical 90th percentile"
    )
    wsdi_annual.attrs["units"] = "days"
    return wsdi_annual


def sort_and_remove_duplicate_years(da: xr.DataArray) -> xr.DataArray:
    da = da.sortby("year")
    values = da["year"].values
    _, unique_idx = np.unique(values, return_index=True)
    unique_idx = np.sort(unique_idx)
    return da.isel(year=unique_idx)


def combine_dataarrays(dataarrays):
    combined = xr.concat(
        dataarrays,
        dim="year",
        coords="minimal",
        compat="override",
        join="outer",
    )
    return sort_and_remove_duplicate_years(combined)


def period_for_year(year: int, periods: list) -> str:
    for p in periods:
        if p["start"] <= int(year) <= p["end"]:
            return p["period"]
    return "unknown"


def annual_points_to_dataframe(da: xr.DataArray, periods: list) -> pd.DataFrame:
    if "year" not in da.dims:
        raise ValueError("DataArray does not have dimension 'year'.")

    spatial_dims = [d for d in da.dims if d != "year"]
    if not spatial_dims:
        df = da.to_pandas().to_frame(name=da.name if da.name else "value")
    else:
        da2 = da.stack(point=spatial_dims)
        df = da2.to_pandas()
        df.columns = [f"point_{i}" for i in range(len(df.columns))]

    df.index.name = "Year"
    period_values = [period_for_year(y, periods) for y in df.index.values]
    df.insert(0, "Period", period_values)
    return df


def threshold_to_dataframe(threshold_doy: xr.DataArray) -> pd.DataFrame:
    spatial_dims = [d for d in threshold_doy.dims if d != "doy_noleap"]
    if not spatial_dims:
        df = threshold_doy.to_pandas().to_frame(name="TX90p_threshold")
    else:
        th = threshold_doy.stack(point=spatial_dims)
        df = th.to_pandas()
        df.columns = [f"point_{i}" for i in range(len(df.columns))]

    df.index.name = "DayOfYear"
    return df


def save_netcdf_compressed(ds: xr.Dataset, out_path: Path) -> None:
    encoding = {var: {"zlib": True, "complevel": 4} for var in ds.data_vars}
    ds.to_netcdf(out_path, encoding=encoding)


def build_scenario_periods(cfg: dict, scenario_name: str) -> list:
    hist_dir = Path(cfg.get("hist_dir", "output_cropped"))
    tx_prefix = cfg.get("tx_filename", "maximum_2m_temperature_in_the_last_24_hours")
    scenario_cfg = cfg.get("scenarios", {}).get(scenario_name, {})
    scenario_out_dir = Path(
        scenario_cfg.get("out_dir", f"output_cropped_{scenario_name}")
    )
    periods = []

    if cfg.get("include_historical", False):
        hist_start = int(cfg["hist_start_year"])
        hist_end = int(cfg["hist_end_year"])
        periods.append(
            {
                "period": "HIST",
                "start": hist_start,
                "end": hist_end,
                "path": hist_dir / f"{tx_prefix}_{hist_start}_{hist_end}_CROPPED.nc",
            }
        )

    future_periods = cfg.get(
        "future_periods",
        [
            {
                "period": "P1",
                "start": int(cfg["start_year"]),
                "end": int(cfg["end_year"]),
            }
        ],
    )

    for p in future_periods:
        start = int(p["start"])
        end = int(p["end"])
        label = p["period"]
        periods.append(
            {
                "period": label,
                "start": start,
                "end": end,
                "path": scenario_out_dir
                / scenario_name
                / f"{tx_prefix}_{start}_{end}_CROPPED.nc",
            }
        )

    return periods


def main() -> None:
    cfg = snakemake.config
    scenario_name = snakemake.wildcards.scenario

    percentile = float(cfg.get("wsdi_percentile", 90))
    window = int(cfg.get("wsdi_window", 5))
    min_run = int(cfg.get("wsdi_min_run", 6))
    drop_leap_day = bool(cfg.get("wsdi_drop_leap_day", True))
    require_all_periods = bool(cfg.get("require_all_periods", True))

    out_root = Path("output_final_merged")
    out_root.mkdir(parents=True, exist_ok=True)

    print()
    print("=" * 70)
    print(f"Scenario: {scenario_name}")
    print("=" * 70)

    scenario_out_dir = out_root / scenario_name / "wsdi_indices"
    scenario_out_dir.mkdir(parents=True, exist_ok=True)

    periods = build_scenario_periods(cfg, scenario_name)
    hist_period = next((p for p in periods if p["period"] == "HIST"), None)
    if hist_period is None:
        if not periods:
            raise ValueError("No temperature periods available to compute WSDI.")
        print(
            "WARNING: No 'HIST' period found; falling back to first available period "
            f"'{periods[0]['period']}' ({periods[0]['start']}-{periods[0]['end']}) for testing."
        )
        hist_period = periods[0]

    print()
    print("   Building historical TX90p threshold")
    print(f"   Period: HIST ({hist_period['start']}-{hist_period['end']})")

    tx_hist = open_temperature_file(
        nc_path=hist_period["path"],
        start_year=hist_period["start"],
        end_year=hist_period["end"],
        drop_leap_day=drop_leap_day,
    )

    threshold_doy = build_smoothed_percentile_threshold(
        tx_da=tx_hist,
        percentile=percentile,
        window=window,
    )

    print("   Threshold dims:", threshold_doy.dims)

    threshold_df = threshold_to_dataframe(threshold_doy)
    threshold_df.to_csv(scenario_out_dir / "TX_90th_percentile_by_dayofyear.csv")
    threshold_df.to_csv(
        scenario_out_dir / "TX_90th_percentile_by_dayofyear.txt", sep="\t"
    )

    threshold_ds = xr.Dataset({"TX90p_threshold": threshold_doy})
    save_netcdf_compressed(
        threshold_ds,
        scenario_out_dir / "TX_90th_percentile_by_dayofyear.nc",
    )
    threshold_ds.close()

    print("   Saved TX90p threshold climatology.")

    wsdi_list = []
    used_periods = []

    for p in periods:
        period_label = p["period"]
        start_year = p["start"]
        end_year = p["end"]
        nc_path = p["path"]

        print()
        print(f"   Period: {period_label} ({start_year}-{end_year})")

        if not nc_path.exists():
            message = (
                f"Missing file for {scenario_name} / "
                f"{period_label} ({start_year}-{end_year}): {nc_path}"
            )
            if require_all_periods:
                raise FileNotFoundError(message)
            print(message)
            print("   Skipping this period.")
            continue

        tx = open_temperature_file(
            nc_path=nc_path,
            start_year=start_year,
            end_year=end_year,
            drop_leap_day=drop_leap_day,
        )

        wsdi_annual = compute_wsdi_with_threshold(
            tx=tx,
            threshold_doy=threshold_doy,
            min_run=min_run,
        )

        wsdi_list.append(wsdi_annual.load())
        used_periods.append(p)
        tx.close()

    if not used_periods:
        raise ValueError(f"No periods were processed for {scenario_name}.")

    wsdi_all = combine_dataarrays(wsdi_list)
    wsdi_ts = spatial_mean_over_non_year_dims(wsdi_all)

    years = wsdi_ts["year"].values
    period_col = [period_for_year(y, used_periods) for y in years]

    df_wsdi = pd.DataFrame(
        {
            "Year": years,
            "Period": period_col,
            "WSDI": wsdi_ts.values,
        }
    )

    out_csv = scenario_out_dir / "WSDI_annual_spatial_mean.csv"
    out_txt = scenario_out_dir / "WSDI_annual_spatial_mean.txt"

    df_wsdi.to_csv(out_csv, index=False)
    df_wsdi.to_csv(out_txt, sep="\t", index=False)

    print()
    print("Saved WSDI spatial mean:")
    print("   -", out_csv)
    print("   -", out_txt)

    wsdi_points_df = annual_points_to_dataframe(wsdi_all, used_periods)

    out_points_csv = scenario_out_dir / "WSDI_annual_by_point.csv"
    out_points_txt = scenario_out_dir / "WSDI_annual_by_point.txt"

    wsdi_points_df.to_csv(out_points_csv)
    wsdi_points_df.to_csv(out_points_txt, sep="\t")

    print("Saved WSDI by-point:")
    print("   -", out_points_csv)
    print("   -", out_points_txt)

    out_ds = xr.Dataset(
        {
            "WSDI": wsdi_all,
            "TX90p_threshold": threshold_doy,
        }
    )
    out_ds.attrs["scenario"] = scenario_name
    out_ds.attrs["periods"] = ", ".join(
        [f"{p['period']} ({p['start']}-{p['end']})" for p in used_periods]
    )
    out_ds.attrs["description"] = (
        "WSDI computed using historical TX90p threshold. "
        "WSDI is annual count of days in periods of at least 6 consecutive days "
        "with daily maximum temperature above the historical 90th percentile."
    )

    out_nc = scenario_out_dir / "WSDI_annual_by_gridpoint.nc"
    save_netcdf_compressed(out_ds, out_nc)
    out_ds.close()

    print("Saved NetCDF:")
    print("   -", out_nc)

    print()
    print("Diagnostics")
    print("Years:", int(years[0]), "->", int(years[-1]), "| count:", len(years))
    print(
        "Periods used:",
        ", ".join([f"{p['period']} ({p['start']}-{p['end']})" for p in used_periods]),
    )
    print(
        "WSDI min/max:",
        float(np.nanmin(wsdi_ts.values)),
        float(np.nanmax(wsdi_ts.values)),
    )
    print("Mean WSDI:", float(np.nanmean(wsdi_ts.values)))

    tx_hist.close()
    threshold_doy.close()
    wsdi_all.close()

    print()
    print("Done.")
    print("Outputs saved under:", out_root.resolve())


if __name__ == "__main__":
    main()
