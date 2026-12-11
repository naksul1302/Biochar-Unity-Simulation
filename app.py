
from pathlib import Path
import os, json, io, hashlib, itertools
import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st
from core import (ROOT,DATA,FILES,DYES,PARAMETERS,build_project,infer_design_basis,optimize_configurations,
                  parameter_sensitivity,literature_summary,cad_spec,breakthrough_curves,run_configuration)
from chatbot_api import ask_chatbot,get_api_key,get_configured_model,list_groq_models,GROQ_DEFAULT_MODEL

import time

UNITY_JSON_PATH = Path(
    r"C:\Users\mpurv\OneDrive\Desktop\Biochar-Unity-Simulation-main\Assets\StreamingAssets\DyeFlow_Unity_Design.json"
)

_plotly_chart_counter = itertools.count()

def render_plotly(fig, *args, **kwargs):
    """Render every Plotly element with a deterministic unique Streamlit key."""
    if not kwargs.get("key"):
        kwargs["key"] = f"dyeflow-plot-{next(_plotly_chart_counter)}"
    return st.plotly_chart(fig, *args, **kwargs)

def make_unity_payload(config, basis, model_results=None):
    """Convert the calculated reactor design into a Unity-friendly JSON structure."""
    spec = cad_spec(config, basis)
    vessel = spec["vessel"]
    beds = sorted(
        spec["beds"],
        key=lambda bed: float(bed["z_start_m"])
    )

    # Match each physical CAD bed to the corresponding calculated simulation stage.
    # Each stage contains separate calculations for every dye.
    stage_by_role = {
        str(stage["bed_role"]): stage
        for stage in config.get("stages", [])
        if stage.get("bed_role") is not None
    }

    return {
        "project": "DyeFlow Reactor Model",
        "selectedConfiguration": str(config["configuration"]),
        "flowM3H": float(config["flow_m3_h"]),
        "flowDirection": spec["flow_direction"],

        "vesselHeightM": float(vessel["overall_vessel_height_m"]),
        "vesselOuterDiameterM": float(vessel["outer_diameter_m"]),
        "vesselInnerDiameterM": float(vessel["internal_diameter_m"]),
        "wallThicknessM": float(vessel["wall_thickness_m"]),
        "packedBedHeightM": float(config["geometry"].get("packed_height_m", sum(float(b["height_m"]) for b in beds))),
        "totalAdsorbentMassKg": float(config["geometry"].get("total_biochar_kg", sum(float(b["mass_kg"]) for b in beds))),
        "superficialVelocityMH": float(config["geometry"].get("superficial_velocity_m_h", basis.get("superficial_velocity_m_h", 0.0))),
        "ebctMin": float(config["geometry"].get("total_ebct_min", 0.0)),
        "pressureDropPa": float(config["geometry"].get("total_pressure_drop_Pa", 0.0)),
        "engineeringValuesAvailable": {
            "ebct": bool(config["geometry"].get("total_ebct_min") is not None),
            "pressureDrop": bool(config["geometry"].get("total_pressure_drop_Pa") is not None),
            "superficialVelocity": bool(config["geometry"].get("superficial_velocity_m_h") is not None or basis.get("superficial_velocity_m_h") is not None)
        },
        "dyeResults": [
            {
                "dye": str(dye),
                "initialConcentrationMgL": float(config["inlet"][dye]),
                "finalConcentrationMgL": float(config["final_outlet"][dye]),
                "removalEfficiencyPct": float(config["final_removal"][dye]),
                "adsorptionCapacityMgG": (
                    float((model_results or {}).get(dye, {}).get("scenario", {}).get("pred_adsorption_capacity_qe"))
                    if (model_results or {}).get(dye, {}).get("scenario", {}).get("pred_adsorption_capacity_qe") is not None
                    and np.isfinite(float((model_results or {}).get(dye, {}).get("scenario", {}).get("pred_adsorption_capacity_qe")))
                    else None
                ),
                "adsorptionCapacityIsPrediction": True
            }
            for dye in DYES
        ],

        "beds": [
            {
                "role": str(bed["role"]),
                "material": str(bed["material"]),
                "feedstock": str(bed["feedstock"]),
                "heightM": float(bed["height_m"]),
                "zStartM": float(bed["z_start_m"]),
                "zEndM": float(bed["z_end_m"]),
                "massKg": float(bed["mass_kg"]),
                "flowStage": int(bed["flow_stage"]),
                "physicalPositionBottomToTop": int(
                    bed["physical_position_bottom_to_top"]
                ),
                "dyeAdsorption": [
                    {
                        "dye": str(dye),
                        "inletConcentrationMgL": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("inlet_by_dye", {}).get(dye, 0.0)
                        ),
                        "outletConcentrationMgL": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("outlet_by_dye", {}).get(dye, 0.0)
                        ),
                        "removalPercent": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("removal_by_dye", {}).get(dye, 0.0)
                        ),
                        "adsorbedLoadKgH": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("adsorbed_load_kg_h", {}).get(dye, 0.0)
                        ),
                        "adsorbedRateMgH": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("adsorbed_load_kg_h", {}).get(dye, 0.0)
                        ) * 1_000_000.0,
                        "predictedQeMgG": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("qe_by_dye", {}).get(dye, 0.0)
                        ),
                        "workingQeMgG": float(
                            stage_by_role.get(str(bed["role"]), {})
                            .get("working_qe_by_dye", {}).get(dye, 0.0)
                        )
                    }
                    for dye in DYES
                ]
            }
            for bed in beds
        ]
    }




import time

def write_unity_json_fast(config, basis_dict, source_label="Main"):
    payload = make_unity_payload(config, basis_dict)
    UNITY_JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    json_text = json.dumps(payload, indent=2)

    current_json = None
    if UNITY_JSON_PATH.exists():
        try:
            current_json = UNITY_JSON_PATH.read_text(encoding="utf-8")
        except OSError:
            current_json = None

    if current_json != json_text:
        temp_path = UNITY_JSON_PATH.with_name(f".{UNITY_JSON_PATH.name}.{os.getpid()}.tmp")
        temp_path.write_text(json_text, encoding="utf-8")
        for attempt in range(6):
            try:
                os.replace(temp_path, UNITY_JSON_PATH)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05)
        st.success(f"Updated Unity JSON ({source_label}: Option {config['configuration']})")
    else:
        st.caption(f"Unity JSON already in sync ({source_label}: Option {config['configuration']}).")
    return json_text

st.set_page_config(page_title="DyeFlow Reactor Model",page_icon="◈",layout="wide",initial_sidebar_state="expanded")
st.sidebar.caption(f"Unity JSON file: {UNITY_JSON_PATH.resolve()}")
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Manrope:wght@500;600;700;800&display=swap');
:root{color-scheme:dark}
html,body,[data-testid="stAppViewContainer"]{background:#0b1422;color:#edf3fb;font-family:'DM Sans',sans-serif}
[data-testid="stHeader"]{background:rgba(11,20,34,.92)}
.block-container{padding-top:1.25rem;padding-bottom:2rem;max-width:1600px}
h1,h2,h3{font-family:'Manrope',sans-serif;letter-spacing:-.03em}
h1{font-size:2.15rem!important;font-weight:800!important;color:#f7fbff!important;text-shadow:0 2px 18px rgba(80,154,190,.12)}
h2{font-size:1.28rem!important}
h3{font-size:1.02rem!important}
p,li{color:#d6e0ec}
[data-testid="stMetric"]{background:linear-gradient(145deg,#172840,#111e31);border:1px solid #2b405c;padding:13px 15px;border-radius:13px}
[data-testid="stMetricLabel"]{color:#aebdd0!important}
[data-testid="stMetricValue"]{color:#f5f8fc!important;font-size:1.6rem}
[data-testid="stTabs"] button{font-weight:650;color:#aebdd0}
[data-testid="stTabs"] button[aria-selected="true"]{color:#f4f7fc}
.stButton>button,.stDownloadButton>button{border-radius:9px;border:1px solid #3a5576;font-weight:650;background:#172a43;color:#eff5fc}
.stButton>button:hover,.stDownloadButton>button:hover{border-color:#8db7e5;background:#203a59}
div[data-testid="stChatMessage"]{background:#172840;border:1px solid #2b405c;border-radius:12px}
div[data-testid="stExpander"]{border:1px solid #2b405c;border-radius:11px;background:#101c2c}
div[data-testid="stForm"]{border:1px solid #2b405c;border-radius:12px;padding:12px;background:#101c2c}
hr{border-color:#263b55}
.muted{color:#cfdae8;font-size:.96rem;line-height:1.65}
.kicker{display:flex;align-items:center;box-sizing:border-box;min-height:58px;height:auto;overflow:visible;position:relative;font-size:.84rem;line-height:1.6;letter-spacing:.12em;text-transform:uppercase;color:#f5fffc!important;font-weight:800;background:linear-gradient(105deg,rgba(42,112,166,.52) 0%,rgba(25,135,130,.28) 58%,rgba(29,91,104,.12) 100%);padding:14px 20px;border-left:4px solid #68d9c2;border-radius:8px;max-width:100%;white-space:normal;text-shadow:0 1px 12px rgba(86,214,192,.28);margin:0 0 12px 0}
.kicker, .kicker *{color:#f5fffc!important;opacity:1!important}
.kicker{visibility:visible!important}
[data-testid="stMarkdownContainer"] .kicker{min-height:58px!important;line-height:1.6!important}
[data-testid="stMarkdown"]:has(.kicker){overflow:visible!important;min-height:54px!important}
[data-testid="stSidebar"]{background:#0d1929;border-right:1px solid #263b55}
[data-testid="stSidebar"] [data-testid="stRadio"] label{font-weight:650;color:#dce8f5}
[data-testid="stSidebar"] [data-testid="stRadio"] [aria-checked="true"]{color:#8dc9ff}
.panel{background:linear-gradient(145deg,#172840,#111e31);border:1px solid #2b405c;border-radius:14px;padding:16px}
.good{color:#80d6b0}
.sidebar-brand{font-family:'Manrope',sans-serif;font-size:22px;font-weight:800;letter-spacing:-.6px;color:#F4F8FF!important;padding:8px 0 10px 0}
.sidebar-brand span{color:#69D9C0!important}
.dyeflow-main-title{display:flex;align-items:center;gap:0;font-family:'Manrope',sans-serif;font-size:34px;font-weight:800;letter-spacing:-1px;line-height:1.25;color:#F4F8FF!important;text-shadow:none!important;filter:none!important;margin:8px 0 28px 0;overflow:visible}
.dyeflow-main-title *{color:#F4F8FF!important;text-shadow:none!important;filter:none!important;-webkit-text-fill-color:#F4F8FF!important}
.dyeflow-main-title .title-divider{display:inline-block;width:4px;height:29px;flex:0 0 4px;background:#69D9C0;border-radius:3px;margin:0 10px}
.team-entry{font-size:13px;line-height:1.45;padding:3px 0;color:#E3ECF7}
.team-entry strong{color:#F4F8FF}
.team-entry code{font-size:11px;color:#A9CFF3;background:transparent}
</style>
""",unsafe_allow_html=True)

def file_fingerprint():
    """Hash workbook contents so any data edit triggers a complete model/design rebuild."""
    fingerprints=[]
    for filename in FILES.values():
        path=DATA/filename
        if not path.exists():
            fingerprints.append((filename, "MISSING"))
            continue
        digest=hashlib.sha256(path.read_bytes()).hexdigest()
        fingerprints.append((filename, digest))
    return tuple(fingerprints)

@st.cache_resource(show_spinner="Reading all literature workbooks, training dye models and optimizing reactor configurations...")
def load_engine(fingerprint):
    datasets,results=build_project()
    basis=infer_design_basis(datasets,results)
    configs=optimize_configurations(results,basis)
    return datasets,results,basis,configs

fingerprint=file_fingerprint()
if st.session_state.get("dyeflow_data_fingerprint") != fingerprint:
    st.session_state.pop("whatif_configs", None)
    st.session_state.pop("whatif_scenario", None)
    st.session_state["dyeflow_data_fingerprint"] = fingerprint
datasets,results,basis,configs=load_engine(fingerprint)
best=configs[0]
summary,param_summary=literature_summary(datasets,results)
total_records=int(summary["All records"].sum())
paper_groups=int(pd.concat([d[["publication_group"]] for d in datasets.values()]).publication_group.nunique())

def fmt(v,unit="",digits=3):
    try:
        if v is None or not np.isfinite(float(v)): return "—"
        return f"{float(v):,.{digits}f} {unit}".strip()
    except Exception: return "—"


def safe_widget_default(value, fallback, minimum=None, maximum=None, absolute=False):
    """Return a finite number acceptable to Streamlit number_input bounds."""
    try:
        number_value = float(value)
    except (TypeError, ValueError):
        number_value = float(fallback)
    if not np.isfinite(number_value):
        number_value = float(fallback)
    if absolute:
        number_value = abs(number_value)
    if minimum is not None and number_value < minimum:
        number_value = float(fallback)
    if maximum is not None and number_value > maximum:
        number_value = float(fallback)
    if minimum is not None:
        number_value = max(float(minimum), number_value)
    if maximum is not None:
        number_value = min(float(maximum), number_value)
    return float(number_value)

def metric_color_layout(fig,height=330):
    fig.update_layout(template="plotly_dark",height=height,margin=dict(l=8,r=8,t=35,b=8),
        paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",font=dict(color="#dbe5f0"),
        legend=dict(orientation="h",y=1.12))
    return fig

def parameter_graph(df,dye,col,label,unit,selected_value=None):
    bio=df.copy()
    sub=bio.dropna(subset=[col])
    with_rem=sub.dropna(subset=["removal_efficiency_pct"])
    with_qe=sub.dropna(subset=["adsorption_capacity_qe"])
    records=len(sub); papers=int(sub.publication_group.nunique()) if records else 0
    if records==0:
        return None,records,papers
    fig=go.Figure()
    if len(with_rem):
        fig.add_trace(go.Scatter(x=with_rem[col],y=with_rem["removal_efficiency_pct"],mode="markers",
            name="Removal efficiency (%)",marker=dict(size=8,color="#78aee8",opacity=.82),
            customdata=with_rem[["study_id","DOI","biochar_type","adsorption_capacity_qe"]].astype(str).values,
            hovertemplate=f"{label}: %{{x}} {unit}<br>Removal: %{{y:.2f}}%<br>Study: %{{customdata[0]}}<br>DOI: %{{customdata[1]}}<br>Material: %{{customdata[2]}}<br>qe: %{{customdata[3]}}<extra></extra>"))
    if len(with_qe):
        fig.add_trace(go.Scatter(x=with_qe[col],y=with_qe["adsorption_capacity_qe"],mode="markers",
            name="Adsorption capacity qe (mg/g)",marker=dict(size=8,color="#72d1ad",symbol="diamond",opacity=.82),
            yaxis="y2",customdata=with_qe[["study_id","DOI","biochar_type","removal_efficiency_pct"]].astype(str).values,
            hovertemplate=f"{label}: %{{x}} {unit}<br>qe: %{{y:.2f}} mg/g<br>Study: %{{customdata[0]}}<br>DOI: %{{customdata[1]}}<br>Material: %{{customdata[2]}}<br>Removal: %{{customdata[3]}}<extra></extra>"))
    fig.update_layout(title=f"{label} · {records} records / {papers} papers",
        xaxis_title=f"{label} ({unit})" if unit else label,
        yaxis=dict(title="Removal efficiency (%)",rangemode="tozero"),
        yaxis2=dict(title="qe (mg/g)",overlaying="y",side="right",showgrid=False,rangemode="tozero"))
    if selected_value is not None and np.isfinite(float(selected_value)):
        fig.add_vline(x=float(selected_value),line_dash="dash",line_color="#f4c66a",
                      annotation_text="Selected condition",annotation_position="top right")
    return metric_color_layout(fig,300),records,papers

def reactor_2d_figure(config,basis):
    """Dimensioned 2D longitudinal GA-style schematic from the Fusion geometry."""
    g=config["geometry"]
    spec=cad_spec(config,basis) 
    di=float(g["internal_diameter_m"]); do=float(g["outer_diameter_m"])
    shell_h=float(g["straight_shell_height_m"])
    head_t=float(g["head_thickness_each_m"])
    flange_t=float(g["flange_thickness_each_m"])
    flange_d=float(g["flange_outer_diameter_m"])
    skirt_h=float(g["support_skirt_height_m"])
    skirt_d=float(g["support_skirt_outer_diameter_m"])
    base_d=float(g["base_ring_outer_diameter_m"])
    base_t=float(g["base_ring_thickness_m"])
    nozzle_ext=float(g["nozzle_extension_m"])
    beds=spec["beds"]
    colors={"Congo Red":"#a78bfa","Methylene Blue":"#60a5fa","Reactive Black 5":"#34d399"}
    fig=go.Figure()

    # Straight shell and internal bore.
    fig.add_shape(type="rect",x0=-do/2,x1=do/2,y0=0,y1=shell_h,
        line=dict(color="#c5d3e4",width=3),fillcolor="rgba(112,139,171,0.10)")
    fig.add_shape(type="rect",x0=-di/2,x1=di/2,y0=0,y1=shell_h,
        line=dict(color="#8ea7c4",width=1.2,dash="dot"),fillcolor="rgba(0,0,0,0)")

    # Flat closure/head and flange bands are deliberately marked as CAD placeholders.
    bottom_head=(-head_t,0.0)
    top_head=(shell_h,shell_h+head_t)
    for y0,y1 in (bottom_head,top_head):
        fig.add_shape(type="rect",x0=-do/2,x1=do/2,y0=y0,y1=y1,
            line=dict(color="#9fb2c9",width=1.4),fillcolor="rgba(151,170,193,0.25)")
    for y0,y1 in ((-head_t-flange_t,-head_t),(shell_h+head_t,shell_h+head_t+flange_t)):
        fig.add_shape(type="rect",x0=-flange_d/2,x1=flange_d/2,y0=y0,y1=y1,
            line=dict(color="#c4d0df",width=1.3),fillcolor="rgba(125,151,181,0.38)")

    # Support skirt and base ring, below the lower flange.
    skirt_top=-head_t-flange_t
    skirt_bottom=skirt_top-skirt_h
    fig.add_shape(type="rect",x0=-skirt_d/2,x1=skirt_d/2,y0=skirt_bottom,y1=skirt_top,
        line=dict(color="#a8bacd",width=1.6),fillcolor="rgba(112,139,171,0.12)")
    fig.add_shape(type="rect",x0=-base_d/2,x1=base_d/2,y0=skirt_bottom-base_t,y1=skirt_bottom,
        line=dict(color="#c4d0df",width=1.2),fillcolor="rgba(151,170,193,0.42)")

    # Beds and retaining/support screens are located from the same CAD elevations.
    for bed in beds:
        role=bed["role"]
        z0=float(bed["z_start_m"]); z1=float(bed["z_end_m"])
        x0=-di*0.43; x1=di*0.43
        color=colors.get(role,"#8eb7e7")
        fig.add_shape(type="rect",x0=x0,x1=x1,y0=z0,y1=z1,
            line=dict(color=color,width=1.5),fillcolor=color)
        fig.add_trace(go.Scatter(x=[0],y=[(z0+z1)/2],mode="text",
            text=[f"{role}<br>{float(bed['height_m']):.3f} m"],
            textfont=dict(color="#06111e",size=10,family="Arial Black"),
            hoverinfo="skip",showlegend=False))
        label_x=max(flange_d,skirt_d,base_d)/2+0.12
        fig.add_shape(type="line",x0=x1,x1=label_x-0.04,y0=(z0+z1)/2,y1=(z0+z1)/2,
            line=dict(color=color,width=1.3,dash="dot"))
        fig.add_annotation(x=label_x,y=(z0+z1)/2,xanchor="left",yanchor="middle",
            text=f"<b>Stage {bed['flow_stage']} · {role}</b><br>{bed['material']}<br>{float(bed['height_m']):.3f} m · {float(bed['mass_kg']):.1f} kg",
            showarrow=False,align="left",font=dict(size=10,color="#e7eef7"),
            bgcolor="rgba(15,28,44,0.92)",bordercolor=color,borderwidth=1,borderpad=5)
        for z in (z0,z1):
            fig.add_shape(type="line",x0=-di*0.46,x1=di*0.46,y0=z,y1=z,
                line=dict(color="#d3deea",width=1.4))

    # Main top/bottom nozzles; dimensions are based on the engineering table.
    top_y=shell_h+head_t+flange_t
    bottom_y=-head_t-flange_t
    fig.add_shape(type="rect",x0=-g["nozzle_inlet_outlet_id_m"]/2,
        x1=g["nozzle_inlet_outlet_id_m"]/2,y0=top_y,y1=top_y+nozzle_ext,
        line=dict(color="#f4c66a",width=1.5),fillcolor="rgba(244,198,106,0.35)")
    assembly_bottom=skirt_bottom-base_t-nozzle_ext
    fig.add_shape(type="rect",x0=-g["nozzle_inlet_outlet_id_m"]/2,
        x1=g["nozzle_inlet_outlet_id_m"]/2,y0=assembly_bottom,y1=bottom_y,
        line=dict(color="#80d6b0",width=1.5),fillcolor="rgba(128,214,176,0.35)")
    fig.add_annotation(x=0,y=top_y+nozzle_ext+0.04,text="WASTEWATER INLET · DOWNFLOW",
        showarrow=False,font=dict(size=10,color="#f4c66a"),yanchor="bottom")
    fig.add_annotation(x=0,y=bottom_y-nozzle_ext-0.04,text="TREATED WATER OUTLET",
        showarrow=False,font=dict(size=10,color="#80d6b0"),yanchor="top")

    # Three sample-port indicators; exact nozzle sizes/extensions remain in the dimension schedule.
    for idx,bed in enumerate(beds,1):
        z=(float(bed["z_start_m"])+float(bed["z_end_m"]))/2
        fig.add_shape(type="line",x0=do/2,x1=do/2+0.10,y0=z,y1=z,
            line=dict(color="#d8e4f0",width=2))
        fig.add_annotation(x=do/2+0.12,y=z,text=f"Sample {idx}",showarrow=False,
            xanchor="left",font=dict(size=8,color="#b9c9da"))

    # Dimension callouts: internal diameter, shell section and overall vessel assembly height.
    dim_y=shell_h+0.08
    fig.add_shape(type="line",x0=-di/2,x1=di/2,y0=dim_y,y1=dim_y,
        line=dict(color="#8eb7e7",width=1.3))
    fig.add_annotation(x=0,y=dim_y+0.035,text=f"Internal diameter = {di:.3f} m",
        showarrow=False,font=dict(size=9,color="#9fc6ef"),yanchor="bottom")
    xdim=-max(flange_d,skirt_d,base_d)/2-0.12
    assembly_top=top_y+nozzle_ext
    fig.add_shape(type="line",x0=xdim,x1=xdim,y0=assembly_bottom,y1=assembly_top,
        line=dict(color="#8eb7e7",width=1.2))
    for y in (assembly_bottom,assembly_top):
        fig.add_shape(type="line",x0=xdim-0.025,x1=xdim+0.025,y0=y,y1=y,
            line=dict(color="#8eb7e7",width=1.2))
    fig.add_annotation(x=xdim-0.025,y=(assembly_bottom+assembly_top)/2,
        text=f"Overall assembly height<br>{g['overall_assembly_height_m']:.3f} m",
        showarrow=False,textangle=-90,font=dict(size=9,color="#9fc6ef"),xanchor="right")

    right_extent=max(flange_d,skirt_d,base_d)/2+2.0
    fig.update_layout(template="plotly_dark",height=660,
        title=dict(text=f"2D general-arrangement section · Option {config['configuration']} · {' → '.join(config['order'])}",x=0.02),
        margin=dict(l=58,r=255,t=68,b=42),showlegend=False,
        paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",
        xaxis=dict(visible=False,range=[xdim-0.16,right_extent]),
        yaxis=dict(title="Elevation (m)",range=[assembly_bottom-0.15,top_y+nozzle_ext+0.42],
            showgrid=True,gridcolor="rgba(130,155,185,0.18)"))
    return fig


def reactor_figure(config,basis):
    """Stable 3D cutaway with beds, shell, closures, flanges and support skirt."""
    g=config["geometry"]
    beds=cad_spec(config,basis)["beds"]
    colors={"Congo Red":"#a78bfa","Methylene Blue":"#60a5fa","Reactive Black 5":"#34d399"}
    theta=np.linspace(0,2*np.pi,56)
    base_t=float(g["base_ring_thickness_m"])
    skirt_h=float(g["support_skirt_height_m"])
    head_t=float(g["head_thickness_each_m"])
    flange_t=float(g["flange_thickness_each_m"])
    shell_h=float(g["straight_shell_height_m"])
    offset=base_t+skirt_h+head_t+flange_t
    fig=go.Figure()

    def cylinder_surface(radius,z0,z1,color,opacity,name):
        t,z=np.meshgrid(theta,np.linspace(z0,z1,24))
        fig.add_trace(go.Surface(x=radius*np.cos(t),y=radius*np.sin(t),z=z,
            colorscale=[[0,color],[1,color]],opacity=opacity,showscale=False,
            name=name,hoverinfo="skip"))

    def disk_surface(radius,z,color,opacity,name):
        rr,t=np.meshgrid(np.linspace(0,radius,22),theta)
        zz=np.full_like(rr,z)
        fig.add_trace(go.Surface(x=rr*np.cos(t),y=rr*np.sin(t),z=zz,
            colorscale=[[0,color],[1,color]],opacity=opacity,showscale=False,
            name=name,hoverinfo="skip"))

    # Base ring and support skirt below the vessel.
    cylinder_surface(float(g["support_skirt_outer_diameter_m"])/2,base_t,base_t+skirt_h,
        "#9aadc4",0.28,"Support skirt")
    disk_surface(float(g["base_ring_outer_diameter_m"])/2,base_t,"#b7c6d7",0.68,"Base ring")

    # Vessel shell and closure/flange placeholders.
    shell_r=float(g["outer_diameter_m"])/2
    cylinder_surface(shell_r,offset,offset+shell_h,"#96abc4",0.13,"Transparent vessel shell")
    disk_surface(shell_r,offset-head_t,"#aebfd1",0.35,"Bottom head placeholder")
    disk_surface(shell_r,offset+shell_h,"#aebfd1",0.35,"Top head placeholder")
    flange_r=float(g["flange_outer_diameter_m"])/2
    disk_surface(flange_r,offset-head_t-flange_t,"#c0ccda",0.68,"Bottom flange")
    disk_surface(flange_r,offset+shell_h+head_t,"#c0ccda",0.68,"Top flange")

    # Main inlet/outlet stubs.
    nozzle_r=float(g["nozzle_inlet_outlet_id_m"])/2
    cylinder_surface(nozzle_r,offset+shell_h+head_t+flange_t,
        offset+shell_h+head_t+flange_t+float(g["nozzle_extension_m"]),"#f4c66a",0.82,"Inlet nozzle")
    cylinder_surface(nozzle_r,-float(g["nozzle_extension_m"]),
        base_t+skirt_h,"#80d6b0",0.82,"Outlet nozzle")

    # Media sections and support/retaining screens are placed at the same elevations as the 2D drawing.
    for bed in beds:
        role=bed["role"]
        z0=offset+float(bed["z_start_m"]); z1=offset+float(bed["z_end_m"])
        radius=float(g["internal_diameter_m"])*0.43
        color=colors.get(role,"#8eb7e7")
        cylinder_surface(radius,z0,z1,color,0.96,f"{role} media")
        fig.add_trace(go.Scatter3d(x=[0],y=[0],z=[(z0+z1)/2],mode="text",
            text=[f"{role}<br>{float(bed['height_m']):.2f} m"],
            textfont=dict(color="white",size=11),showlegend=False,hoverinfo="skip"))
        for zplate in (z0,z1):
            disk_surface(float(g["internal_diameter_m"])*0.46, zplate,"#cbd6e2",0.30,"Bed support / screen")

    z_top=offset+shell_h+head_t+flange_t+float(g["nozzle_extension_m"])
    z_bottom=-float(g["nozzle_extension_m"])
    fig.update_layout(template="plotly_dark",height=570,margin=dict(l=0,r=0,t=42,b=0),
        title=dict(text="3D reactor assembly · schematic cutaway (not to scale)",x=0.02),
        scene=dict(xaxis=dict(visible=False),yaxis=dict(visible=False),
            zaxis=dict(title="Elevation (m)",range=[z_bottom,z_top+0.12],backgroundcolor="rgba(0,0,0,0)",gridcolor="rgba(130,155,185,0.16)"),
            aspectmode="manual",aspectratio=dict(x=1,y=1,z=2.6),
            camera=dict(eye=dict(x=1.55,y=1.75,z=1.12),projection=dict(type="orthographic")),
            bgcolor="rgba(0,0,0,0)"),
        paper_bgcolor="rgba(0,0,0,0)",showlegend=False)
    return fig


def response_subplot(sens,dye,target="removal_efficiency_pct"):
    """Small-multiple model-response graph with a separate x-scale for every parameter."""
    target_col="predicted_removal_pct" if target=="removal_efficiency_pct" else "predicted_qe_mg_g"
    target_label="Predicted removal (%)" if target=="removal_efficiency_pct" else "Predicted adsorption capacity, qe (mg/g)"
    param_meta={key:(label,unit) for key,label,unit in PARAMETERS}
    present=[key for key,_,_ in PARAMETERS if key in set(sens["parameter"].astype(str))]
    if not present: return None
    ncols=3; nrows=int(np.ceil(len(present)/ncols))
    titles=[f"{param_meta[key][0]} ({param_meta[key][1]})".strip() for key in present]
    fig=make_subplots(rows=nrows,cols=ncols,subplot_titles=titles,
        horizontal_spacing=0.10,vertical_spacing=0.20)
    for i,key in enumerate(present):
        row=i//ncols+1; col=i%ncols+1
        d=sens[sens["parameter"]==key].dropna(subset=[target_col]).sort_values("value")
        if d.empty: continue
        label,unit=param_meta[key]
        fig.add_trace(go.Scatter(x=d["value"],y=d[target_col],mode="lines",
            line=dict(width=2.6,color="#70b6ed"),name=label,showlegend=False,
            customdata=np.column_stack([d["selected_value"].fillna(np.nan)]),
            hovertemplate=f"{label}: %{{x:.4g}} {unit}<br>{target_label}: %{{y:.3f}}<br>Selected value: %{{customdata[0]:.4g}}<extra></extra>"),row=row,col=col)
        peak=d.loc[d[target_col].idxmax()]
        fig.add_trace(go.Scatter(x=[float(peak["value"])],y=[float(peak[target_col])],mode="markers",
            marker=dict(size=9,color="#55d6a7",symbol="diamond",line=dict(color="#102033",width=1.2)),
            name="Highest modelled response",showlegend=False,
            hovertemplate=f"Highest modelled response<br>{label}: %{{x:.4g}} {unit}<br>{target_label}: %{{y:.3f}}<extra></extra>"),row=row,col=col)
        fig.add_vline(x=float(peak["value"]),line_dash="dash",line_color="#55d6a7",line_width=1.1,row=row,col=col)
        selected_vals=d["selected_value"].dropna()
        if len(selected_vals):
            selected=float(selected_vals.iloc[0])
            ix=int(np.abs(d["value"].to_numpy(dtype=float)-selected).argmin())
            ysel=float(d[target_col].iloc[ix])
            fig.add_trace(go.Scatter(x=[selected],y=[ysel],mode="markers",
                marker=dict(size=9,color="#f4c66a",line=dict(color="#101b2b",width=1.5)),
                name="Selected condition",showlegend=False,
                hovertemplate=f"Selected {label}: %{{x:.4g}} {unit}<br>Predicted: %{{y:.3f}}<extra></extra>"),row=row,col=col)
            fig.add_vline(x=selected,line_dash="dot",line_color="#f4c66a",line_width=1.2,row=row,col=col)
        xmin=float(d["value"].min()); xmax=float(d["value"].max())
        pad=max((xmax-xmin)*0.06,abs(xmin)*0.015,0.001)
        fig.update_xaxes(title_text=f"{label} ({unit})".strip(),range=[xmin-pad,xmax+pad],
            showgrid=True,gridcolor="rgba(130,155,185,0.17)",row=row,col=col)
        if target=="removal_efficiency_pct":
            fig.update_yaxes(title_text="Removal (%)" if col==1 else None,range=[0,100],
                showgrid=True,gridcolor="rgba(130,155,185,0.17)",row=row,col=col)
        else:
            fig.update_yaxes(title_text="qe (mg/g)" if col==1 else None,rangemode="tozero",
                showgrid=True,gridcolor="rgba(130,155,185,0.17)",row=row,col=col)
    fig.update_layout(template="plotly_dark",height=290*nrows,
        title=dict(text=f"{dye} · {target_label} vs each operating/material parameter",x=0.01),
        margin=dict(l=25,r=20,t=72,b=35),
        paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
    return fig


def overall_efficiency_table(config):
    rows=[]
    for dye in DYES:
        c0=float(config["inlet"][dye]); cf=float(config["final_outlet"][dye])
        path=[float(stage["outlet_by_dye"][dye]) for stage in config["stages"]]
        formula=f"(({c0:.3f} − {cf:.3f}) / {c0:.3f}) × 100 = {config['final_removal'][dye]:.2f}%" if c0>0 else "Not defined (zero inlet)"
        rows.append({"Dye":dye,"Inlet (mg/L)":c0,
            f"After stage 1 · {config['order'][0]}":path[0],
            f"After stage 2 · {config['order'][1]}":path[1],
            f"After stage 3 · {config['order'][2]}":path[2],
            "Final outlet (mg/L)":cf,"Overall removal (%)":config["final_removal"][dye],
            "Calculation":formula})
    return pd.DataFrame(rows)


def sizing_formula_table(config,basis):
    g=config["geometry"]
    q=float(config["flow_m3_h"]); area=float(g["cross_section_m2"])
    velocity=float(config["flow_m3_h"])/area
    rows=[
        ("Cross-sectional area", "A = Q / vₛ", f"{q:.3f} / {velocity:.3f} = {area:.4f} m²"),
        ("Vessel internal diameter", "Dᵢ = √(4A / π)", f"√(4 × {area:.4f} / π) = {g['internal_diameter_m']:.4f} m"),
        ("Adsorbent demand in each bed", "Mᵢ = Σⱼ [ṁⱼ × t / qworkⱼ]", f"Sum of the three dye-load contributions = {g['total_biochar_kg']:.2f} kg total"),
        ("Bed volume", "Vᵢ = Mᵢ / ρbulk", f"ρbulk = {basis['bulk_density_kg_m3']:.1f} kg/m³; individual bed volumes are in the geometry table"),
        ("Bed height", "Hᵢ = Vᵢ / A", f"Total packed height = {g['packed_height_m']:.4f} m"),
        ("Straight shell height", "Hshell = plenum + beds + gaps + internals + freeboard", f"{g['straight_shell_height_m']:.4f} m"),
        ("Overall vessel height", "Hvessel = Hshell + 2 × head + 2 × flange", f"{g['overall_vessel_height_m']:.4f} m"),
        ("Pressure drop", "Ergun equation: ΔP = (ΔP/L) × H", f"Σ bed pressure drops = {g['total_pressure_drop_Pa']/1000:.4f} kPa"),
    ]
    return pd.DataFrame(rows,columns=["Design calculation","Formula","Substitution / result"])


def project_context():
    return {
        "dataset_summary":summary.to_dict(orient="records"),
        "model_metrics":{d:{target:{k:v for k,v in metric.items() if k not in {"actual_predicted", "oof_by_index"}}
            for target,metric in r["metrics"].items()} for d,r in results.items()},
        "selected_configuration":{"order":best["order"],"mean_removal_pct":best["mean_removal"],
            "final_removal_by_dye":best["final_removal"],"geometry":best["geometry"]},
        "best_materials":{d:{"biochar_type":r["scenario"].get("biochar_type"),"feedstock":r["scenario"].get("biochar_feedstock"),
            "selection_index":r["scenario"].get("selection_index"),"predicted_removal_pct":r["scenario"].get("pred_removal_efficiency_pct"),
            "predicted_qe_mg_g":r["scenario"].get("pred_adsorption_capacity_qe"),
            "supporting_records":r["scenario"].get("records"),"supporting_papers":r["scenario"].get("papers")}
            for d,r in results.items()},
        "design_basis":basis,
        "all_six_configurations":[{"configuration":c["configuration"],"order":c["order"],"mean_removal_pct":c["mean_removal"],
            "final_removal_by_dye":c["final_removal"],"bed_heights_m":{k:v["height_m"] for k,v in c["bed_by_role"].items()},
            "total_biochar_kg":c["geometry"]["total_biochar_kg"],"total_pressure_drop_Pa":c["geometry"]["total_pressure_drop_Pa"]} for c in configs],
        "what_if_results":[{"configuration":c["configuration"],"order":c["order"],"final_outlet":c["final_outlet"],
            "final_removal":c["final_removal"],"geometry":c["geometry"]} for c in st.session_state.get("whatif_configs",[])]
    }

@st.dialog("DyeFlow AI Assistant", width="large")
def show_chat_response():
    st.caption("Project-aware answers based on the currently loaded literature data and reactor calculations.")
    for message in st.session_state.get("chat_messages", [])[-12:]:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
    st.divider()
    if st.button("← Back to workspace", key="dyeflow_dialog_back", use_container_width=True):
        st.rerun()


with st.sidebar:
    st.markdown('<div class="sidebar-brand">DyeFlow <span>|</span> Workspace</div>', unsafe_allow_html=True)
    st.divider()
    st.markdown("## Navigation")
    selected_page = st.radio(
        "WORKSPACE SECTIONS",
        ["Overview", "Literature & Optima", "Configurations & Reactor", "Graphs & Simulation", "What-If Simulator"],
        index=0,
        key="dyeflow_workspace_page",
        label_visibility="collapsed",
    )
    st.divider()
    st.markdown("**PROJECT TEAM**")
    team_members = [
        ("Vansh Singh", "1RV25CH037"),
        ("Bhavana S S", "1RV25BT014"),
        ("M Purvitha Shetty", "1RV25BT029"),
        ("Nakul H S", "1RV25CH017"),
        ("Basavanneppa Mailarappa Lingashettar", "1RV25CV014"),
    ]
    for member_name, member_usn in team_members:
        st.markdown(
            f'<div class="team-entry"><strong>{member_name}</strong> <code>({member_usn})</code></div>',
            unsafe_allow_html=True,
        )
    st.markdown("<div class='team-entry'><strong>Mentor:</strong> Dr. Rajalakshmi Mudbidre</div>", unsafe_allow_html=True)
    st.caption("RV College of Engineering · Bengaluru, Karnataka")

st.markdown(
    """
    <h1 class="dyeflow-main-title">
        <span>DyeFlow</span><span class="title-divider"></span><span>Model Workspace</span>
    </h1>
    """,
    unsafe_allow_html=True,
)

maincol,chatcol=st.columns([3.65,1.15],gap="large")
with chatcol:
    st.markdown("### Chatbot")
    if "chat_messages" not in st.session_state:
        st.session_state.chat_messages=[]
    groq_session_key=st.session_state.get("dyeflow_groq_session_key", "")
    groq_configured_key=get_api_key("groq")
    groq_key=groq_session_key or groq_configured_key
    groq_ready=bool(groq_key)
    current_groq_model=st.session_state.get("dyeflow_groq_model") or get_configured_model("groq") or GROQ_DEFAULT_MODEL
    available_groq_models=st.session_state.get("dyeflow_groq_available_models", [])
    st.caption(
        f"Groq API connected · {current_groq_model}" if groq_ready
        else "Offline project-help is available. Configure Groq once to enable general-purpose AI chat."
    )
    with st.expander("Groq Chatbot settings", expanded=not groq_ready):
        st.markdown(
            "For persistent setup, save your key in `.streamlit/secrets.toml` as `GROQ_API_KEY` "
            "and set `GROQ_MODEL = \"openai/gpt-oss-120b\"`. A key pasted below is kept only for this browser session."
        )
        entered_groq=st.text_input("Groq API key",type="password",key="groq_key_entry",placeholder="Paste a newly generated Groq key")
        entered_model=st.text_input("Groq model ID",value=current_groq_model,key="groq_model_entry")
        model_list_col,model_help_col=st.columns([1,1.25])
        with model_list_col:
            if st.button("Load available models",key="load_groq_models",use_container_width=True):
                key_to_check=entered_groq.strip() or groq_key
                if key_to_check:
                    try:
                        found_models=list_groq_models(key_to_check)
                        st.session_state["dyeflow_groq_available_models"]=found_models
                        st.success(f"Found {len(found_models)} models available to this key.")
                        st.rerun()
                    except Exception as exc:
                        st.error("Could not list Groq models. Check the API key. Details: " + str(exc)[:300])
                else:
                    st.warning("Configure a key in secrets.toml or paste a new key first.")
        with model_help_col:
            st.caption("Default model: openai/gpt-oss-120b")
        if available_groq_models:
            preferred=GROQ_DEFAULT_MODEL if GROQ_DEFAULT_MODEL in available_groq_models else available_groq_models[0]
            pick_index=available_groq_models.index(current_groq_model) if current_groq_model in available_groq_models else available_groq_models.index(preferred)
            selected_available_model=st.selectbox("Select model",available_groq_models,index=pick_index,key="groq_available_model_pick")
        else:
            selected_available_model=None
        connect_col,disconnect_col=st.columns(2)
        with connect_col:
            if st.button("Test session key",key="activate_groq_chat",use_container_width=True):
                key_to_check=entered_groq.strip()
                if key_to_check:
                    chosen_model=selected_available_model or entered_model.strip() or GROQ_DEFAULT_MODEL
                    try:
                        models_now=list_groq_models(key_to_check)
                        if chosen_model not in models_now:
                            raise ValueError("That model is not listed for this key. Click Load available models and choose one of the returned IDs.")
                        test_reply=ask_chatbot(
                            [{"role":"user","content":"Reply with exactly: DyeFlow connection successful."}],
                            {"application":"DyeFlow Reactor Model","connection_check":True},
                            provider="groq",model=chosen_model,api_key_override=key_to_check,
                        )
                        if test_reply:
                            st.session_state["dyeflow_groq_session_key"]=key_to_check
                            st.session_state["dyeflow_groq_model"]=chosen_model
                            st.success("Groq connection tested for this session.")
                            st.rerun()
                    except Exception as exc:
                        message=str(exc)
                        if "401" in message or "authentication" in message.lower():
                            st.error("Groq rejected this key. Revoke the exposed key and create a new one.")
                        elif "429" in message or "rate_limit" in message.lower():
                            st.error("Groq rate limit or quota reached. Check Usage/Limits in Groq Console.")
                        else:
                            st.error("Groq connection failed: " + message[:350])
                else:
                    st.warning("Paste a new key, or configure it in .streamlit/secrets.toml.")
        with disconnect_col:
            if st.button("Disconnect session key",key="disconnect_groq_chat",use_container_width=True):
                st.session_state.pop("dyeflow_groq_session_key",None)
                st.session_state.pop("dyeflow_groq_model",None)
                st.rerun()
        if groq_configured_key:
            st.caption("A persistent Groq key was detected in the environment or Streamlit secrets.")

    with st.form("chat_form",clear_on_submit=True):
        user_prompt=st.text_area("Message",height=90,placeholder="Ask about the project or anything else…",label_visibility="collapsed")
        submitted=st.form_submit_button("Ask DyeFlow AI",use_container_width=True)
    if submitted and user_prompt.strip():
        st.session_state.chat_messages.append({"role":"user","content":user_prompt.strip()})
        try:
            key=st.session_state.get("dyeflow_groq_session_key") or get_api_key("groq")
            model=st.session_state.get("dyeflow_groq_model") or get_configured_model("groq") or GROQ_DEFAULT_MODEL
            answer=ask_chatbot(
                st.session_state.chat_messages, project_context(), provider="groq",
                model=model, api_key_override=key,
            )
        except Exception as exc:
            error_text=str(exc)
            if "401" in error_text or "authentication" in error_text.lower() or "invalid api key" in error_text.lower():
                answer="Groq rejected the API key. Revoke the exposed key, create a new one, and save it in .streamlit/secrets.toml."
            elif "429" in error_text or "rate_limit" in error_text.lower():
                answer="The Groq account has reached a request or token limit. Check Usage/Limits in Groq Console."
            elif "model" in error_text.lower() and ("not found" in error_text.lower() or "not available" in error_text.lower()):
                answer="Groq could not use this model ID. Check the model IDs enabled for your key. The configured default is openai/gpt-oss-120b."
            else:
                answer="Groq could not complete the request. Check your connection, API key, model access and account limits. Details: " + error_text[:500]
        st.session_state.chat_messages.append({"role":"assistant","content":answer})
        show_chat_response()
    elif st.session_state.chat_messages:
        if st.button("Open latest conversation",use_container_width=True,key="open_dyeflow_chat"):
            show_chat_response()
    if st.session_state.chat_messages and st.button("Clear chat",use_container_width=True,key="clear_dyeflow_chat"):
        st.session_state.chat_messages=[]
        st.rerun()
    with st.expander("Why these biochars and conditions were selected",expanded=False):
        explain_dye=st.selectbox("Select dye",list(DYES.keys()),key="side_selection_explain")
        explain_result=results[explain_dye]
        explain=explain_result.get("scenario",{})
        if explain:
            st.markdown(f"**{explain.get('biochar_type','Biochar not identified')}**")
            st.write(f"Feedstock: {explain.get('biochar_feedstock','Not reported')}")
            st.caption("The selected row is an observed literature condition set; missing values remain unreported rather than being guessed.")
            st.write(f"Nested-CV predicted removal: {fmt(explain.get('pred_removal_efficiency_pct'),'%')} · nested-CV predicted qe: {fmt(explain.get('pred_adsorption_capacity_qe'),'mg/g')}")
            st.write(f"Evidence: {explain.get('records',0)} eligible rows across {explain.get('papers',0)} paper groups · study {explain.get('best_study_id','—')}")
            ranked=explain_result.get("materials",pd.DataFrame())
            if not ranked.empty:
                st.write(f"Candidate rank: 1 of {len(ranked)} eligible material/feedstock combinations")
                if len(ranked)>1:
                    runner=ranked.iloc[1]
                    st.caption(f"Next: {runner.get('biochar_type','')} · {runner.get('biochar_feedstock','')} · index {runner.get('selection_index',0):.1f}/100")
            with st.container(border=True):
                st.markdown("**Selected experimental conditions**")
                for key,label,unit in PARAMETERS:
                    value=explain.get(key,np.nan)
                    st.write(f"{label}: {fmt(value,unit,3) if pd.notna(value) else 'Not reported'}")
            observed_rem=explain.get("removal_efficiency_pct",np.nan)
            observed_qe=explain.get("adsorption_capacity_qe",np.nan)
            st.caption(f"Observed source-row removal: {fmt(observed_rem,'%') if pd.notna(observed_rem) else 'Not reported'} · observed qe: {fmt(observed_qe,'mg/g') if pd.notna(observed_qe) else 'Not reported'}")
        else:
            st.info("No eligible biochar condition row was found for this dye.")

with maincol:
    if selected_page == "Overview":
        k1,k2,k3,k4=st.columns(4)
        k1.metric("Literature records",f"{total_records:,}")
        k2.metric("Publication groups",f"{paper_groups:,}")
        k3.metric("Dye-specific models",f"{sum(bool(r['models']) for r in results.values())} / 3")
        k4.metric("Bed sequences assessed","6")

        st.markdown("### Why these three dyes")
        dye_cols=st.columns(3)
        explanations=[
            ("Methylene Blue","Cationic · Thiazine/basic dye","Represents positively charged dye adsorption behaviour."),
            ("Congo Red","Anionic · Diazo/direct dye","Represents anionic direct-dye adsorption behaviour."),
            ("Reactive Black 5","Anionic · Reactive azo dye","Represents a reactive textile dye with different chemistry and treatment behaviour.")
        ]
        for col,(name,chem,reason) in zip(dye_cols,explanations):
            with col:
                st.markdown(f'<div class="panel"><b>{name}</b><br><span class="muted">{chem}</span><p>{reason}</p></div>',unsafe_allow_html=True)
        st.caption("The three dyes represent different charge classes and dye families. Their simultaneous presence in a particular factory's wastewater must be confirmed by sampling; the project uses them as representative design cases.")

        st.markdown("### Literature coverage")
        st.dataframe(summary,use_container_width=True,hide_index=True)

        st.markdown("### Top-ranked biochar candidates and observed conditions")
        optrows=[]
        for dye,r in results.items():
            b=r["scenario"]
            if not b: continue
            optrows.append({"Dye":dye,"Selected biochar":b.get("biochar_type"),"Feedstock":b.get("biochar_feedstock"),
                "Selected-row predicted removal (%)":round(float(b.get("pred_removal_efficiency_pct",np.nan)),2),
                "Predicted qe (mg/g)":round(float(b.get("pred_adsorption_capacity_qe",np.nan)),2),
                "Selection index (/100)":round(float(b.get("selection_index",np.nan)),1),
                "Records":int(b.get("records",0)),"Papers":int(b.get("papers",0)),
                "Evidence study ID":str(b.get("best_study_id",""))})
        st.dataframe(pd.DataFrame(optrows),use_container_width=True,hide_index=True)
        if optrows:
            one_paper = sum(int(row.get("Papers", 0)) <= 1 for row in optrows)
            st.caption(f"Evidence caution: {one_paper} of {len(optrows)} current top-ranked candidates have support from only one paper. Treat this as a provisional research shortlist, not proof of reproducible superiority.")
        st.caption("The removal and qe values here are predictions for the selected literature condition row, not the final whole-reactor treatment efficiency. The complete three-bed inlet-to-outlet efficiency is shown in the calculation drawer below. Detailed selection evidence is in the collapsible panel under Chatbot.")

        st.markdown("### Recommended reactor at a glance")
        design=best["geometry"]
        preview_col, summary_col=st.columns([0.95,1.45],gap="large")
        with preview_col:
            st.markdown("#### Recommended reactor · 2D preview")
            render_plotly(reactor_2d_figure(best,basis),use_container_width=True,
                config={"displayModeBar":False,"scrollZoom":False})
            st.caption("Conceptual longitudinal section · downflow from top to bottom")
        with summary_col:
            st.markdown("#### Recommended reactor at a glance")
            a,b=st.columns(2)
            a.metric("Internal diameter",fmt(design["internal_diameter_m"],"m"))
            b.metric("Overall vessel height",fmt(design["overall_vessel_height_m"],"m"))
            c,d=st.columns(2)
            c.metric("Total packed-bed height",fmt(design["packed_height_m"],"m"))
            d.metric("Total biochar",fmt(design["total_biochar_kg"],"kg",2))
            st.metric("Clean-bed pressure drop",fmt(design["total_pressure_drop_Pa"]/1000,"kPa",3))
            st.markdown(f"**Recommended arrangement · Option {best['configuration']}**")
            st.write(" → ".join(best["order"]))
            if not best.get("meets_all_targets",True):
                st.warning("Outlet target NOT met for: "+", ".join(best["unmet_targets"])+". Increase bed capacity or revise targets before relying on this design.")
            st.caption(f"Mean predicted removal: {best['mean_removal']:.2f}% · lowest individual dye removal: {best['min_removal']:.2f}%. These are screening estimates, not validated mixed-dye column results.")
        _cm=[m.get("cross_material_effect") for r_ in results.values() for m in r_["metrics"].values() if m.get("cross_material_effect") is not None]
        if _cm and max(_cm)<1.0:
            st.warning("Diagnostic: swapping in biochars from the other dyes' datasets does not change any dye model's prediction (unseen material categories are ignored). Sequence differences therefore come from operating conditions, not from material identity.")
        st.caption("Engineering limitation: source studies are predominantly single-dye batch tests. Each dye model is also being applied to materials selected from other dye datasets when comparing bed sequences; this is cross-material extrapolation, not a mixed-dye experiment. Competition, displacement and fixed-bed kinetics are not calibrated, so sequence rankings and packed-bed performance are hypotheses for screening, not validated treatment performance.")
        st.caption(f"Packed-bed height ({design['packed_height_m']:.3f} m) is the sum of media layers. Overall vessel height ({design['overall_vessel_height_m']:.3f} m) also includes plenum, freeboard, clearances, internals, heads and flange allowances.")

        with st.expander("View dye-by-dye concentration and removal calculations"):
            st.caption("For each dye, the outlet from one bed becomes the inlet to the next. Overall removal is calculated from the final outlet after all three beds.")
            st.latex(r"C_{j,\mathrm{out}}=C_{j,\mathrm{in}}\left(1-\frac{\eta_j}{100}\right),\qquad \eta_{\mathrm{overall}}=\frac{C_0-C_3}{C_0}\times100")
            eff_table=overall_efficiency_table(best)
            st.dataframe(eff_table,use_container_width=True,hide_index=True)
        with st.expander("View reactor sizing formulas, assumptions and detailed dimensions"):
            st.caption(f"Calculation basis: flow {basis['flow_m3_h']:.3f} m³/h · duration {basis['operating_hours']:.2f} h · bulk density {basis['bulk_density_kg_m3']:.1f} kg/m³ · superficial velocity {basis['superficial_velocity_m_h']:.2f} m/h · void fraction {basis['porosity']:.2f} · particle diameter {basis['particle_diameter_m']*1000:.3f} mm · working qe = 50% of the cross-fitted selected-row estimate where available (otherwise a documented literature-median fallback). These are stated design assumptions, not values inferred directly from batch papers.")
            st.dataframe(sizing_formula_table(best,basis),use_container_width=True,hide_index=True)
            st.dataframe(pd.DataFrame([{"Design item":k.replace("_"," "),"Calculated value":v} for k,v in design.items() if isinstance(v,(int,float,np.number))]),use_container_width=True,hide_index=True)

        st.markdown("#### Dye concentration profile through the recommended train")
        profile_cols=st.columns(3)
        for col,dye in zip(profile_cols,DYES):
            with col:
                xlabels=["Inlet"]+[f"After {stg['stage']}" for stg in best["stages"]]
                yvals=[best["inlet"][dye]]+[stg["outlet_by_dye"][dye] for stg in best["stages"]]
                figd=go.Figure(go.Scatter(x=xlabels,y=yvals,mode="lines+markers",line=dict(width=2.5),marker=dict(size=8),name=dye))
                figd.update_layout(template="plotly_dark",height=300,title=dye,
                    xaxis_title="Process position",yaxis_title="Concentration (mg/L)",
                    paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",margin=dict(l=8,r=8,t=42,b=8))
                render_plotly(figd,use_container_width=True,config={"displayModeBar":False})
                st.metric("Overall removal",fmt(best["final_removal"][dye],"%",2))


    elif selected_page == "Literature & Optima":
        st.markdown("### Literature evidence and optimum conditions")
        st.caption("For each material, DyeFlow evaluates measured condition-sets from the uploaded records and selects the highest model-scored observed condition row. It does not invent a combination of values that no paper tested.")
        dye_tabs=st.tabs(list(DYES.keys()))
        for dye,subtab in zip(DYES,dye_tabs):
            with subtab:
                r=results[dye]; df=r["biochar_df"]; bestmat=r["scenario"]
                m1,m2,m3,m4=st.columns(4)
                m1.metric("Biochar records",len(df))
                m2.metric("Biochar papers",df.publication_group.nunique())
                m3.metric("Removal observations",int(df.removal_efficiency_pct.notna().sum()))
                m4.metric("qe observations",int(df.adsorption_capacity_qe.notna().sum()))
                flagged_rows = df[df.get("data_quality_flags", "").astype(str).str.len() > 0] if "data_quality_flags" in df else pd.DataFrame()
                if not flagged_rows.empty:
                    with st.expander("Data-quality review · values excluded from model inputs", expanded=False):
                        st.caption("The parser does not guess corrections. Clearly implausible scalar values and multi-setting slash lists are set to missing and listed here. Other source-data errors may still require manual paper verification.")
                        st.dataframe(flagged_rows[[c for c in ["study_id", "DOI", "data_quality_flags"] if c in flagged_rows]], use_container_width=True, hide_index=True)
                st.markdown("#### Top-ranked biochar candidate · screening only")
                if bestmat:
                    optdata=[]
                    for col,label,unit in PARAMETERS:
                        val=bestmat.get(col,np.nan)
                        stat=param_summary[dye][col]
                        optdata.append({"Parameter":label,"Selected observed value":round(float(val),3) if pd.notna(val) else "Not reported",
                            "Unit":unit,"Records with value":stat["records"],"Distinct papers":stat["papers"],
                            "Observed range":f"{stat['min']:.3g}–{stat['max']:.3g}" if stat["min"] is not None else "—"})
                    st.dataframe(pd.DataFrame(optdata),use_container_width=True,hide_index=True)
                    st.markdown(f"**Selected material:** {bestmat.get('biochar_type')} · {bestmat.get('biochar_feedstock')}")
                    qe=float(bestmat.get("pred_adsorption_capacity_qe",np.nan))
                    rem=float(bestmat.get("pred_removal_efficiency_pct",np.nan))
                    score=float(bestmat.get("selection_index",np.nan))
                    q1,q2,q3=st.columns(3)
                    q1.metric("Predicted removal",fmt(rem,"% ",2))
                    q2.metric("Predicted qe",fmt(qe,"mg/g",2))
                    q3.metric("Relative selection index",fmt(score,"/100",1))
                    st.caption("Selection index = 80% paper-held-out removal estimate + 20% paper-held-out qe normalized against the 95th percentile of cross-fitted qe predictions. It is a cross-fitted screening rank, not a calibrated probability or guarantee; selecting the highest among many candidates can still introduce winner's-curse optimism.")
                    st.caption(f"Selected candidate evidence: {bestmat.get('records', 0)} held-out row(s) across {bestmat.get('papers', 0)} paper(s). One-paper support is not independent material replication.")
                    st.caption(f"Selected experimental record: {bestmat.get('best_study_id','—')} · DOI: {bestmat.get('best_DOI','—')}")
                    st.caption("Operating values are selected from real condition rows in the uploaded papers. The dashboard does not create unreported experimental combinations.")
                cvrows=[]
                for target,met in r["metrics"].items():
                    cvrows.append({"Target":target.replace("_"," "),"Records used":met.get("n"),
                        "Paper groups":met.get("groups"),"Estimator":met.get("model","—"),
                        "Nested-CV MAE":met.get("mae"),"Nested-CV RMSE":met.get("rmse"),
                        "Nested-CV R²":met.get("r2"),"Median baseline MAE":met.get("baseline_mae"),
                        "Skill vs baseline (%)":met.get("skill_vs_baseline_pct"),
                        "Paper-balanced MAE":met.get("paper_balanced_mae"),
                        "Min paper MAE":met.get("paper_mae_min"),
                        "Max paper MAE":met.get("paper_mae_max"),
                        "Validation":met.get("status")})
                st.markdown("#### Model validation · paper-held-out nested CV")
                st.dataframe(pd.DataFrame(cvrows),use_container_width=True,hide_index=True)
                st.caption("Outer folds hold out entire DOI/publication groups; model-family selection happens only inside each outer training fold. MAE is in the target's units; R² below zero means worse than a constant-mean predictor. Paper-balanced MAE and the min/max paper MAE show how errors vary across papers. Results remain exploratory because each target has only 4–8 labelled paper groups.")
                # Explain which inputs most influenced each fitted tree ensemble.
                for target,model in r["models"].items():
                    try:
                        names=model.named_steps["prep"].get_feature_names_out()
                        importance=model.named_steps["model"].feature_importances_
                        imp=pd.DataFrame({"Feature":[n.replace("num__","").replace("cat__","") for n in names],
                                          "Importance":importance}).sort_values("Importance",ascending=False).head(10)
                        figimp=px.bar(imp.sort_values("Importance"),x="Importance",y="Feature",orientation="h",
                            title=f"Model feature importance · {target.replace('_',' ')}",template="plotly_dark")
                        figimp.update_layout(height=300,margin=dict(l=8,r=8,t=40,b=8),
                            paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
                        render_plotly(figimp,use_container_width=True)
                        st.caption("Exploratory impurity-based importance from the final full-data model. It is not causal and can favor continuous or high-cardinality features; it should not be treated as unbiased scientific attribution.")
                    except Exception:
                        pass
                sens=parameter_sensitivity(dye,r)
                if not sens.empty:
                    st.markdown("#### Model response across each parameter")
                    st.caption("Each small graph has its own correctly scaled x-axis. Only the named parameter is varied; the other selected inputs are held fixed. The gold marker is the selected experimental condition and the green diamond marks the highest modelled response in the observed range. Tree-model curves can appear step-shaped.")
                    fig=response_subplot(sens,dye,"removal_efficiency_pct")
                    if fig is not None: render_plotly(fig,use_container_width=True,config={"displayModeBar":False})
                    if sens["predicted_qe_mg_g"].notna().any():
                        fig_qe=response_subplot(sens,dye,"adsorption_capacity_qe")
                        if fig_qe is not None: render_plotly(fig_qe,use_container_width=True,config={"displayModeBar":False})
                st.markdown("#### Experimental evidence by parameter")
                # Every parameter has its own evidence graph with DOI-level paper counts and both outcomes.
                for idx in range(0,len(PARAMETERS),2):
                    cols=st.columns(2)
                    for col,(param,label,unit) in zip(cols,PARAMETERS[idx:idx+2]):
                        fig,nrec,npapers=parameter_graph(df,dye,param,label,unit,bestmat.get(param) if bestmat else None)
                        with col:
                            if fig is not None: render_plotly(fig,use_container_width=True)
                            else: st.info(f"No reported values for {label} in this dataset.")
                            st.caption(f"{nrec} numeric records from {npapers} distinct papers.")

    elif selected_page == "Configurations & Reactor":
        st.markdown("### Six reactor configurations")
        st.caption("All sequences are listed from the top feed inlet to the bottom treated-water outlet (downflow). The ranking score is 65% mean predicted dye removal and 35% the lowest individual dye removal, so one weakly treated dye is not hidden by the other two.")
        conf_rows=[]
        for c in configs:
            row={"Option":c["configuration"],"Flow order":" → ".join(c["order"]),
                "Mean removal (%)":round(c["mean_removal"],2),"Minimum dye removal (%)":round(c["min_removal"],2),
                "Vessel ID (m)":round(c["geometry"]["internal_diameter_m"],3),
                "Packed bed height (m)":round(c["geometry"]["packed_height_m"],3),
                "Vessel overall height (m)":round(c["geometry"]["overall_vessel_height_m"],3),
                "Total biochar (kg)":round(c["geometry"]["total_biochar_kg"],2),
                "Pressure drop (kPa)":round(c["geometry"]["total_pressure_drop_Pa"]/1000,3)}
            for dye in DYES: row[f"{DYES[dye]} outlet (mg/L)"]=round(c["final_outlet"][dye],3)
            conf_rows.append(row)
        confdf=pd.DataFrame(conf_rows)
        st.dataframe(confdf,use_container_width=True,hide_index=True)
        st.markdown(f"### Automatically recommended configuration · Option {best['configuration']}")
        st.markdown("  →  ".join(best["order"]))
        if not best.get("meets_all_targets",True):
            st.warning("Outlet target NOT met for: "+", ".join(best["unmet_targets"])+" in every arrangement. Sequence scores differ by <1 point, which is within model error; ties are resolved by lowest adsorbent mass.")
        st.caption(f"Total empty-bed contact time (EBCT): {best['geometry']['total_ebct_min']:.1f} min, versus 60–180 min batch contact in the source data. Pressure drop with 0.25 mm particles would be {best['geometry']['pressure_drop_half_particle_Pa']/1000:.1f} kPa.")
        c1,c2,c3,c4=st.columns(4)
        c1.metric("Mean removal across dyes",fmt(best["mean_removal"],"%",2))
        c2.metric("Lowest individual dye removal",fmt(best["min_removal"],"%",2))
        c3.metric("Packed bed height",fmt(best["geometry"]["packed_height_m"],"m"))
        c4.metric("Vessel overall height",fmt(best["geometry"]["overall_vessel_height_m"],"m"))
        st.caption("Packed bed height is the sum of biochar media only. Overall vessel height also includes the plenum, freeboard, inter-bed clearances, internals, head and flange allowances.")
        # Compare final removal by configuration
        compare=[]
        for c in configs:
            for dye in DYES:
                compare.append({"Configuration":f"Option {c['configuration']}","Dye":dye,"Removal (%)":c["final_removal"][dye]})
        fig=px.bar(pd.DataFrame(compare),x="Configuration",y="Removal (%)",color="Dye",barmode="group",
            title="Final removal by dye across all six sequences",template="plotly_dark")
        fig.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
        render_plotly(fig,use_container_width=True)
        design_compare=[]
        for c in configs:
            for dye in DYES:
                design_compare.append({"Configuration":f"Option {c['configuration']}","Bed role":dye,
                    "Bed height (m)":c["bed_by_role"][dye]["height_m"]})
        fig_h=px.bar(pd.DataFrame(design_compare),x="Configuration",y="Bed height (m)",color="Bed role",
            barmode="group",title="Individual bed heights across all six reactor designs",template="plotly_dark")
        fig_h.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
        render_plotly(fig_h,use_container_width=True)
        fig_p=px.bar(confdf,x="Option",y="Pressure drop (kPa)",title="Total clean-bed pressure drop by configuration",
            template="plotly_dark")
        fig_p.update_layout(height=300,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
        render_plotly(fig_p,use_container_width=True)
        for c in configs:
            with st.expander(f"Option {c['configuration']} · {' → '.join(c['order'])}"):
                model2d_col,metrics_col=st.columns([1.05,1.0],gap="large")
                with model2d_col:
                    render_plotly(reactor_2d_figure(c,basis),use_container_width=True,
                        config={"displayModeBar":False,"scrollZoom":False})
                with metrics_col:
                    st.markdown("#### Option engineering summary")
                    gg=c["geometry"]
                    st.metric("Internal diameter",fmt(gg["internal_diameter_m"],"m"))
                    st.metric("Packed bed height",fmt(gg["packed_height_m"],"m"))
                    st.metric("Vessel overall height",fmt(gg["overall_vessel_height_m"],"m"))
                    st.metric("Total media",fmt(gg["total_biochar_kg"],"kg",2))
                    st.metric("Clean-bed pressure drop",fmt(gg["total_pressure_drop_Pa"]/1000,"kPa",3))
                    st.caption(f"Mean removal {c['mean_removal']:.2f}% · minimum dye removal {c['min_removal']:.2f}% · ranking score {c['score']:.2f}")

                st.markdown("#### Stage-by-stage outlet concentrations and bed performance")
                stage_rows=[]
                for stage in c["stages"]:
                    stage_rows.append({"Flow stage":stage["stage"],"Bed role":stage["bed_role"],"Selected biochar":stage["material"],
                        "Feedstock":stage["feedstock"],"Bed height (m)":round(stage["height_m"],4),
                        "Biochar mass (kg)":round(stage["biochar_mass_kg"],3),
                        "Pressure drop (kPa)":round(stage["pressure_drop_Pa"]/1000,4)})
                st.dataframe(pd.DataFrame(stage_rows),use_container_width=True,hide_index=True)

                formula_col,calc_col=st.columns([0.9,1.55],gap="large")
                with formula_col:
                    st.markdown("#### Calculation formulas used")
                    st.markdown(r"""
**1 · Concentration after a bed**

\(C_{out}=C_{in}(1-\eta/100)\)

**2 · Dye mass removed per hour**

\(\dot m=Q(C_{in}-C_{out})/1000\) kg/h

**3 · Working adsorption capacity**

\(q_{work}=f q_e\), with \(f=0.50\) by default

**4 · Biochar mass for one bed**

\(M=\sum_j \dot m_j t/(q_{work,j}/1000)\)

**5 · Bed volume and height**

\(V=M/\rho_{bulk}\), \(H=V/A\)

**6 · Overall dye removal**

\(\eta_{overall}=(C_0-C_3)/C_0\times100\)

**7 · Pressure drop — Ergun equation**

\(\frac{\Delta P}{L}=\frac{150\mu(1-\epsilon)^2v}{\epsilon^3d_p^2}+\frac{1.75\rho(1-\epsilon)v^2}{\epsilon^3d_p}\)

The pressure drop for each bed is multiplied by that bed's height; the three contributions are summed.
""")
                    st.caption("Units: Q in m³/h, concentration in mg/L, qe in mg/g, time in h, mass in kg, density in kg/m³, area in m² and height in m.")
                with calc_col:
                    st.markdown("#### Calculated load for every dye in every bed")
                    calc_rows=[]
                    for stage in c["stages"]:
                        for dye in DYES:
                            calc_rows.append({
                                "Bed stage":stage["stage"],"Bed role":stage["bed_role"],"Dye":dye,
                                "Stage inlet (mg/L)":round(stage["inlet_by_dye"][dye],4),
                                "Stage outlet (mg/L)":round(stage["outlet_by_dye"][dye],4),
                                "Bed removal (%)":round(stage["removal_by_dye"][dye],3),
                                "Adsorbed load (kg/h)":round(stage["adsorbed_load_kg_h"][dye],6),
                                "Predicted qe (mg/g)":round(stage["qe_by_dye"][dye],3),
                                "Working qe (mg/g)":round(stage["working_qe_by_dye"][dye],3),
                                "Biochar contribution (kg)":round(stage["adsorbent_contribution_kg"][dye],4)
                            })
                    st.dataframe(pd.DataFrame(calc_rows),use_container_width=True,hide_index=True)

                st.markdown("#### Final outlet and overall efficiency calculation")
                st.dataframe(overall_efficiency_table(c),use_container_width=True,hide_index=True)
                st.markdown("#### Dimension calculation summary")
                st.dataframe(sizing_formula_table(c,basis),use_container_width=True,hide_index=True)
        st.divider()
        st.markdown("### Reactor geometry for Fusion 360")
        st.caption("2D engineering section and 3D cutaway use the same bed elevations and dimensions. The 2D view is intended for reading the sequence and proportions; the dimension table below is authoritative for measurements.")
        drawing2d,view3d=st.columns([1.1,0.9],gap="large")
        with drawing2d:
            render_plotly(reactor_2d_figure(best,basis),use_container_width=True,config={"displayModeBar":False,"scrollZoom":False})
        with view3d:
            render_plotly(reactor_figure(best,basis),use_container_width=True,config={"displayModeBar":False,"scrollZoom":False})
        g=best["geometry"]
        dims=[
          ("Vessel internal diameter",g["internal_diameter_m"],"m"),
          ("Vessel outside diameter (shell OD)",g["outer_diameter_m"],"m"),
          ("Shell wall thickness — CAD placeholder",g["wall_thickness_m"],"m"),
          ("Flange outside diameter",g["flange_outer_diameter_m"],"m"),
          ("Support base-ring outside diameter",g["base_ring_outer_diameter_m"],"m"),
          ("Straight shell height",g["straight_shell_height_m"],"m"),
          ("Overall vessel height incl. heads/flanges",g["overall_vessel_height_m"],"m"),
          ("Overall height incl. main nozzles",g["overall_height_including_main_nozzles_m"],"m"),
          ("Overall assembly height incl. support skirt",g["overall_assembly_height_m"],"m"),
          ("Support skirt height",g["support_skirt_height_m"],"m"),
          ("Support skirt wall placeholder",g["support_skirt_wall_m"],"m"),
          ("Support skirt outside diameter",g["support_skirt_outer_diameter_m"],"m"),
          ("Base ring thickness",g["base_ring_thickness_m"],"m"),
          ("Base ring radial width",g["base_ring_radial_width_m"],"m"),
          ("Bottom inlet plenum",g["bottom_plenum_m"],"m"),
          ("Top freeboard",g["top_freeboard_m"],"m"),
          ("Each inter-bed clearance",g["interbed_clearance_each_m"],"m"),
          ("Each bed support plate",g["support_plate_thickness_m"],"m"),
          ("Each retaining screen",g["screen_thickness_m"],"m"),
          ("Top liquid distributor",g["distributor_top_m"],"m"),
          ("Each inter-bed redistributor",g["redistributor_each_m"],"m"),
          ("Inlet/outlet nozzle internal diameter",g["nozzle_inlet_outlet_id_m"],"m"),
          ("Sampling nozzle internal diameter",g["sample_nozzle_id_m"],"m"),
          ("Drain nozzle internal diameter",g["drain_nozzle_id_m"],"m"),
          ("Vent nozzle internal diameter",g["vent_nozzle_id_m"],"m"),
          ("Pressure-tap nozzle internal diameter",g["pressure_tap_nozzle_id_m"],"m"),
          ("Main nozzle extension length",g["nozzle_extension_m"],"m"),
          ("Sample nozzle extension length",g["sample_nozzle_extension_m"],"m"),
          ("Drain nozzle extension length",g["drain_nozzle_extension_m"],"m"),
          ("Vent nozzle extension length",g["vent_nozzle_extension_m"],"m"),
          ("Pressure-tap extension length",g["pressure_tap_extension_m"],"m"),
          ("Maximum screen aperture",g["screen_aperture_max_m"],"m"),
          ("Each head thickness — CAD placeholder",g["head_thickness_each_m"],"m"),
          ("Each flange thickness — CAD placeholder",g["flange_thickness_each_m"],"m"),
        ]
        st.dataframe(pd.DataFrame(dims,columns=["Fusion design parameter","Calculated / assigned value","Unit"]),use_container_width=True,hide_index=True)
        st.caption(f"Shell OD = shell ID + 2 × wall thickness = {g['internal_diameter_m']:.4f} + 2 × {g['wall_thickness_m']:.4f} = {g['outer_diameter_m']:.4f} m. Flange OD is a separate, larger connection dimension.")
        bedcad=pd.DataFrame([{"Flow stage":s["flow_stage"],"Bed role":s["role"],"Material":s["material"],"Feedstock":s["feedstock"],
            "Bed height (m)":s["height_m"],"Bed mass (kg)":s["mass_kg"],
            "Bed volume (m³)":s["volume_m3"],"Start elevation (m)":s["z_start_m"],"End elevation (m)":s["z_end_m"]}
            for s in cad_spec(best,basis)["beds"]])
        st.markdown("#### Exact bed positions and dimensions")
        st.caption("The bed with flow stage 1 is the top bed directly below the feed distributor. Stage 3 is the bottom bed above the treated-water outlet.")
        st.dataframe(bedcad,use_container_width=True,hide_index=True)
        st.markdown("#### How the dimensions are calculated")
        st.dataframe(sizing_formula_table(best,basis),use_container_width=True,hide_index=True)
        st.markdown("#### Main component dimensions for the drawing")
        st.caption(g["mechanical_status"])
        curves=breakthrough_curves(best,basis)
        fig=go.Figure()
        colors={"Congo Red":"#b69cff","Methylene Blue":"#6eb8ff","Reactive Black 5":"#63d8b3"}
        for dye,curve in curves.items():
            fig.add_trace(go.Scatter(x=curve["time_h"],y=curve["C_over_C0"],mode="lines",name=dye,
                line=dict(color=colors[dye],width=2.6)))
        fig.update_layout(template="plotly_dark",height=360,xaxis_title="Operating time (h)",yaxis_title="C/C₀",
            yaxis_range=[0,1.03],paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
        st.markdown("### Screening breakthrough profiles")
        render_plotly(fig,use_container_width=True)
        st.caption("These curves use an idealized capacity-front approximation, not a breakthrough curve fitted to continuous-column data. They are screening profiles, not measured service-life curves.")
        stage_profile=[]
        for stage in best["stages"]:
            for dye in DYES:
                stage_profile.append({"Bed stage":f"{stage['stage']} · {stage['bed_role']}",
                    "Dye":dye,"Outlet concentration (mg/L)":stage["outlet_by_dye"][dye]})
        fig_stage=px.line(pd.DataFrame(stage_profile),x="Bed stage",y="Outlet concentration (mg/L)",
            color="Dye",markers=True,title="How each dye concentration changes after each bed",template="plotly_dark")
        fig_stage.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
        render_plotly(fig_stage,use_container_width=True)
        spec=cad_spec(best,basis)

        fusion_payload={"project":"DyeFlow Reactor Model","selected_configuration":best["configuration"],"bed_order":best["order"],
            "flow_m3_h":best["flow_m3_h"],"geometry":spec,"configuration_results":conf_rows}
        st.download_button("Download Fusion 360 design input (JSON)",json.dumps(fusion_payload,indent=2),"DyeFlow_Fusion_Design.json","application/json")
        st.download_button("Download Fusion 360 generator script",Path(ROOT/"Fusion360"/"DyeFlow_Fusion360_Generator"/"DyeFlow_Fusion360_Generator.py").read_text(encoding="utf-8"),
            "DyeFlow_Fusion360_Generator.py","text/x-python")

        # unity_payload = make_unity_payload(best, basis)

        # Let the user choose which configuration to send to Unity (defaults to `best`)
        cfg_options = [c["configuration"] for c in configs]
        cfg_by_id = {c["configuration"]: c for c in configs}
        recommended_cfg_id = best["configuration"]
        default_idx = cfg_options.index(recommended_cfg_id) if recommended_cfg_id in cfg_options else 0

        chosen_unity_cfg_id = st.selectbox(
            "Configuration to send to Unity",
            options=cfg_options,
            index=default_idx,
            key="unity_cfg_select",
            format_func=lambda cfg_id: (
                f"Option {cfg_id} (Recommended)"
                if cfg_id == recommended_cfg_id
                else f"Option {cfg_id} (Alternative)"
            ),
        )
        selected_unity_cfg = cfg_by_id[chosen_unity_cfg_id]
        json_text = write_unity_json_fast(selected_unity_cfg, basis, "Configurations")

        st.download_button(
            "Download Unity Reactor Data (JSON)",
            json_text,
            "DyeFlow_Unity_Design.json",
            "application/json",
        )


        report=io.BytesIO()
        with pd.ExcelWriter(report,engine="openpyxl") as writer:
            confdf.to_excel(writer,sheet_name="6 Configurations",index=False)
            pd.DataFrame(dims,columns=["Design parameter","Value","Unit"]).to_excel(writer,sheet_name="Fusion Dimensions",index=False)
            bedcad.to_excel(writer,sheet_name="Bed Coordinates",index=False)
            pd.DataFrame([{"Dye":d,"Inlet mg/L":best["inlet"][d],"Outlet mg/L":best["final_outlet"][d],
                "Removal %":best["final_removal"][d]} for d in DYES]).to_excel(writer,sheet_name="Outlet Results",index=False)
        st.download_button("Download engineering design workbook",report.getvalue(),"DyeFlow_Engineering_Design.xlsx",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


    elif selected_page == "Graphs & Simulation":
        st.markdown("### Complete performance graph suite")
        st.caption("All plots below are generated from the current three-dye datasets, fitted models and six reactor simulations.")
        graph_tabs=st.tabs(["Breakthrough","Actual vs predicted","Dye removal","Bed heights","Pressure drop","Configuration comparison","Optimum response","3D configurations"])

        # Breakthrough curves for every dye across all six candidate sequences.
        with graph_tabs[0]:
            st.markdown("#### Breakthrough profiles · each dye, all six configurations")
            st.caption("Each line is an idealized screening capacity-front illustration for a different bed sequence. The capacity sizing uses the chosen operating duration, so its service-hour estimate is not an independent lifetime forecast. These are not experimentally fitted fixed-bed breakthrough curves.")
            config_curves={c["configuration"]:breakthrough_curves(c,basis) for c in configs}
            dye_break_tabs=st.tabs(list(DYES.keys()))
            for dye,subtab in zip(DYES,dye_break_tabs):
                with subtab:
                    fig=go.Figure()
                    for c in configs:
                        curve=config_curves[c["configuration"]][dye]
                        fig.add_trace(go.Scatter(x=curve["time_h"],y=curve["C_over_C0"],mode="lines",
                            name=f"Option {c['configuration']} · {' → '.join(c['order'])}",
                            line=dict(width=2.2),hovertemplate="Time: %{x:.2f} h<br>C/C₀: %{y:.3f}<extra>%{fullData.name}</extra>"))
                    fig.update_layout(template="plotly_dark",height=430,xaxis_title="Operating time (h)",
                        yaxis_title="Normalised outlet concentration, C/C₀",yaxis_range=[0,1.03],
                        paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",
                        legend=dict(orientation="h",y=-.28),margin=dict(l=10,r=10,t=20,b=100))
                    render_plotly(fig,use_container_width=True)
                    service_rows=[{"Option":f"Option {c['configuration']}","Sequence":" → ".join(c["order"]),
                        "Capacity-based service estimate (h)":round(config_curves[c["configuration"]][dye]["service_h"],2),
                        "Target crossing estimate (h)":config_curves[c["configuration"]][dye]["target_crossing_h"],
                        "Target met initially":config_curves[c["configuration"]][dye]["target_met_initially"]} for c in configs]
                    st.dataframe(pd.DataFrame(service_rows),use_container_width=True,hide_index=True)

        # Only independent nested paper-held-out predictions are plotted; no in-sample points are presented as validation.
        with graph_tabs[1]:
            st.markdown("#### Actual vs predicted model results")
            st.caption("Points are nested, paper-group out-of-fold predictions where at least four labelled paper groups are available. The final model is trained on all usable rows, while the displayed validation points come from folds that excluded each paper.")
            actual_tabs=st.tabs(list(DYES.keys()))
            for dye,subtab in zip(DYES,actual_tabs):
                with subtab:
                    r=results[dye]
                    for target,met in r["metrics"].items():
                        points=met.get("actual_predicted",[])
                        if not points:
                            st.info(f"{target.replace('_',' ')}: no independent paper-held-out predictions are available; training-fit values are not shown as validation.")
                            continue
                        plotdf=pd.DataFrame(points)
                        label="Removal efficiency (%)" if target=="removal_efficiency_pct" else "Adsorption capacity qe (mg/g)"
                        fig=px.scatter(plotdf,x="actual",y="predicted",hover_data=["study_id","DOI","biochar_type"],
                            title=f"{dye} · {label}",labels={"actual":f"Actual {label}","predicted":f"Predicted {label}"},
                            template="plotly_dark")
                        lo=float(min(plotdf.actual.min(),plotdf.predicted.min()))
                        hi=float(max(plotdf.actual.max(),plotdf.predicted.max()))
                        pad=max((hi-lo)*.05,1e-6)
                        fig.add_shape(type="line",x0=lo-pad,y0=lo-pad,x1=hi+pad,y1=hi+pad,
                            line=dict(color="#f4c66a",dash="dash",width=2))
                        fig.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",
                            margin=dict(l=10,r=10,t=45,b=10))
                        render_plotly(fig,use_container_width=True)
                        st.caption(f"{met.get('prediction_basis','Prediction basis not recorded')} · {met.get('n',len(points))} rows / {met.get('groups',0)} papers · MAE: {fmt(met.get('mae'))} · baseline MAE: {fmt(met.get('baseline_mae'))} · R²: {fmt(met.get('r2'))} · bias: {fmt(met.get('bias'))}")

        # Removal and outlet comparison across every arrangement.
        with graph_tabs[2]:
            st.markdown("#### Dye removal comparison")
            rem_rows=[]; outlet_rows=[]
            for c in configs:
                for dye in DYES:
                    rem_rows.append({"Configuration":f"Option {c['configuration']}","Sequence":" → ".join(c["order"]),
                        "Dye":dye,"Removal (%)":c["final_removal"][dye]})
                    outlet_rows.append({"Configuration":f"Option {c['configuration']}","Dye":dye,
                        "Outlet concentration (mg/L)":c["final_outlet"][dye]})
            fig=px.bar(pd.DataFrame(rem_rows),x="Configuration",y="Removal (%)",color="Dye",barmode="group",
                title="Final removal efficiency by dye and configuration",template="plotly_dark",
                hover_data=["Sequence"])
            fig.update_layout(height=390,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig,use_container_width=True)
            fig2=px.line(pd.DataFrame(outlet_rows),x="Configuration",y="Outlet concentration (mg/L)",
                color="Dye",markers=True,title="Final outlet concentration across six configurations",template="plotly_dark")
            fig2.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig2,use_container_width=True)

        # Individual bed heights by configuration.
        with graph_tabs[3]:
            st.markdown("#### Individual bed height comparison")
            heights=[]
            for c in configs:
                for dye,bed in c["bed_by_role"].items():
                    heights.append({"Configuration":f"Option {c['configuration']}","Bed role":dye,
                        "Bed height (m)":bed["height_m"],"Biochar mass (kg)":bed["biochar_mass_kg"]})
            hdf=pd.DataFrame(heights)
            fig=px.bar(hdf,x="Configuration",y="Bed height (m)",color="Bed role",barmode="group",
                title="Calculated height of each dye bed in every configuration",template="plotly_dark",
                hover_data=["Biochar mass (kg)"])
            fig.update_layout(height=390,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig,use_container_width=True)
            fig2=px.bar(hdf,x="Configuration",y="Biochar mass (kg)",color="Bed role",barmode="stack",
                title="Biochar mass requirement by bed and configuration",template="plotly_dark")
            fig2.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig2,use_container_width=True)

        # Pressure drop comparison both per bed and total.
        with graph_tabs[4]:
            st.markdown("#### Pressure-drop comparison")
            pressure=[]; pressure_total=[]
            for c in configs:
                total=0.0
                for stage in c["stages"]:
                    val=stage["pressure_drop_Pa"]/1000
                    pressure.append({"Configuration":f"Option {c['configuration']}","Bed":stage["bed_role"],"Pressure drop (kPa)":val})
                    total+=val
                pressure_total.append({"Configuration":f"Option {c['configuration']}","Total pressure drop (kPa)":total})
            fig=px.bar(pd.DataFrame(pressure),x="Configuration",y="Pressure drop (kPa)",color="Bed",barmode="stack",
                title="Pressure drop contribution from each packed bed",template="plotly_dark")
            fig.update_layout(height=380,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig,use_container_width=True)
            fig2=px.bar(pd.DataFrame(pressure_total),x="Configuration",y="Total pressure drop (kPa)",
                title="Total clean-bed pressure drop by configuration",template="plotly_dark")
            fig2.update_layout(height=320,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig2,use_container_width=True)
            cumulative=[]
            for c in configs:
                total_dp=0.0
                for stage in c["stages"]:
                    total_dp += stage["pressure_drop_Pa"]/1000
                    cumulative.append({"Stage":"After bed "+str(stage["stage"]),
                        "Configuration":f"Option {c['configuration']} · {' → '.join(c['order'])}",
                        "Cumulative pressure drop (kPa)":total_dp})
            fig3=px.line(pd.DataFrame(cumulative),x="Stage",y="Cumulative pressure drop (kPa)",
                color="Configuration",markers=True,title="Cumulative pressure drop through the bed sequence",template="plotly_dark")
            fig3.update_layout(height=390,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)",
                legend=dict(orientation="h",y=-.35),margin=dict(b=120))
            render_plotly(fig3,use_container_width=True)

        # Broad configuration comparison including reactor dimensions and score.
        with graph_tabs[5]:
            st.markdown("#### Configuration comparison")
            comp=[]
            for c in configs:
                comp.append({"Configuration":f"Option {c['configuration']}","Sequence":" → ".join(c["order"]),
                    "Mean removal (%)":c["mean_removal"],"Minimum dye removal (%)":c["min_removal"],
                    "Selection score":c["score"],"Packed height (m)":c["geometry"]["packed_height_m"],
                    "Vessel height (m)":c["geometry"]["overall_vessel_height_m"],
                    "Internal diameter (m)":c["geometry"]["internal_diameter_m"],
                    "External diameter (m)":c["geometry"]["outer_diameter_m"],
                    "Pressure drop (kPa)":c["geometry"]["total_pressure_drop_Pa"]/1000,
                    "Biochar (kg)":c["geometry"]["total_biochar_kg"]})
            compdf=pd.DataFrame(comp)
            st.dataframe(compdf,use_container_width=True,hide_index=True)
            fig=px.bar(compdf,x="Configuration",y="Mean removal (%)",color="Minimum dye removal (%)",
                hover_data=["Sequence","Selection score","Pressure drop (kPa)","Vessel height (m)"],
                title="Overall treatment performance by configuration",template="plotly_dark")
            fig.update_layout(height=380,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig,use_container_width=True)
            fig2=px.bar(compdf,x="Configuration",y="Vessel height (m)",title="Overall vessel height by configuration",template="plotly_dark")
            fig2.update_layout(height=320,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig2,use_container_width=True)

        # Optimum response graphs, both predicted outcomes for all parameters.
        with graph_tabs[6]:
            st.markdown("#### Optimum parameter graphs")
            st.caption("The gold vertical marker in the literature evidence plots identifies the selected observed condition. Response curves vary one parameter at a time while holding the other selected features constant.")
            optimum_dye_tabs=st.tabs(list(DYES.keys()))
            for dye,subtab in zip(DYES,optimum_dye_tabs):
                with subtab:
                    sens=parameter_sensitivity(dye,results[dye])
                    if sens.empty:
                        st.info("There are not enough numeric ranges and model outcomes to draw sensitivity curves for this dye.")
                    else:
                        st.caption("Each subplot varies one input across its observed literature range while holding other selected inputs constant. The gold marker is the selected observed value; the green diamond is the highest modelled response in that parameter's range. These are one-factor-at-a-time screening curves, not a jointly validated optimum.")
                        opt_rows=[]
                        for pkey, group in sens.groupby("parameter",sort=False):
                            meta=next((p for p in PARAMETERS if p[0]==pkey),None)
                            if meta is None: continue
                            peak=group.loc[group["predicted_removal_pct"].idxmax()]
                            qgroup=group.dropna(subset=["predicted_qe_mg_g"])
                            qpeak=qgroup.loc[qgroup["predicted_qe_mg_g"].idxmax()] if not qgroup.empty else None
                            opt_rows.append({"Parameter":meta[1],"Selected observed value":peak["selected_value"],"Removal-response peak value":peak["value"],"Peak predicted removal (%)":peak["predicted_removal_pct"],"qe-response peak value":qpeak["value"] if qpeak is not None else np.nan,"Peak predicted qe (mg/g)":qpeak["predicted_qe_mg_g"] if qpeak is not None else np.nan,"Unit":meta[2]})
                        st.dataframe(pd.DataFrame(opt_rows),use_container_width=True,hide_index=True)
                        fig=response_subplot(sens,dye,"removal_efficiency_pct")
                        if fig is not None: render_plotly(fig,use_container_width=True,config={"displayModeBar":False})
                        if sens["predicted_qe_mg_g"].notna().any():
                            fig2=response_subplot(sens,dye,"adsorption_capacity_qe")
                            if fig2 is not None: render_plotly(fig2,use_container_width=True,config={"displayModeBar":False})

        # Six separately explorable 3D reactors, each generated from its own calculated bed order.
        with graph_tabs[7]:
            st.markdown("#### 2D and 3D reactor models · all six configurations")
            st.caption("Each option has its own 2D longitudinal section and 3D cutaway, generated from the same calculated bed elevations. Stage 1 is directly below the top feed distributor and flow is downward.")
            reactor_tabs=st.tabs([f"Option {c['configuration']}" for c in configs])
            for c,subtab in zip(configs,reactor_tabs):
                with subtab:
                    st.markdown(f"**Downflow sequence:** {' → '.join(c['order'])}")
                    draw2d,draw3d=st.columns([1.1,0.9],gap="large")
                    with draw2d:
                        render_plotly(reactor_2d_figure(c,basis),use_container_width=True,
                            config={"displayModeBar":False,"scrollZoom":False})
                    with draw3d:
                        render_plotly(reactor_figure(c,basis),use_container_width=True,
                            config={"displayModeBar":False,"scrollZoom":False})
                    stgrows=[]
                    for stage in c["stages"]:
                        stgrows.append({"Flow stage":stage["stage"],"Bed":stage["bed_role"],
                            "Biochar":stage["material"],"Feedstock":stage["feedstock"],
                            "Bed height (m)":stage["height_m"],"Media (kg)":stage["biochar_mass_kg"],
                            "Pressure drop (kPa)":stage["pressure_drop_Pa"]/1000})
                    st.dataframe(pd.DataFrame(stgrows),use_container_width=True,hide_index=True)
                    resultrows=[{"Dye":dye,"Inlet (mg/L)":c["inlet"][dye],"Outlet after train (mg/L)":c["final_outlet"][dye],
                        "Total removal (%)":c["final_removal"][dye]} for dye in DYES]
                    st.dataframe(pd.DataFrame(resultrows),use_container_width=True,hide_index=True)
                    profile=[]
                    for stage in c["stages"]:
                        for dye in DYES:
                            profile.append({"Bed stage":f"After {stage['stage']} · {stage['bed_role']}",
                                "Dye":dye,"Outlet concentration (mg/L)":stage["outlet_by_dye"][dye]})
                    fig_profile=px.line(pd.DataFrame(profile),x="Bed stage",y="Outlet concentration (mg/L)",
                        color="Dye",markers=True,title=f"Option {c['configuration']} · concentration profile through its three beds",
                        template="plotly_dark")
                    fig_profile.update_layout(height=330,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
                    render_plotly(fig_profile,use_container_width=True)
                    st.markdown(f"Option {c['configuration']} places **{c['order'][0]}** first, followed by **{c['order'][1]}** and **{c['order'][2]}**. Its predicted mean removal is **{c['mean_removal']:.2f}%**, with a minimum individual dye removal of **{c['min_removal']:.2f}%**. Total clean-bed pressure drop is **{c['geometry']['total_pressure_drop_Pa']/1000:.3f} kPa** and packed height is **{c['geometry']['packed_height_m']:.3f} m**.")

    elif selected_page == "What-If Simulator":
        st.markdown("### What-If Simulator")
        st.caption("Start from the automatically selected literature-backed settings. Change any process or material variable and recalculate all six configurations, bed sizes, pressure drop and reactor drawings.")
        recommended={d:results[d]["scenario"] for d in DYES}
        material_options={}
        for dye in DYES:
            mats=results[dye]["materials"]
            material_options[dye]=[f"{x['biochar_type']} | {x['biochar_feedstock']}" for _,x in mats.head(40).iterrows()]
        st.caption("Particle-size values written with negative sieve notation (for example, −75 µm) are normalized to the positive nominal sieve cut. Missing or out-of-range experimental defaults are replaced with safe starter values; you can edit them before running the scenario.")
        with st.form("whatif_form"):
            st.markdown("#### Process scale")
            c1,c2,c3,c4=st.columns(4)
            flow=c1.number_input("Wastewater flow (m³/h)",min_value=0.001,value=float(basis["flow_m3_h"]),step=0.1)
            hours=c2.number_input("Operating duration (h)",min_value=0.1,value=float(basis["operating_hours"]),step=1.0)
            bulk=c3.number_input("Packed bulk density (kg/m³)",min_value=10.0,value=float(basis["bulk_density_kg_m3"]),step=10.0)
            velocity=c4.number_input("Superficial velocity (m/h)",min_value=0.05,value=float(basis["superficial_velocity_m_h"]),step=0.5)
            derived_diameter=(4*flow/(np.pi*velocity))**0.5
            st.caption(f"Automatically derived internal diameter at this flow and velocity: {derived_diameter:.3f} m")
            override_diameter=st.checkbox("Override the calculated internal diameter",value=False)
            diameter_override=st.number_input("Internal diameter (m)",min_value=0.05,value=float(derived_diameter),step=0.01) if override_diameter else None
            wall_mm=st.number_input("CAD shell wall placeholder (mm)",min_value=1.0,value=float(basis["wall_thickness_m"]*1000),step=0.5)
            c5,c6,c7=st.columns(3)
            porosity=c5.slider("Bed void fraction",0.20,0.80,float(basis["porosity"]),0.01)
            particle=c6.number_input("Particle diameter (mm)",min_value=0.05,value=float(basis["particle_diameter_m"]*1000),step=0.05)
            workfrac=c7.slider("Working fraction of predicted qe",0.05,0.90,0.50,0.05)
            bed_gap=st.number_input("Clearance between beds (m)",min_value=0.01,value=float(basis["bed_gap_m"]),step=0.01)
            st.markdown("#### Wastewater feed and outlet objectives")
            st.caption("Outlet values are target checks. They are compared with the modelled outlet; the model does not force a target to be met.")
            inlets={}; outlets={}
            cols=st.columns(3)
            for col,dye in zip(cols,DYES):
                with col:
                    st.markdown(f"**{dye}**")
                    inlets[dye]=st.number_input(f"Inlet (mg/L) · {dye}",min_value=0.01,value=float(basis["inlet_mg_L"][dye]),key=f"wi_{dye}")
                    outlets[dye]=st.number_input(f"Target outlet (mg/L) · {dye}",min_value=0.0,value=float(basis["outlet_mg_L"][dye]),key=f"wo_{dye}")
            st.markdown("#### Bed material and operating conditions")
            materials={}; conditions_by_bed={}
            bedcols=st.columns(3)
            for col,dye in zip(bedcols,DYES):
                with col:
                    st.markdown(f"**{dye} bed**")
                    opts=material_options[dye]
                    default_label=opts[0] if opts else "No biochar candidate"
                    chosen=st.selectbox(f"Biochar · {dye}",opts,index=0 if opts else None,key=f"wm_{dye}")
                    if opts:
                        chosen_row=results[dye]["materials"].loc[
                            (results[dye]["materials"]["biochar_type"].astype(str)+" | "+
                             results[dye]["materials"]["biochar_feedstock"].astype(str))==chosen].iloc[0].to_dict()
                        materials[dye]=chosen_row
                    else: materials[dye]=recommended[dye] or {}
                    mat=materials[dye] or {}
                    # Guard against invalid or missing literature values before creating widgets.
                    # The particle-size abs() also handles sieve notation such as -25 or -75 µm.
                    pyrolysis_default=safe_widget_default(mat.get("pyrolysis_temp_c"),500.0,minimum=0.0,maximum=1500.0)
                    particle_default=safe_widget_default(mat.get("particle_size_um"),500.0,minimum=1.0,maximum=10000.0,absolute=True)
                    dosage_default=safe_widget_default(mat.get("adsorbent_dosage_g/L"),2.0,minimum=0.01,maximum=1000.0)
                    ph_default=safe_widget_default(mat.get("solution_ph"),7.0,minimum=0.0,maximum=14.0)
                    temp_default=safe_widget_default(mat.get("temperature_c"),25.0,minimum=0.0,maximum=200.0)
                    time_default=safe_widget_default(mat.get("contact_time_min"),60.0,minimum=0.1,maximum=10080.0)
                    rpm_default=safe_widget_default(mat.get("agitation_rpm"),150.0,minimum=0.0,maximum=10000.0)
                    conditions_by_bed[dye]={
                        "pyrolysis_temp_c":st.number_input(f"Pyrolysis temp (°C) · {dye}",min_value=0.0,max_value=1500.0,value=pyrolysis_default,key=f"wp_{dye}"),
                        "particle_size_um":st.number_input(f"Particle size (µm) · {dye}",min_value=1.0,max_value=10000.0,value=particle_default,key=f"wsize_{dye}"),
                        "adsorbent_dosage_g/L":st.number_input(f"Dosage (g/L) · {dye}",min_value=0.01,max_value=1000.0,value=dosage_default,key=f"wdose_{dye}"),
                        "solution_ph":st.number_input(f"pH · {dye}",min_value=0.0,max_value=14.0,value=ph_default,key=f"wph_{dye}"),
                        "temperature_c":st.number_input(f"Temperature (°C) · {dye}",min_value=0.0,max_value=200.0,value=temp_default,key=f"wtemp_{dye}"),
                        "contact_time_min":st.number_input(f"Contact time (min) · {dye}",min_value=0.1,max_value=10080.0,value=time_default,key=f"wt_{dye}"),
                        "agitation_rpm":st.number_input(f"Agitation (rpm) · {dye}",min_value=0.0,max_value=10000.0,value=rpm_default,key=f"wrpm_{dye}")
                    }
            submitted=st.form_submit_button("Run What-If Simulation",type="primary",use_container_width=True)
        if submitted:
            scenario={"flow_m3_h":flow,"operating_hours":hours,"bulk_density_kg_m3":bulk,
                "superficial_velocity_m_h":velocity,"porosity":porosity,"particle_diameter_m":particle/1000,
                "working_fraction":workfrac,"inlet_mg_L":inlets,"outlet_mg_L":outlets,
                "materials":materials,"conditions_by_bed":conditions_by_bed,"bed_gap_m":bed_gap,
                "internal_diameter_m":diameter_override,"wall_thickness_m":wall_mm/1000.0}
            st.session_state["whatif_scenario"]=scenario
            st.session_state["whatif_configs"]=optimize_configurations(results,basis,scenario)
        if "whatif_configs" in st.session_state:
            wc=st.session_state["whatif_configs"]; wbest=wc[0]
            st.markdown("### Updated scenario results")
            st.markdown("**Best estimated arrangement:** "+" → ".join(wbest["order"]))
            x1,x2,x3,x4=st.columns(4)
            x1.metric("Internal diameter",fmt(wbest["geometry"]["internal_diameter_m"],"m"))
            x2.metric("Packed bed height",fmt(wbest["geometry"]["packed_height_m"],"m"))
            x3.metric("Vessel overall height",fmt(wbest["geometry"]["overall_vessel_height_m"],"m"))
            x4.metric("Pressure drop",fmt(wbest["geometry"]["total_pressure_drop_Pa"]/1000,"kPa",3))
            wrows=[]
            for c in wc:
                wrows.append({"Option":c["configuration"],"Sequence":" → ".join(c["order"]),
                    "Mean removal (%)":c["mean_removal"],"Packed bed height (m)":c["geometry"]["packed_height_m"],
                    "Vessel overall height (m)":c["geometry"]["overall_vessel_height_m"],
                    "Total biochar (kg)":c["geometry"]["total_biochar_kg"],"Pressure drop (kPa)":c["geometry"]["total_pressure_drop_Pa"]/1000})
            st.dataframe(pd.DataFrame(wrows),use_container_width=True,hide_index=True)
            st.markdown("#### Target outlet check · best arrangement")
            target_rows = [{
                "Dye": dye,
                "Target outlet (mg/L)": assessment["target_outlet_mg_L"],
                "Predicted outlet (mg/L)": assessment["predicted_outlet_mg_L"],
                "Target met": "Yes" if assessment["target_met"] else "No",
                "Margin (mg/L)": assessment["margin_mg_L"],
            } for dye, assessment in wbest["target_assessment"].items()]
            st.dataframe(pd.DataFrame(target_rows),use_container_width=True,hide_index=True)
            st.caption("Outlet targets are acceptance checks, not forced predictions. The current literature model does not estimate how performance changes with added bed mass, so changing a target does not automatically force the design to meet it.")
            focus_label=st.selectbox("Inspect detailed simulation for",[
                f"Option {c['configuration']} · {' → '.join(c['order'])}" for c in wc],
                index=0,key="whatif_focus")
            focus_idx=[f"Option {c['configuration']} · {' → '.join(c['order'])}" for c in wc].index(focus_label)
            focus=wc[focus_idx]

            #focus = wc[focus_idx]
            scenario_basis = dict(basis)
            scenario_basis.update(st.session_state.get("whatif_scenario", {}))

            st.caption(
                "What-If results will not overwrite the main Unity configuration automatically. "
                "Use the button below only when you deliberately want to send this What-If option to Unity."
            )
            if st.button("Send selected What-If configuration to Unity now", key="manual_sync_whatif_unity"):
                write_unity_json_fast(focus, scenario_basis, "What-If")
            
            st.markdown("#### Selected what-if configuration")
            st.write(" → ".join(focus["order"]))
            st.dataframe(pd.DataFrame([{"Bed":stage["bed_role"],"Material":stage["material"],
                "Height (m)":stage["height_m"],"Biochar mass (kg)":stage["biochar_mass_kg"],
                "Bed pressure drop (kPa)":stage["pressure_drop_Pa"]/1000} for stage in focus["stages"]]),
                use_container_width=True,hide_index=True)
            vals=[]
            for c in wc:
                for dye in DYES:
                    vals.append({"Option":f"Option {c['configuration']}","Dye":dye,"Removal (%)":c["final_removal"][dye]})
            fig=px.bar(pd.DataFrame(vals),x="Option",y="Removal (%)",color="Dye",barmode="group",
                title="What-if removal performance across all six arrangements",template="plotly_dark")
            fig.update_layout(height=350,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig,use_container_width=True)
            st.markdown("#### Changed bed heights")
            st.dataframe(pd.DataFrame([{"Bed role":stage["bed_role"],"Selected material":stage["material"],
                "Height (m)":stage["height_m"],"Biochar required (kg)":stage["biochar_mass_kg"],
                "Pressure drop (kPa)":stage["pressure_drop_Pa"]/1000} for stage in focus["stages"]]),
                use_container_width=True,hide_index=True)
            st.markdown("#### Updated calculation by dye and bed")
            whatif_calc=[]
            for stage in focus["stages"]:
                for dye in DYES:
                    whatif_calc.append({"Bed":stage["bed_role"],"Dye":dye,
                        "Stage inlet (mg/L)":stage["inlet_by_dye"][dye],
                        "Stage outlet (mg/L)":stage["outlet_by_dye"][dye],
                        "Adsorbed load (kg/h)":stage["adsorbed_load_kg_h"][dye],
                        "Predicted qe (mg/g)":stage["qe_by_dye"][dye],
                        "Bed adsorbent contribution (kg)":stage["adsorbent_contribution_kg"][dye]})
            st.dataframe(pd.DataFrame(whatif_calc),use_container_width=True,hide_index=True)
            st.markdown("#### Updated overall removal calculation")
            st.dataframe(overall_efficiency_table(focus),use_container_width=True,hide_index=True)
            scenario_basis=dict(basis)
            scenario_basis.update(st.session_state.get("whatif_scenario",{}))
            st.markdown("#### Updated engineering sizing calculations")
            st.dataframe(sizing_formula_table(focus,scenario_basis),use_container_width=True,hide_index=True)
            st.markdown("#### Updated 2D and 3D reactor preview")
            whatif2d,whatif3d=st.columns([1.1,0.9],gap="large")
            with whatif2d:
                render_plotly(reactor_2d_figure(focus,scenario_basis),use_container_width=True,
                    config={"displayModeBar":False,"scrollZoom":False})
            with whatif3d:
                render_plotly(reactor_figure(focus,scenario_basis),use_container_width=True,
                    config={"displayModeBar":False,"scrollZoom":False})
            st.markdown("#### Updated outlet concentration")
            st.dataframe(pd.DataFrame([{"Dye":d,"Inlet (mg/L)":focus["inlet"][d],
                "Outlet (mg/L)":focus["final_outlet"][d],"Removal (%)":focus["final_removal"][d]} for d in DYES]),
                use_container_width=True,hide_index=True)
            stage_profile=[]
            for stage in focus["stages"]:
                for dye in DYES:
                    stage_profile.append({"Bed stage":f"{stage['stage']} · {stage['bed_role']}",
                        "Dye":dye,"Outlet concentration (mg/L)":stage["outlet_by_dye"][dye]})
            fig_stage=px.line(pd.DataFrame(stage_profile),x="Bed stage",y="Outlet concentration (mg/L)",
                color="Dye",markers=True,title="What-if concentration profile through the selected sequence",template="plotly_dark")
            fig_stage.update_layout(height=330,paper_bgcolor="rgba(0,0,0,0)",plot_bgcolor="rgba(0,0,0,0)")
            render_plotly(fig_stage,use_container_width=True)
            curves=breakthrough_curves(focus,basis)
            fig=go.Figure()
            for dye,curve in curves.items():
                fig.add_trace(go.Scatter(x=curve["time_h"],y=curve["C_over_C0"],mode="lines",name=dye))
            fig.update_layout(template="plotly_dark",height=330,xaxis_title="Time (h)",yaxis_title="C/C₀",yaxis_range=[0,1])
            render_plotly(fig,use_container_width=True)
            st.download_button("Download What-If Fusion JSON",json.dumps({
                "project":"DyeFlow Reactor Model","selected_configuration":focus["configuration"],
                "bed_order":focus["order"],"flow_m3_h":focus["flow_m3_h"],
                "geometry":cad_spec(focus,scenario_basis)},indent=2),
                "DyeFlow_WhatIf_Fusion.json","application/json")
