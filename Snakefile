import os
from dotenv import load_dotenv

# Load secrets from the .env file
load_dotenv()

# Load standard configuration file
configfile: "config/config.yaml"

# Inject the secrets into the config so scripts can access them uniformly
config["cds_url"] = os.getenv("CDSAPI_URL")
config["cds_key"] = os.getenv("CDSAPI_KEY")

# Include modular rule files
include: "rules/download_crop.smk"


def _heatwave_period_tags() -> list[str]:
    hw_cfg = config.get("heatwave_indices", {})
    if hw_cfg.get("period_tags"):
        return list(hw_cfg["period_tags"])
    if config.get("include_historical", False):
        return [str(hw_cfg.get("hist_tag", "hist"))]
    return [str(s) for s in config.get("selected_scenarios", ["hist"])]


def _heatwave_period_scenarios() -> list[str]:
    hw_periods_cfg = config.get("heatwave_periods", {})
    scenarios_map = hw_periods_cfg.get("scenarios", {})
    if isinstance(scenarios_map, dict) and scenarios_map:
        return [str(s) for s in scenarios_map.keys()]
    return [str(s) for s in config.get("selected_scenarios", [])]


def _heatwave_latlon_suffix(scenario: str) -> str:
    return {
        "rcp_4.5": "rcp_45",
        "rcp_8.5": "rcp_85",
    }.get(scenario, scenario.replace(".", "").replace("-", "_"))


def _heatwave_compare_context() -> dict:
    hw_cfg = config.get("heatwave_periods", {})
    ts_cfg = config.get("heatwave_timeseries_cdd_humidex_wbgt", {})
    cmp_cfg = config.get("heatwave_compare_cdd_humidex_wbgt", {})
    colors = config.get("scenario_colours", {})
    suffixes = ts_cfg.get("scenario_suffixes", {})

    out_root = ts_cfg.get(
        "out_root",
        hw_cfg.get("out_root", config.get("merged_out_dir", "output_final_merged")),
    )
    in_folder = ts_cfg.get("out_folder_name", "timeseries_plots_CDD_HUMIDEX_WBGT")
    in_stem = ts_cfg.get("combined_stem", "CDD_HUMIDEX_WBGT_timeseries")
    indices = list(ts_cfg.get("files", {"CDD": {}, "HUMIDEX": {}, "WBGT": {}}).keys())

    s45, s85 = "rcp_4.5", "rcp_8.5"
    return {
        "out_root": out_root,
        "in_folder": in_folder,
        "in_stem": in_stem,
        "indices": indices,
        "s45": s45,
        "s85": s85,
        "suf45": suffixes.get(s45, "rcp_45"),
        "suf85": suffixes.get(s85, "rcp_85"),
        "color45": cmp_cfg.get("color_45", colors.get(s45, "blue")),
        "color85": cmp_cfg.get("color_85", colors.get(s85, "red")),
        "out_folder": cmp_cfg.get(
            "out_folder_name", "timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars"
        ),
        "combined_stem": cmp_cfg.get(
            "combined_stem", "CDD_HUMIDEX_WBGT_two_scenarios_all"
        ),
        "save_png": bool(cmp_cfg.get("save_png", True)),
        "label_45": cmp_cfg.get("label_45", "Historical + RCP 4.5"),
        "label_85": cmp_cfg.get("label_85", "Historical + RCP 8.5"),
        "barmode": cmp_cfg.get("barmode", "group"),
        "plot_width": int(ts_cfg.get("plot_width", 1100)),
        "plot_height": int(ts_cfg.get("plot_height", 500)),
        "plot_scale": float(ts_cfg.get("plot_scale", 2.0)),
        "source_annotation": ts_cfg.get(
            "source_annotation", "Source: annual spatial mean from converted NetCDFs"
        ),
    }


# Define the top-level target rule
def get_all_outputs(wildcards):
    outputs = []
    start_year = config["start_year"]
    end_year = config["end_year"]
    period_start = (
        config.get("hist_start_year", start_year)
        if config.get("include_historical", False)
        else start_year
    )
    period_end = (
        config.get("hist_end_year", end_year)
        if config.get("include_historical", False)
        else end_year
    )

    comb_cfg = config["combine_indices"]
    merged_dir = config["merged_out_dir"]
    comb_dir = comb_cfg["out_folder_name"]
    comb_txt = comb_cfg["out_txt_name"]
    comb_csv = comb_cfg["out_csv_name"]

    for scenario in config["selected_scenarios"]:
        for var in config["cds_variables"]:
            agg_type = "sum" if var == "mean_precipitation_flux" else "mean"
            outputs.append(
                f"output_final_merged/{scenario}/annual_{agg_type}_{var}-{start_year}-{end_year}_{scenario}.nc"
            )
            outputs.append(
                f"output_cropped_{scenario}/annual_{agg_type}_{var}-{period_start}-{period_end}_{scenario}.nc"
            )

        outputs.extend([
            f"output_final_merged/{scenario}/annual_timeseries_spatial_mean.csv",
            f"output_final_merged/{scenario}/annual_timeseries_spatial_mean.txt",
            f"output_final_merged/{scenario}/annual_timeseries_spatial_mean.nc",
            f"output_final_merged/{scenario}/timeseries_plots/all_variables_timeseries.txt",
            f"output_final_merged/{scenario}/tx_indices/annual_temp_indices_spatial_mean.csv",
            f"output_final_merged/{scenario}/tx_indices/annual_temp_indices_spatial_mean.txt",
            f"output_final_merged/{scenario}/tx_indices/SU_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/tx_indices/SU_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/tx_indices/HD_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/tx_indices/HD_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/tx_indices/TR_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/tx_indices/TR_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/tx_indices/SU_annual_by_point.csv",
            f"output_final_merged/{scenario}/tx_indices/SU_annual_by_point.txt",
            f"output_final_merged/{scenario}/tx_indices/HD_annual_by_point.csv",
            f"output_final_merged/{scenario}/tx_indices/HD_annual_by_point.txt",
            f"output_final_merged/{scenario}/tx_indices/TR_annual_by_point.csv",
            f"output_final_merged/{scenario}/tx_indices/TR_annual_by_point.txt",
            f"output_final_merged/{scenario}/tx_indices/annual_temp_indices_by_gridpoint.nc",
            f"output_final_merged/{scenario}/precip_indices/annual_precip_indices_spatial_mean.csv",
            f"output_final_merged/{scenario}/precip_indices/annual_precip_indices_spatial_mean.txt",
            f"output_final_merged/{scenario}/precip_indices/Rx5day_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/precip_indices/Rx5day_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/precip_indices/R20mm_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/precip_indices/R20mm_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/precip_indices/CDD_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/precip_indices/CDD_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/precip_indices/Rx5day_annual_by_point.csv",
            f"output_final_merged/{scenario}/precip_indices/Rx5day_annual_by_point.txt",
            f"output_final_merged/{scenario}/precip_indices/R20mm_annual_by_point.csv",
            f"output_final_merged/{scenario}/precip_indices/R20mm_annual_by_point.txt",
            f"output_final_merged/{scenario}/precip_indices/CDD_annual_by_point.csv",
            f"output_final_merged/{scenario}/precip_indices/CDD_annual_by_point.txt",
            f"output_final_merged/{scenario}/precip_indices/annual_precip_indices_by_gridpoint.nc",
            f"output_final_merged/{scenario}/wsdi_indices/TX_90th_percentile_by_dayofyear.csv",
            f"output_final_merged/{scenario}/wsdi_indices/TX_90th_percentile_by_dayofyear.txt",
            f"output_final_merged/{scenario}/wsdi_indices/TX_90th_percentile_by_dayofyear.nc",
            f"output_final_merged/{scenario}/wsdi_indices/WSDI_annual_spatial_mean.csv",
            f"output_final_merged/{scenario}/wsdi_indices/WSDI_annual_spatial_mean.txt",
            f"output_final_merged/{scenario}/wsdi_indices/WSDI_annual_by_point.csv",
            f"output_final_merged/{scenario}/wsdi_indices/WSDI_annual_by_point.txt",
            f"output_final_merged/{scenario}/wsdi_indices/WSDI_annual_by_gridpoint.nc",
        ])

        outputs.extend([
            f"{merged_dir}/{scenario}/{comb_dir}/{comb_txt}",
            f"{merged_dir}/{scenario}/{comb_dir}/{comb_csv}",
        ])

    if config.get("selected_scenarios"):
        outputs.append(
            "output_final_merged/timeseries_plots_selected_scenarios_bars/all_variables_timeseries_selected_scenarios.txt"
        )

    if len(config.get("selected_scenarios", [])) >= 2:
        outputs.extend([
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_HD_TR_two_scenarios_all.csv",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_HD_TR_two_scenarios_all.txt",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_two_scenarios.png",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/HD_two_scenarios.png",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/TR_two_scenarios.png",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_two_scenarios.txt",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/HD_two_scenarios.txt",
            "output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/TR_two_scenarios.txt",
        ])

        precip_bar_dir = "output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars"
        outputs.extend([
            f"{precip_bar_dir}/precip_indices_two_scenarios_all.csv",
            f"{precip_bar_dir}/precip_indices_two_scenarios_all.txt",
            f"{precip_bar_dir}/Rx5day_two_scenarios.png",
            f"{precip_bar_dir}/R20mm_two_scenarios.png",
            f"{precip_bar_dir}/CDD_two_scenarios.png",
            f"{precip_bar_dir}/Rx5day_two_scenarios.txt",
            f"{precip_bar_dir}/R20mm_two_scenarios.txt",
            f"{precip_bar_dir}/CDD_two_scenarios.txt",
        ])

    # Cell 16: Heatwave indices (enabled when include_heatwave_indices is True in config)
    if config.get("include_heatwave_indices", False):
        hw_root = config.get("heatwave_indices", {}).get(
            "out_dir", "output_cropped/heatwave_output_1_3"
        )
        for tag in _heatwave_period_tags():
            outputs.extend([
                f"{hw_root}/annual_heatwave_output_1_3_spatial_mean_{tag}.csv",
                f"{hw_root}/annual_heatwave_output_1_3_spatial_mean_{tag}.txt",
                f"{hw_root}/annual_heatwave_output_1_3_spatial_mean_{tag}.nc",
                f"{hw_root}/annual_heatwave_output_1_3_fields_{tag}.nc",
                f"{hw_root}/CDD_annual_spatial_mean_{tag}.csv",
                f"{hw_root}/CDD_annual_spatial_mean_{tag}.txt",
                f"{hw_root}/CDD_annual_{tag}.nc",
                f"{hw_root}/CDD_annual_spatial_mean_{tag}.nc",
                f"{hw_root}/HUMIDEX_annual_spatial_mean_{tag}.csv",
                f"{hw_root}/HUMIDEX_annual_spatial_mean_{tag}.txt",
                f"{hw_root}/HUMIDEX_annual_{tag}.nc",
                f"{hw_root}/HUMIDEX_annual_spatial_mean_{tag}.nc",
                f"{hw_root}/WBGT_simple_annual_spatial_mean_{tag}.csv",
                f"{hw_root}/WBGT_simple_annual_spatial_mean_{tag}.txt",
                f"{hw_root}/CDD_annual_by_point_{tag}.csv",
                f"{hw_root}/CDD_annual_by_point_{tag}.txt",
                f"{hw_root}/HUMIDEX_annual_by_point_{tag}.csv",
                f"{hw_root}/HUMIDEX_annual_by_point_{tag}.txt",
                f"{hw_root}/WBGT_simple_annual_by_point_{tag}.csv",
                f"{hw_root}/WBGT_simple_annual_by_point_{tag}.txt",
            ])

    # Cell 17: Multi-period heatwave indices (enabled when include_heatwave_periods is True in config)
    if config.get("include_heatwave_periods", False):
        out_root = config.get("heatwave_periods", {}).get(
            "out_root", "output_final_merged"
        )
        for scenario in _heatwave_period_scenarios():
            hw_dir = f"{out_root}/{scenario}/heatwave_output_1_3"
            outputs.extend([
                f"{hw_dir}/annual_heatwave_output_1_3_spatial_mean.csv",
                f"{hw_dir}/annual_heatwave_output_1_3_spatial_mean.txt",
                f"{hw_dir}/CDD_cooling_annual_spatial_mean.csv",
                f"{hw_dir}/CDD_cooling_annual_spatial_mean.txt",
                f"{hw_dir}/HUMIDEX_annual_spatial_mean.csv",
                f"{hw_dir}/HUMIDEX_annual_spatial_mean.txt",
                f"{hw_dir}/WBGT_simple_annual_spatial_mean.csv",
                f"{hw_dir}/WBGT_simple_annual_spatial_mean.txt",
                f"{hw_dir}/annual_heatwave_output_1_3_fields.nc",
                f"{hw_dir}/CDD_cooling_annual_fields.nc",
                f"{hw_dir}/HUMIDEX_annual_fields.nc",
                f"{hw_dir}/WBGT_simple_annual_fields.nc",
                f"{hw_dir}/annual_heatwave_output_1_3_spatial_mean.nc",
                f"{hw_dir}/CDD_cooling_annual_spatial_mean.nc",
                f"{hw_dir}/HUMIDEX_annual_spatial_mean.nc",
                f"{hw_dir}/WBGT_simple_annual_spatial_mean.nc",
                f"{hw_dir}/CDD_cooling_annual_by_point.csv",
                f"{hw_dir}/CDD_cooling_annual_by_point.txt",
                f"{hw_dir}/HUMIDEX_annual_by_point.csv",
                f"{hw_dir}/HUMIDEX_annual_by_point.txt",
                f"{hw_dir}/WBGT_simple_annual_by_point.csv",
                f"{hw_dir}/WBGT_simple_annual_by_point.txt",
            ])

    # Cell 18: Standard time/lat/lon heatwave field NetCDFs (enabled when include_heatwave_latlon is True)
    if config.get("include_heatwave_latlon", False):
        hw_cfg = config.get("heatwave_periods", {})
        out_root = hw_cfg.get("out_root", "output_final_merged")
        out_folder = hw_cfg.get("out_folder_name", "heatwave_output_1_3")
        field_stems = [
            "annual_heatwave_output_1_3_fields",
            "CDD_cooling_annual_fields",
            "HUMIDEX_annual_fields",
            "WBGT_simple_annual_fields",
        ]
        for scenario in _heatwave_period_scenarios():
            suffix = _heatwave_latlon_suffix(scenario)
            hw_dir = f"{out_root}/{scenario}/{out_folder}"
            for stem in field_stems:
                outputs.append(f"{hw_dir}/{stem}_latlon_{suffix}.nc")

    # Cell 19: Annual spatial-mean time series for CDD, HUMIDEX, WBGT
    if config.get("include_heatwave_timeseries_cdd_humidex_wbgt", False):
        hw_cfg = config.get("heatwave_periods", {})
        ts_cfg = config.get("heatwave_timeseries_cdd_humidex_wbgt", {})

        out_root = ts_cfg.get("out_root", hw_cfg.get("out_root", "output_final_merged"))
        out_folder = ts_cfg.get("out_folder_name", "timeseries_plots_CDD_HUMIDEX_WBGT")
        combined_stem = ts_cfg.get("combined_stem", "CDD_HUMIDEX_WBGT_timeseries")
        save_png = bool(ts_cfg.get("save_png", True))
        suffix_overrides = ts_cfg.get("scenario_suffixes", {})
        files_cfg = ts_cfg.get(
            "files",
            {
                "CDD": {},
                "HUMIDEX": {},
                "WBGT": {},
            },
        )

        for scenario in _heatwave_period_scenarios():
            if isinstance(suffix_overrides, dict) and scenario in suffix_overrides:
                suffix = str(suffix_overrides[scenario])
            else:
                suffix = _heatwave_latlon_suffix(scenario)

            ts_dir = f"{out_root}/{scenario}/{out_folder}"
            outputs.extend([
                f"{ts_dir}/{combined_stem}_{suffix}.txt",
                f"{ts_dir}/{combined_stem}_{suffix}.csv",
            ])
            for idx in files_cfg.keys():
                outputs.append(f"{ts_dir}/{idx}_timeseries_{suffix}.txt")
                if save_png:
                    outputs.append(f"{ts_dir}/{idx}_timeseries_{suffix}.png")

    # Cell 20: Two-scenario comparison for CDD, HUMIDEX, WBGT
    if config.get("include_heatwave_compare_cdd_humidex_wbgt", False):
        ctx = _heatwave_compare_context()
        cmp_dir = f"{ctx['out_root']}/{ctx['out_folder']}"
        outputs.extend([
            f"{cmp_dir}/{ctx['combined_stem']}.txt",
            f"{cmp_dir}/{ctx['combined_stem']}.csv",
        ])
        for idx in ctx["indices"]:
            outputs.append(f"{cmp_dir}/{idx}_two_scenarios.txt")
            if ctx["save_png"]:
                outputs.append(f"{cmp_dir}/{idx}_two_scenarios.png")

    return outputs


rule all:
    input:
        get_all_outputs