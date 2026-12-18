from pathlib import Path

PERIOD_START = (
    config.get("hist_start_year", config["start_year"])
    if config.get("include_historical", False)
    else config["start_year"]
)
PERIOD_END = (
    config.get("hist_end_year", config["end_year"])
    if config.get("include_historical", False)
    else config["end_year"]
)
TEMPORAL = config.get("temporal", "daily_mean")

INCLUDE_HISTORICAL = bool(config.get("include_historical", False))
HIST_START_YEAR = int(config.get("hist_start_year", config["start_year"]))
HIST_END_YEAR = int(config.get("hist_end_year", config["end_year"]))
REQUIRE_ALL_PERIODS = bool(config.get("require_all_periods", True))
FUTURE_PERIODS = config.get(
    "future_periods",
    [{"period": "P1", "start": config["start_year"], "end": config["end_year"]}],
)
SCENARIO_DIRS = {
    scen: config.get("scenarios", {}).get(scen, {}).get("out_dir", f"output_cropped_{scen}")
    for scen in config["selected_scenarios"]
}


def _tx_indices_inputs_for_scenario(scenario: str) -> list:
    paths = []
    scen_dir = SCENARIO_DIRS.get(scenario, f"output_cropped_{scenario}")
    scen_suffix = scenario.replace(".", "")

    if INCLUDE_HISTORICAL:
        paths.append(
            f"output_cropped/maximum_2m_temperature_in_the_last_24_hours-{HIST_START_YEAR}-{HIST_END_YEAR}.nc"
        )
        paths.append(
            f"output_cropped/minimum_2m_temperature_in_the_last_24_hours-{HIST_START_YEAR}-{HIST_END_YEAR}.nc"
        )

    for future in FUTURE_PERIODS:
        f_start = future["start"]
        f_end = future["end"]
        nested_tx = Path(scen_dir) / scenario / f"maximum_2m_temperature_in_the_last_24_hours-{f_start}-{f_end}.nc"
        nested_tn = Path(scen_dir) / scenario / f"minimum_2m_temperature_in_the_last_24_hours-{f_start}-{f_end}.nc"
        flat_tx = Path(scen_dir) / f"maximum_2m_temperature_in_the_last_24_hours-{f_start}-{f_end}_{scen_suffix}.nc"
        flat_tn = Path(scen_dir) / f"minimum_2m_temperature_in_the_last_24_hours-{f_start}-{f_end}_{scen_suffix}.nc"

        paths.append(str(nested_tx) if nested_tx.exists() else str(flat_tx))
        paths.append(str(nested_tn) if nested_tn.exists() else str(flat_tn))

    return paths

def get_wsdi_inputs(wildcards):
    scenario = wildcards.scenario
    tx_prefix = config.get("tx_filename", "maximum_2m_temperature_in_the_last_24_hours")
    scenario_cfg = config.get("scenarios", {}).get(scenario, {})
    scenario_out_dir = scenario_cfg.get("out_dir", f"output_cropped_{scenario}")

    inputs = []
    if config.get("include_historical", False):
        hist_dir = config.get("hist_dir", "output_cropped")
        hist_start = int(config.get("hist_start_year", config["start_year"]))
        hist_end = int(config.get("hist_end_year", config["end_year"]))
        inputs.append(f"{hist_dir}/{tx_prefix}_{hist_start}_{hist_end}_CROPPED.nc")

    future_periods = config.get(
        "future_periods",
        [{"period": "P1", "start": int(config["start_year"]), "end": int(config["end_year"])}],
    )
    for p in future_periods:
        start = int(p["start"])
        end = int(p["end"])
        inputs.append(
            f"{scenario_out_dir}/{scenario}/{tx_prefix}_{start}_{end}_CROPPED.nc"
        )

    return inputs

rule download_crop:
    output:
        out_nc = "{out_dir}/{scenario}/{variable}_{year_start}_{year_end}_CROPPED.nc"
    params:
        work_dir = lambda wc: config["scenarios"][wc.scenario]["work_dir"]
    script:
        "../scripts/download_and_crop.py"
 
rule merge_cropped_to_final:
    input:
        cropped_nc = "{out_dir}/{scenario}/{variable}_{year_start}_{year_end}_CROPPED.nc"
    output:
        final_nc = "{out_dir}/{scenario}/{variable}-{year_start}-{year_end}.nc"
    wildcard_constraints:
        variable = "((?!annual_)[a-z0-9_]+)"  # Prevents matching annual prefixed names
    script:
        "../scripts/merge_cropped_files.py"
 
rule annual_aggregate:
    input:
        nc_file = "{out_dir}/{scenario}/{variable}-{year_start}-{year_end}.nc"
    output:
        annual_nc = "{out_dir}/{scenario}/annual_{agg_type}_{variable}-{year_start}-{year_end}.nc"
    wildcard_constraints:
        variable = "[a-z0-9_]+",
        agg_type = "sum|mean",
        year_start = "\\d{4}",
        year_end = "\\d{4}"  # Prevents year_end from eating scenario suffixes like _rcp_4.5
    script:
        "../scripts/annual_aggregate.py"
 
rule merge_historical_and_scenarios:
    input:
        annual_nc = "output_cropped_{scenario}/{scenario}/annual_{agg_type}_{variable}-{year_start}-{year_end}.nc"
    output:
        final_nc = "output_final_merged/{scenario}/annual_{agg_type}_{variable}-{year_start}-{year_end}_{scenario}.nc"
    wildcard_constraints:
        agg_type = "sum|mean",
        variable = "[a-z0-9_]+",
        year_start = "\\d{4}",
        year_end = "\\d{4}"
    params:
        scenario_dir = lambda wc: f"output_cropped_{wc.scenario}",
        hist_dir = "output_cropped"
    script:
        "../scripts/merge_historical_and_scenarios.py"
 
rule annual_spatial_mean:
    input:
        lambda wc: [
            f"output_final_merged/{wc.scenario}/annual_{'sum' if var == 'mean_precipitation_flux' else 'mean'}_{var}-{config['start_year']}-{config['end_year']}_{wc.scenario}.nc"
            for var in config["cds_variables"]
        ]
    output:
        csv="output_final_merged/{scenario}/annual_timeseries_spatial_mean.csv",
        txt="output_final_merged/{scenario}/annual_timeseries_spatial_mean.txt",
        nc="output_final_merged/{scenario}/annual_timeseries_spatial_mean.nc",
    script:
        "../scripts/annual_spatial_mean.py"

rule plot_annual_spatial_mean:
    input:
        csv="output_final_merged/{scenario}/annual_timeseries_spatial_mean.csv"
    output:
        all_txt="output_final_merged/{scenario}/timeseries_plots/all_variables_timeseries.txt"
    params:
        plot_kind=lambda wc: config.get("plot_kind", "bar")
    script:
        "../scripts/plot_annual_spatial_mean.py"

rule compare_annual_spatial_mean_scenarios:
    input:
        csvs=expand(
            "output_final_merged/{scenario}/annual_timeseries_spatial_mean.csv",
            scenario=config["selected_scenarios"],
        )
    output:
        all_txt="output_final_merged/timeseries_plots_selected_scenarios_bars/all_variables_timeseries_selected_scenarios.txt"
    params:
        root_dir="output_final_merged"
    script:
        "../scripts/compare_scenarios_spatial_mean.py"

rule annual_aggregate_cropped:
    input:
        nc_files=lambda wc: [
            f"output_cropped_{wc.scenario}/{wc.scenario}/{var}-{PERIOD_START}-{PERIOD_END}.nc"
            for var in config["cds_variables"]
        ],
    output:
        agg_files=[
            f"output_cropped_{{scenario}}/annual_{'sum' if var == 'mean_precipitation_flux' else 'mean'}_{var}-{PERIOD_START}-{PERIOD_END}_{{scenario}}.nc"
            for var in config["cds_variables"]
        ],
    params:
        precip_file=lambda wc: f"mean_precipitation_flux-{PERIOD_START}-{PERIOD_END}.nc",
        temporal=TEMPORAL,
    script:
        "../scripts/annual_aggregate_cropped.py"

rule calc_tx_indices:
    input:
        nc_files=lambda wc: _tx_indices_inputs_for_scenario(wc.scenario),
    output:
        combined_csv="output_final_merged/{scenario}/tx_indices/annual_temp_indices_spatial_mean.csv",
        combined_txt="output_final_merged/{scenario}/tx_indices/annual_temp_indices_spatial_mean.txt",
        su_csv="output_final_merged/{scenario}/tx_indices/SU_annual_spatial_mean.csv",
        su_txt="output_final_merged/{scenario}/tx_indices/SU_annual_spatial_mean.txt",
        hd_csv="output_final_merged/{scenario}/tx_indices/HD_annual_spatial_mean.csv",
        hd_txt="output_final_merged/{scenario}/tx_indices/HD_annual_spatial_mean.txt",
        tr_csv="output_final_merged/{scenario}/tx_indices/TR_annual_spatial_mean.csv",
        tr_txt="output_final_merged/{scenario}/tx_indices/TR_annual_spatial_mean.txt",
        su_pts_csv="output_final_merged/{scenario}/tx_indices/SU_annual_by_point.csv",
        su_pts_txt="output_final_merged/{scenario}/tx_indices/SU_annual_by_point.txt",
        hd_pts_csv="output_final_merged/{scenario}/tx_indices/HD_annual_by_point.csv",
        hd_pts_txt="output_final_merged/{scenario}/tx_indices/HD_annual_by_point.txt",
        tr_pts_csv="output_final_merged/{scenario}/tx_indices/TR_annual_by_point.csv",
        tr_pts_txt="output_final_merged/{scenario}/tx_indices/TR_annual_by_point.txt",
        nc="output_final_merged/{scenario}/tx_indices/annual_temp_indices_by_gridpoint.nc",
    params:
        selected_scenarios=lambda wc: [wc.scenario],
        include_historical=INCLUDE_HISTORICAL,
        hist_start_year=HIST_START_YEAR,
        hist_end_year=HIST_END_YEAR,
        future_periods=FUTURE_PERIODS,
        require_all_periods=REQUIRE_ALL_PERIODS,
        hist_dir="output_cropped",
        scenario_dirs=SCENARIO_DIRS,
        out_root="output_final_merged",
    script:
        "../scripts/calc_tx_indices.py"

rule compare_temp_indices_scenarios:
    input:
        rcp45_csv="output_final_merged/rcp_4.5/tx_indices/annual_temp_indices_spatial_mean.csv",
        rcp85_csv="output_final_merged/rcp_8.5/tx_indices/annual_temp_indices_spatial_mean.csv",
    params:
        out_dir="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars",
        scenarios=config.get("selected_scenarios", ["rcp_4.5", "rcp_8.5"]),
        colors=config.get("scenario_colors", {"rcp_4.5": "blue", "rcp_8.5": "red"}),
        indices=config.get("temp_indices", ["SU", "HD", "TR"]),
    output:
        combined_csv="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_HD_TR_two_scenarios_all.csv",
        combined_txt="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_HD_TR_two_scenarios_all.txt",
        su_png="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_two_scenarios.png",
        hd_png="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/HD_two_scenarios.png",
        tr_png="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/TR_two_scenarios.png",
        su_txt="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/SU_two_scenarios.txt",
        hd_txt="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/HD_two_scenarios.txt",
        tr_txt="output_final_merged/timeseries_plots_SU_HD_TR_two_scenarios_bars/TR_two_scenarios.txt",
    script:
        "../scripts/compare_temp_indices_scenarios.py"

rule calc_precip_indices:
    input:
        lambda wc: [
            f"output_cropped_{wc.scenario}/{wc.scenario}/mean_precipitation_flux_{p['start']}_{p['end']}_CROPPED.nc"
            for p in config.get("future_periods", [])
        ]
    output:
        combined_csv="output_final_merged/{scenario}/precip_indices/annual_precip_indices_spatial_mean.csv",
        combined_txt="output_final_merged/{scenario}/precip_indices/annual_precip_indices_spatial_mean.txt",
        rx5day_csv="output_final_merged/{scenario}/precip_indices/Rx5day_annual_spatial_mean.csv",
        rx5day_txt="output_final_merged/{scenario}/precip_indices/Rx5day_annual_spatial_mean.txt",
        r20mm_csv="output_final_merged/{scenario}/precip_indices/R20mm_annual_spatial_mean.csv",
        r20mm_txt="output_final_merged/{scenario}/precip_indices/R20mm_annual_spatial_mean.txt",
        cdd_csv="output_final_merged/{scenario}/precip_indices/CDD_annual_spatial_mean.csv",
        cdd_txt="output_final_merged/{scenario}/precip_indices/CDD_annual_spatial_mean.txt",
        rx5day_pts_csv="output_final_merged/{scenario}/precip_indices/Rx5day_annual_by_point.csv",
        rx5day_pts_txt="output_final_merged/{scenario}/precip_indices/Rx5day_annual_by_point.txt",
        r20mm_pts_csv="output_final_merged/{scenario}/precip_indices/R20mm_annual_by_point.csv",
        r20mm_pts_txt="output_final_merged/{scenario}/precip_indices/R20mm_annual_by_point.txt",
        cdd_pts_csv="output_final_merged/{scenario}/precip_indices/CDD_annual_by_point.csv",
        cdd_pts_txt="output_final_merged/{scenario}/precip_indices/CDD_annual_by_point.txt",
        annual_nc="output_final_merged/{scenario}/precip_indices/annual_precip_indices_by_gridpoint.nc",
    script:
        "../scripts/calc_precip_indices.py"

rule compare_precip_indices_two_scenarios:
    input:
        csv_45="output_final_merged/rcp_4.5/precip_indices/annual_precip_indices_spatial_mean.csv",
        csv_85="output_final_merged/rcp_8.5/precip_indices/annual_precip_indices_spatial_mean.csv",
    output:
        all_csv="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/precip_indices_two_scenarios_all.csv",
        all_txt="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/precip_indices_two_scenarios_all.txt",
        rx5day_png="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/Rx5day_two_scenarios.png",
        r20mm_png="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/R20mm_two_scenarios.png",
        cdd_png="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/CDD_two_scenarios.png",
        rx5day_txt="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/Rx5day_two_scenarios.txt",
        r20mm_txt="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/R20mm_two_scenarios.txt",
        cdd_txt="output_final_merged/timeseries_plots_precip_indices_two_scenarios_bars/CDD_two_scenarios.txt",
    script:
        "../scripts/compare_precip_indices_two_scenarios.py"

rule calc_wsdi:
    input:
        get_wsdi_inputs
    output:
        tx90p_csv="output_final_merged/{scenario}/wsdi_indices/TX_90th_percentile_by_dayofyear.csv",
        tx90p_txt="output_final_merged/{scenario}/wsdi_indices/TX_90th_percentile_by_dayofyear.txt",
        tx90p_nc="output_final_merged/{scenario}/wsdi_indices/TX_90th_percentile_by_dayofyear.nc",
        wsdi_mean_csv="output_final_merged/{scenario}/wsdi_indices/WSDI_annual_spatial_mean.csv",
        wsdi_mean_txt="output_final_merged/{scenario}/wsdi_indices/WSDI_annual_spatial_mean.txt",
        wsdi_point_csv="output_final_merged/{scenario}/wsdi_indices/WSDI_annual_by_point.csv",
        wsdi_point_txt="output_final_merged/{scenario}/wsdi_indices/WSDI_annual_by_point.txt",
        wsdi_grid_nc="output_final_merged/{scenario}/wsdi_indices/WSDI_annual_by_gridpoint.nc",
    script:
        "../scripts/calc_wsdi.py"

COMB_CFG = config["combine_indices"]
MERGED_DIR = config["merged_out_dir"]
COMB_DIR = COMB_CFG["out_folder_name"]
COMB_TXT = COMB_CFG["out_txt_name"]
COMB_CSV = COMB_CFG["out_csv_name"]


rule combine_climate_indices:
    input:
        f"{MERGED_DIR}/{{scenario}}/tx_indices/annual_temp_indices_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/tx_indices/SU_annual_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/tx_indices/HD_annual_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/tx_indices/TR_annual_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/precip_indices/annual_precip_indices_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/precip_indices/Rx5day_annual_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/precip_indices/R20mm_annual_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/precip_indices/CDD_annual_spatial_mean.txt",
        f"{MERGED_DIR}/{{scenario}}/wsdi_indices/WSDI_annual_spatial_mean.txt",
    output:
        txt=f"{MERGED_DIR}/{{scenario}}/{COMB_DIR}/{COMB_TXT}",
        csv=f"{MERGED_DIR}/{{scenario}}/{COMB_DIR}/{COMB_CSV}",
    params:
        base_dir=MERGED_DIR,
        index_folders=COMB_CFG["index_folders"],
        out_folder_name=COMB_DIR,
    script:
        "../scripts/combine_climate_indices.py"

rule calc_heatwave_indices:
    input:
        tx=f"output_cropped_{{period_tag}}/{{period_tag}}/{config['tx_filename']}-{config['start_year']}-{config['end_year']}.nc",
        rh=f"output_cropped_{{period_tag}}/{{period_tag}}/{config.get('calc_heatwave_indices', {}).get('rh_filename', '2m_relative_humidity')}-{config['start_year']}-{config['end_year']}.nc",
    output:
        combined_csv="output_cropped/heatwave_output_1_3/annual_heatwave_output_1_3_spatial_mean_{period_tag}.csv",
        combined_txt="output_cropped/heatwave_output_1_3/annual_heatwave_output_1_3_spatial_mean_{period_tag}.txt",
        combined_nc="output_cropped/heatwave_output_1_3/annual_heatwave_output_1_3_spatial_mean_{period_tag}.nc",
        fields_nc="output_cropped/heatwave_output_1_3/annual_heatwave_output_1_3_fields_{period_tag}.nc",
        cdd_csv="output_cropped/heatwave_output_1_3/CDD_annual_spatial_mean_{period_tag}.csv",
        cdd_txt="output_cropped/heatwave_output_1_3/CDD_annual_spatial_mean_{period_tag}.txt",
        cdd_nc="output_cropped/heatwave_output_1_3/CDD_annual_{period_tag}.nc",
        cdd_mean_nc="output_cropped/heatwave_output_1_3/CDD_annual_spatial_mean_{period_tag}.nc",
        humidex_csv="output_cropped/heatwave_output_1_3/HUMIDEX_annual_spatial_mean_{period_tag}.csv",
        humidex_txt="output_cropped/heatwave_output_1_3/HUMIDEX_annual_spatial_mean_{period_tag}.txt",
        humidex_nc="output_cropped/heatwave_output_1_3/HUMIDEX_annual_{period_tag}.nc",
        humidex_mean_nc="output_cropped/heatwave_output_1_3/HUMIDEX_annual_spatial_mean_{period_tag}.nc",
        wbgt_csv="output_cropped/heatwave_output_1_3/WBGT_simple_annual_spatial_mean_{period_tag}.csv",
        wbgt_txt="output_cropped/heatwave_output_1_3/WBGT_simple_annual_spatial_mean_{period_tag}.txt",
        cdd_pts_csv="output_cropped/heatwave_output_1_3/CDD_annual_by_point_{period_tag}.csv",
        cdd_pts_txt="output_cropped/heatwave_output_1_3/CDD_annual_by_point_{period_tag}.txt",
        humidex_pts_csv="output_cropped/heatwave_output_1_3/HUMIDEX_annual_by_point_{period_tag}.csv",
        humidex_pts_txt="output_cropped/heatwave_output_1_3/HUMIDEX_annual_by_point_{period_tag}.txt",
        wbgt_pts_csv="output_cropped/heatwave_output_1_3/WBGT_simple_annual_by_point_{period_tag}.csv",
        wbgt_pts_txt="output_cropped/heatwave_output_1_3/WBGT_simple_annual_by_point_{period_tag}.txt",
    params:
        out_dir=lambda wc, output: str(Path(output.combined_csv).parent),
        period_tag=lambda wc: wc.period_tag,
    script:
        "../scripts/calc_heatwave_indices.py"

def _heatwave_period_inputs(wildcards):
    hw = config.get("heatwave_periods", {})
    hist_dir = hw.get("hist_dir", "output_cropped")
    scen_cfg = hw.get("scenarios", {}).get(wildcards.scenario, {})
    crop_dir = scen_cfg.get("crop_dir", f"output_cropped_{wildcards.scenario}")
    tx_prefix = config.get("tx_filename", "maximum_2m_temperature_in_the_last_24_hours")
    rh_prefix = config.get("rh_filename", "2m_relative_humidity")

    files = []
    for p in scen_cfg.get("periods", []):
        base = hist_dir if p.get("use_hist_dir", False) else crop_dir
        start, end = p["start"], p["end"]
        files.append(f"{base}/{tx_prefix}-{start}-{end}.nc")
        files.append(f"{base}/{rh_prefix}-{start}-{end}.nc")
    return files


rule calc_heatwave_indices_periods:
    input:
        _heatwave_period_inputs,
    output:
        combined_csv="output_final_merged/{scenario}/heatwave_output_1_3/annual_heatwave_output_1_3_spatial_mean.csv",
        combined_txt="output_final_merged/{scenario}/heatwave_output_1_3/annual_heatwave_output_1_3_spatial_mean.txt",
        cdd_csv="output_final_merged/{scenario}/heatwave_output_1_3/CDD_cooling_annual_spatial_mean.csv",
        cdd_txt="output_final_merged/{scenario}/heatwave_output_1_3/CDD_cooling_annual_spatial_mean.txt",
        humidex_csv="output_final_merged/{scenario}/heatwave_output_1_3/HUMIDEX_annual_spatial_mean.csv",
        humidex_txt="output_final_merged/{scenario}/heatwave_output_1_3/HUMIDEX_annual_spatial_mean.txt",
        wbgt_csv="output_final_merged/{scenario}/heatwave_output_1_3/WBGT_simple_annual_spatial_mean.csv",
        wbgt_txt="output_final_merged/{scenario}/heatwave_output_1_3/WBGT_simple_annual_spatial_mean.txt",
        fields_nc="output_final_merged/{scenario}/heatwave_output_1_3/annual_heatwave_output_1_3_fields.nc",
        cdd_fields_nc="output_final_merged/{scenario}/heatwave_output_1_3/CDD_cooling_annual_fields.nc",
        humidex_fields_nc="output_final_merged/{scenario}/heatwave_output_1_3/HUMIDEX_annual_fields.nc",
        wbgt_fields_nc="output_final_merged/{scenario}/heatwave_output_1_3/WBGT_simple_annual_fields.nc",
        spatial_mean_nc="output_final_merged/{scenario}/heatwave_output_1_3/annual_heatwave_output_1_3_spatial_mean.nc",
        cdd_mean_nc="output_final_merged/{scenario}/heatwave_output_1_3/CDD_cooling_annual_spatial_mean.nc",
        humidex_mean_nc="output_final_merged/{scenario}/heatwave_output_1_3/HUMIDEX_annual_spatial_mean.nc",
        wbgt_mean_nc="output_final_merged/{scenario}/heatwave_output_1_3/WBGT_simple_annual_spatial_mean.nc",
        cdd_pts_csv="output_final_merged/{scenario}/heatwave_output_1_3/CDD_cooling_annual_by_point.csv",
        cdd_pts_txt="output_final_merged/{scenario}/heatwave_output_1_3/CDD_cooling_annual_by_point.txt",
        humidex_pts_csv="output_final_merged/{scenario}/heatwave_output_1_3/HUMIDEX_annual_by_point.csv",
        humidex_pts_txt="output_final_merged/{scenario}/heatwave_output_1_3/HUMIDEX_annual_by_point.txt",
        wbgt_pts_csv="output_final_merged/{scenario}/heatwave_output_1_3/WBGT_simple_annual_by_point.csv",
        wbgt_pts_txt="output_final_merged/{scenario}/heatwave_output_1_3/WBGT_simple_annual_by_point.txt",
    params:
        scenario=lambda wc: wc.scenario,
        out_dir=lambda wc, output: str(Path(output.combined_csv).parent),
    script:
        "../scripts/calc_heatwave_indices_periods.py"

HEATWAVE_FIELD_STEMS = [
    "annual_heatwave_output_1_3_fields",
    "CDD_cooling_annual_fields",
    "HUMIDEX_annual_fields",
    "WBGT_simple_annual_fields",
]

def _latlon_suffix(scenario: str) -> str:
    return {"rcp_4.5": "rcp_45", "rcp_8.5": "rcp_85"}.get(
        scenario, scenario.replace(".", "").replace("-", "_")
    )

def _latlon_suffix_wc(wildcards) -> str:
    return _latlon_suffix(wildcards.scenario)

rule convert_heatwave_fields_latlon:
    input:
        expand(
            "output_final_merged/{{scenario}}/heatwave_output_1_3/{stem}.nc",
            stem=HEATWAVE_FIELD_STEMS,
        ),
    params:
        expected_suffix=_latlon_suffix_wc,
    output:
        expand(
            "output_final_merged/{{scenario}}/heatwave_output_1_3/{stem}_latlon_{{suffix}}.nc",
            stem=HEATWAVE_FIELD_STEMS,
        ),
    wildcard_constraints:
        scenario=r"rcp_\d+\.\d+",
        suffix=r"rcp_\d+",
    script:
        "../scripts/convert_heatwave_fields_latlon.py"

_HW_TS_CFG = config.get("heatwave_timeseries_cdd_humidex_wbgt", {})
_HW_PERIODS_CFG = config.get("heatwave_periods", {})

_HW_TS_OUT_ROOT = _HW_TS_CFG.get(
    "out_root", _HW_PERIODS_CFG.get("out_root", "output_final_merged")
)
_HW_TS_TARGET_SUBDIR = _HW_TS_CFG.get(
    "target_subdir", _HW_PERIODS_CFG.get("out_folder_name", "heatwave_output_1_3")
)
_HW_TS_OUT_FOLDER = _HW_TS_CFG.get(
    "out_folder_name", "timeseries_plots_CDD_HUMIDEX_WBGT"
)
_HW_TS_COMBINED_STEM = _HW_TS_CFG.get(
    "combined_stem", "CDD_HUMIDEX_WBGT_timeseries"
)
_HW_TS_SAVE_PNG = bool(_HW_TS_CFG.get("save_png", True))
_HW_TS_SUFFIX_OVERRIDES = _HW_TS_CFG.get("scenario_suffixes", {})
_HW_TS_FILES_CFG = _HW_TS_CFG.get(
    "files",
    {
        "CDD": {"filename_stem": "CDD_cooling_annual_fields"},
        "HUMIDEX": {"filename_stem": "HUMIDEX_annual_fields"},
        "WBGT": {"filename_stem": "WBGT_simple_annual_fields"},
    },
)


def _hw_ts_suffix(scenario: str) -> str:
    if isinstance(_HW_TS_SUFFIX_OVERRIDES, dict) and scenario in _HW_TS_SUFFIX_OVERRIDES:
        return str(_HW_TS_SUFFIX_OVERRIDES[scenario])
    return _latlon_suffix(scenario)


def _hw_ts_inputs(wildcards):
    suffix = _hw_ts_suffix(wildcards.scenario)
    return [
        f"{_HW_TS_OUT_ROOT}/{wildcards.scenario}/{_HW_TS_TARGET_SUBDIR}/{info['filename_stem']}_latlon_{suffix}.nc"
        for info in _HW_TS_FILES_CFG.values()
    ]


_HW_TS_DIR_TPL = f"{_HW_TS_OUT_ROOT}/{{scenario}}/{_HW_TS_OUT_FOLDER}"
_HW_TS_OUTPUTS = [
    f"{_HW_TS_DIR_TPL}/{_HW_TS_COMBINED_STEM}_{{suffix}}.txt",
    f"{_HW_TS_DIR_TPL}/{_HW_TS_COMBINED_STEM}_{{suffix}}.csv",
] + [
    f"{_HW_TS_DIR_TPL}/{idx}_timeseries_{{suffix}}.txt"
    for idx in _HW_TS_FILES_CFG.keys()
] + (
    [
        f"{_HW_TS_DIR_TPL}/{idx}_timeseries_{{suffix}}.png"
        for idx in _HW_TS_FILES_CFG.keys()
    ]
    if _HW_TS_SAVE_PNG
    else []
)


rule calc_heatwave_timeseries_cdd_humidex_wbgt:
    input:
        _hw_ts_inputs,
    output:
        _HW_TS_OUTPUTS,
    wildcard_constraints:
        scenario=r"rcp_\d+\.\d+",
        suffix=r"rcp_\d+",
    script:
        "../scripts/calc_heatwave_timeseries_cdd_humidex_wbgt.py"

rule compare_heatwave_cdd_humidex_wbgt_scenarios:
    input:
        csv_45=lambda wc: (
            f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('scenario_45', 'rcp_4.5')}/"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('input_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT')}/"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('input_stem', 'CDD_HUMIDEX_WBGT_timeseries')}_"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('suffix_45', 'rcp_45')}.csv"
        ),
        csv_85=lambda wc: (
            f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('scenario_85', 'rcp_8.5')}/"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('input_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT')}/"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('input_stem', 'CDD_HUMIDEX_WBGT_timeseries')}_"
            f"{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('suffix_85', 'rcp_85')}.csv"
        ),
    output:
        combined_txt=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('combined_stem', 'CDD_HUMIDEX_WBGT_two_scenarios_all')}.txt",
        combined_csv=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('combined_stem', 'CDD_HUMIDEX_WBGT_two_scenarios_all')}.csv",
        cdd_txt=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/CDD_two_scenarios.txt",
        humidex_txt=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/HUMIDEX_two_scenarios.txt",
        wbgt_txt=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/WBGT_two_scenarios.txt",
        cdd_png=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/CDD_two_scenarios.png",
        humidex_png=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/HUMIDEX_two_scenarios.png",
        wbgt_png=f"{config.get('heatwave_timeseries_cdd_humidex_wbgt', {}).get('out_root', config.get('heatwave_periods', {}).get('out_root', 'output_final_merged'))}/{config.get('heatwave_compare_cdd_humidex_wbgt', {}).get('out_folder_name', 'timeseries_plots_CDD_HUMIDEX_WBGT_two_scenarios_bars')}/WBGT_two_scenarios.png",
    params:
        out_dir=lambda wc, output: str(Path(output.combined_csv).parent),
        combined_stem=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("combined_stem", "CDD_HUMIDEX_WBGT_two_scenarios_all"),
        indices=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("indices", ["CDD", "HUMIDEX", "WBGT"]),
        label_45=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("label_45", "Historical + RCP 4.5"),
        label_85=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("label_85", "Historical + RCP 8.5"),
        color_45=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("color_45", "blue"),
        color_85=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("color_85", "red"),
        barmode=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("barmode", "group"),
        save_png=bool(config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("save_png", True)),
        plot_width=int(config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("plot_width", 1100)),
        plot_height=int(config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("plot_height", 500)),
        plot_scale=float(config.get("heatwave_compare_cdd_humidex_wbgt", {}).get("plot_scale", 2.0)),
        source_annotation=config.get("heatwave_compare_cdd_humidex_wbgt", {}).get(
            "source_annotation", "Source: annual spatial mean from converted NetCDFs"
        ),
    shell:
        r"""
        python3 {workflow.basedir}/scripts/compare_heatwave_cdd_humidex_wbgt_scenarios.py \
            --in-csv-45 "{input.csv_45}" \
            --in-csv-85 "{input.csv_85}" \
            --out-dir "{params.out_dir}" \
            --combined-stem "{params.combined_stem}" \
            --indices {params.indices} \
            --label-45 "{params.label_45}" \
            --label-85 "{params.label_85}" \
            --color-45 "{params.color_45}" \
            --color-85 "{params.color_85}" \
            --barmode "{params.barmode}" \
            $( [ "{params.save_png}" = "True" ] && echo "--save-png" || echo "--no-save-png" ) \
            --plot-width {params.plot_width} \
            --plot-height {params.plot_height} \
            --plot-scale {params.plot_scale} \
            --source-annotation "{params.source_annotation}"
        """