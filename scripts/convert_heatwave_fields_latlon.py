from pathlib import Path
import numpy as np
import pandas as pd
import xarray as xr


def scenario_suffix(scenario: str) -> str:
    mapping = {"rcp_4.5": "rcp_45", "rcp_8.5": "rcp_85"}
    return mapping.get(scenario, scenario.replace(".", "").replace("-", "_"))


def rename_cdd_cooling_to_cdd(ds: xr.Dataset) -> xr.Dataset:
    if "CDD_cooling" in ds.data_vars:
        ds = ds.rename({"CDD_cooling": "CDD"})
        ds["CDD"].attrs["long_name"] = "Annual Cooling Degree Days"
        ds["CDD"].attrs.setdefault("units", "C day/year")
    return ds


def convert_dataset(ds: xr.Dataset) -> xr.Dataset:
    if "year" in ds.dims:
        time_values = pd.to_datetime([f"{int(y)}-01-01" for y in ds["year"].values])
        time_dim = "year"
    elif "time" in ds.dims:
        time_values = pd.to_datetime(ds["time"].values)
        time_dim = "time"
    else:
        raise ValueError("Dataset must contain a 'year' or 'time' dimension.")

    if "lat" in ds.dims and "lon" in ds.dims:
        out_vars = {}
        for var in ds.data_vars:
            if var == "spatial_ref" or time_dim not in ds[var].dims:
                continue
            da = ds[var].rename({time_dim: "time"}) if time_dim != "time" else ds[var]
            out_vars[var] = da.assign_coords(time=time_values).transpose("time", "lat", "lon")
        out_ds = xr.Dataset(out_vars).assign_coords(
            time=time_values,
            lat=ds["lat"].values,
            lon=ds["lon"].values,
        )
    else:
        point_dim = "points" if "points" in ds.dims else "point" if "point" in ds.dims else None
        if point_dim is None:
            raise ValueError(f"Expected lat/lon or points/point dims, got {dict(ds.sizes)}")

        lat_src = ds.coords.get("lat", ds.data_vars.get("lat", ds.coords.get("latitude", ds.data_vars.get("latitude"))))
        lon_src = ds.coords.get("lon", ds.data_vars.get("lon", ds.coords.get("longitude", ds.data_vars.get("longitude"))))
        if lat_src is None or lon_src is None:
            raise ValueError("Missing lat/latitude or lon/longitude coordinates.")

        lat_vals = np.asarray(lat_src.values).ravel()
        lon_vals = np.asarray(lon_src.values).ravel()
        n_points = ds.sizes[point_dim]
        if len(lat_vals) != n_points or len(lon_vals) != n_points:
            raise ValueError(f"Coordinate length mismatch: lat={len(lat_vals)}, lon={len(lon_vals)}, points={n_points}")

        unique_lats = np.unique(lat_vals)
        unique_lons = np.unique(lon_vals)
        out_vars = {}

        for var in ds.data_vars:
            if var in {"lat", "lon", "latitude", "longitude", "spatial_ref"}:
                continue
            da = ds[var]
            if time_dim not in da.dims or point_dim not in da.dims:
                continue
            vals = da.transpose(time_dim, point_dim).values
            grid = np.full((len(time_values), len(unique_lats), len(unique_lons)), np.nan, dtype=np.float32)

            for i in range(n_points):
                lat_idx = np.flatnonzero(np.isclose(unique_lats, lat_vals[i]))
                lon_idx = np.flatnonzero(np.isclose(unique_lons, lon_vals[i]))
                if len(lat_idx) == 0 or len(lon_idx) == 0:
                    raise ValueError(f"Could not map point {i} ({lat_vals[i]}, {lon_vals[i]}) to grid.")
                grid[:, lat_idx[0], lon_idx[0]] = vals[:, i]

            out_vars[var] = xr.DataArray(
                grid,
                coords={"time": time_values, "lat": unique_lats, "lon": unique_lons},
                dims=("time", "lat", "lon"),
                name=var,
                attrs=dict(da.attrs),
            )
        out_ds = xr.Dataset(out_vars)

    out_ds = rename_cdd_cooling_to_cdd(out_ds)

    out_ds["time"].attrs.update({"standard_name": "time", "long_name": "time"})
    out_ds["lat"].attrs.update({"standard_name": "latitude", "long_name": "latitude", "units": "degrees_north"})
    out_ds["lon"].attrs.update({"standard_name": "longitude", "long_name": "longitude", "units": "degrees_east"})
    out_ds["spatial_ref"] = xr.DataArray(
        0,
        attrs={
            "grid_mapping_name": "latitude_longitude",
            "epsg_code": "EPSG:4326",
            "spatial_ref": "EPSG:4326",
            "semi_major_axis": 6378137.0,
            "inverse_flattening": 298.257223563,
            "longitude_of_prime_meridian": 0.0,
        },
    )
    for var in out_ds.data_vars:
        if var != "spatial_ref":
            out_ds[var].attrs["grid_mapping"] = "spatial_ref"

    prev_history = ds.attrs.get("history", "")
    out_ds.attrs = dict(ds.attrs)
    out_ds.attrs["Conventions"] = "CF-1.8"
    step_note = "converted from year/points to time/lat/lon; CDD_cooling renamed to CDD"
    out_ds.attrs["history"] = f"{prev_history}; {step_note}".lstrip("; ")
    if "description" in out_ds.attrs:
        out_ds.attrs["description"] = out_ds.attrs["description"].replace("CDD_cooling", "CDD")
    return out_ds


def run_from_snakemake(snakemake) -> None:
    scenario = snakemake.wildcards.scenario
    suffix = scenario_suffix(scenario)
    for in_file, out_file in zip(snakemake.input, snakemake.output):
        in_path = Path(in_file)
        out_path = Path(out_file)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with xr.open_dataset(in_path, decode_times=True) as ds:
            out_ds = convert_dataset(ds)
            encoding = {
                var: {"zlib": True, "complevel": 4, "dtype": "float32"}
                for var in out_ds.data_vars
                if var != "spatial_ref"
            }
            out_ds.to_netcdf(out_path, encoding=encoding)
            out_ds.close()


if "snakemake" in globals():
    run_from_snakemake(snakemake)