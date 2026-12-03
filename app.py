"""
Dashboard Aksesibilitas dan Optimasi Lokasi Halte BRT Koridor VII
Wonogiri - Sukoharjo - Surakarta

Halaman:
  1. Dashboard              -> peta + KPI skenario terpilih + ringkasan antar skenario
  2. Perbandingan Skenario  -> Eksisting vs A1 dan Eksisting vs A2 (peta berdampingan)
  3. Perubahan Halte        -> pemetaan halte lama ke lokasi A1 / A2
  4. Fasilitas              -> fasilitas yang terjangkau halte
  5. Rekomendasi & Catatan  -> rekomendasi lokasi prioritas + catatan interpretasi
"""
from __future__ import annotations

import html as html_lib
import inspect
import re
from datetime import date
from pathlib import Path

import geopandas as gpd
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import folium
from folium import plugins as folium_plugins
import plotly.graph_objects as go

# ============================================================
# 1. KONFIGURASI DASAR
# ============================================================
st.set_page_config(
    page_title="Dashboard Aksesibilitas BRT Koridor VII",
    page_icon="🚌",
    layout="wide",
    initial_sidebar_state="collapsed",
)

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
METRICS_FILE = DATA_DIR / "scenario_metrics.csv"
RECOMMENDATIONS_FILE = DATA_DIR / "recommendations.csv"
FACILITY_ACCESS_FILE = DATA_DIR / "facility_accessibility_by_scenario.csv"
FACILITY_PAIRS_FILE = DATA_DIR / "facility_stop_pairs_within_400m.csv"
FACILITY_TYPE_SUMMARY_FILE = DATA_DIR / "facility_accessibility_summary_by_type.csv"
A1_MAPPING_FILE = DATA_DIR / "a1_relocation_mapping.csv"
A2_CROSSWALK_FILE = DATA_DIR / "a2_nearest_crosswalk.csv"
A2_SELECTED_FILE = DATA_DIR / "a2_selected_locations.csv"

GPKG_FILES = {
    "roads": DATA_DIR / "roads.gpkg",
    "corridor": DATA_DIR / "corridor.gpkg",
    "boundaries": DATA_DIR / "boundaries.gpkg",
    "demand": DATA_DIR / "demand.gpkg",
    "stops": DATA_DIR / "stops.gpkg",
    "service_area": DATA_DIR / "service_area.gpkg",
    "facilities": DATA_DIR / "facility_accessibility_by_scenario.gpkg",
}

# File hasil generator service area 400 m untuk masing-masing skenario.
# Folder dicari di samping app.py, satu tingkat di atas app.py, lokasi ROOT
# penelitian, dan folder data dashboard.
SERVICE_AREA_FILENAMES = {
    "Existing": "service_area_existing_400m.gpkg",
    "A1": "service_area_a1_400m.gpkg",
    "A2": "service_area_a2_400m.gpkg",
}
SERVICE_AREA_DIRS = (
    BASE_DIR / "HASIL_SERVICE_AREA_PYTHON",
    DATA_DIR,
)

FIELD = {
    "scenario": "scenario",
    "demand_weight": "demand_populasi",
    "stop_id": "stop_id",
    "facility_type": "facility_type",
    "status_prefix": "status_",
}

SCENARIO_LABELS = {
    "Existing": "Eksisting",
    "A1": "A1 - Relokasi lokal",
    "A2": "A2 - Redistribusi koridor",
}
SHORT_LABELS = {"Existing": "Eksisting", "A1": "A1", "A2": "A2"}

# Warna + bentuk simbol halte: tiap skenario punya warna DAN bentuk berbeda,
# jadi tetap terbaca walaupun warnanya berdekatan / dilihat orang buta warna.
SCENARIO_COLORS = {"Existing": "#2563EB", "A1": "#C026D3", "A2": "#F97316"}
SCENARIO_SHAPES = {"Existing": "square", "A1": "diamond", "A2": "triangle"}
FALLBACK_COLOR = "#64748B"

# Warna status (demand dan fasilitas dibuat berbeda supaya tidak tertukar)
DEMAND_SERVED = "#22C55E"
DEMAND_UNSERVED = "#EF4444"
DEMAND_NEUTRAL = "#64748B"
FAC_SERVED = "#0D9488"
FAC_UNSERVED = "#BE123C"
ROUTE_COLOR = "#0B1B4D"
SERVICE_AREA_COLOR = "#E28A18"

NAVY = "#0B1B4D"
INK = "#0F172A"
MUTED = "#64748B"
FONT = "Plus Jakarta Sans, system-ui, -apple-system, Segoe UI, Roboto, sans-serif"

MAP_H = 560  # tinggi peta (px)

BASEMAPS = {
    "Terang": (
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors, and the GIS user community",
    ),
    "Jalan (OSM)": (
        "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "&copy; OpenStreetMap contributors",
    ),
    "Satelit": (
        "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "Tiles &copy; Esri",
    ),
    "Gelap": (
        "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
        "Tiles &copy; Esri, HERE, Garmin, &copy; OpenStreetMap contributors, and the GIS user community",
    ),
}

PAGES = [
    "Dashboard",
    "Perbandingan Skenario",
    "Perubahan Halte",
    "Fasilitas",
    "Rekomendasi & Catatan",
]

MONTHS_ID = [
    "Januari", "Februari", "Maret", "April", "Mei", "Juni",
    "Juli", "Agustus", "September", "Oktober", "November", "Desember",
]

# Indikator yang dibandingkan (dipakai di halaman Perbandingan)
#   better: "up" = makin besar makin baik, "down" = makin kecil makin baik, None = netral
METRIC_SPECS = [
    dict(key="coverage_pct", label="Cakupan penduduk", unit="%", digits=2, better="up", dunit=" pp", accent="green", icon="pie"),
    dict(key="covered_population_weight", label="Penduduk terlayani", unit="jiwa", digits=0, better="up", dunit="", accent="green", icon="users"),
    dict(key="uncovered_population_weight", label="Penduduk belum terlayani", unit="jiwa", digits=0, better="down", dunit="", accent="red", icon="users"),
    dict(key="facilities_served", label="Fasilitas terjangkau", unit="unit", digits=0, better="up", dunit="", accent="purple", icon="building"),
    dict(key="mean_nearest_distance_m", label="Rata-rata jarak ke halte", unit="m", digits=1, better="down", dunit=" m", accent="blue", icon="route"),
    dict(key="stops", label="Jumlah halte", unit="halte", digits=0, better=None, dunit="", accent="amber", icon="bus"),
    dict(key="gaps_within_interval_pct", label="Gap antarhalte dalam interval", unit="%", digits=2, better="up", dunit=" pp", accent="teal", icon="ruler"),
    dict(key="spacing_deviation_m", label="Simpangan jarak antarhalte", unit="m", digits=1, better="down", dunit=" m", accent="slate", icon="ruler"),
]

# ============================================================
# 2. CSS / TAMPILAN
# ============================================================
CSS = """
@import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

:root{
  --navy:#0B1B4D; --blue:#2563EB; --ink:#0F172A; --muted:#64748B; --line:#E2E8F0;
  --bg:#F1F5F9; --card:#FFFFFF; --map-h:%MAP_H%px;
  --shadow:0 1px 2px rgba(15,23,42,.04), 0 10px 28px rgba(15,23,42,.07);
}
.stApp, .stApp p, .stApp label, .stApp li, .stApp h1, .stApp h2, .stApp h3, .stApp h4,
.stApp button, .stApp input, .stApp textarea, .stApp table,
.stApp span:not([data-testid="stIconMaterial"]):not([class*="material"]) {
  font-family:'Plus Jakarta Sans', system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
}
.stApp{
  background:
    radial-gradient(900px 420px at 8% -8%, #DCE8FF 0%, rgba(220,232,255,0) 70%),
    radial-gradient(700px 380px at 100% 0%, #F3E8FF 0%, rgba(243,232,255,0) 65%),
    var(--bg);
  color:var(--ink);
}
#MainMenu, footer{visibility:hidden;}
header[data-testid="stHeader"]{background:transparent;}
.block-container{max-width:1680px; padding:1.1rem 2rem 2.5rem;}

/* ---------- Hero ---------- */
.hero{position:relative; overflow:hidden; display:flex; align-items:center; justify-content:space-between;
  gap:24px; padding:22px 28px; border-radius:22px; color:#fff;
  background:linear-gradient(115deg,#081643 0%,#0F2A78 52%,#1D4ED8 100%);
  box-shadow:0 14px 34px rgba(11,27,77,.28);}
.hero::after{content:""; position:absolute; right:-90px; top:-130px; width:400px; height:400px; border-radius:50%;
  background:radial-gradient(circle, rgba(56,189,248,.38), rgba(56,189,248,0) 65%);}
.hero::before{content:""; position:absolute; left:34%; bottom:-170px; width:340px; height:340px; border-radius:50%;
  background:radial-gradient(circle, rgba(192,38,211,.22), rgba(192,38,211,0) 65%);}
.hero-left{display:flex; align-items:center; gap:18px; position:relative; z-index:1;}
.hero-badge{width:58px; height:58px; flex:0 0 58px; border-radius:17px; display:grid; place-items:center;
  background:rgba(255,255,255,.13); border:1px solid rgba(255,255,255,.25); color:#fff;}
.hero-title{margin:0; font-size:26px; font-weight:800; letter-spacing:-.015em; line-height:1.2; color:#fff;}
.hero-sub{margin:5px 0 0; font-size:14px; font-weight:500; color:#C7D6FF; display:flex; align-items:center; gap:8px; flex-wrap:wrap;}
.hero-sub .sep{opacity:.5;}
.hero-chips{display:flex; gap:8px; flex-wrap:wrap; justify-content:flex-end; position:relative; z-index:1;}
.chip{padding:6px 12px; border-radius:999px; font-size:11.5px; font-weight:700; letter-spacing:.02em;
  background:rgba(255,255,255,.12); border:1px solid rgba(255,255,255,.24); color:#fff; white-space:nowrap;}

/* ---------- Navigasi (st.radio horizontal jadi pill) ---------- */
div[role="radiogroup"]{gap:8px; flex-wrap:wrap;}
div[role="radiogroup"] > label{background:#fff; border:1px solid var(--line); padding:9px 18px; border-radius:999px;
  cursor:pointer; transition:all .15s ease; box-shadow:0 1px 2px rgba(15,23,42,.05); margin:0;}
div[role="radiogroup"] > label > div:first-child{display:none;}
div[role="radiogroup"] > label p{margin:0; font-size:13.5px; font-weight:600; color:#334155;}
div[role="radiogroup"] > label:hover{border-color:#93C5FD; transform:translateY(-1px);}
div[role="radiogroup"] > label:has(input:checked){background:linear-gradient(135deg,#0B1B4D,#1D4ED8); border-color:transparent;
  box-shadow:0 6px 16px rgba(29,78,216,.32);}
div[role="radiogroup"] > label:has(input:checked) p{color:#fff;}

div[data-baseweb="select"] > div{border-radius:999px; border-color:var(--line); background:#fff; font-weight:600;
  box-shadow:0 1px 2px rgba(15,23,42,.05);}

/* ---------- Judul seksi ---------- */
.sec{display:flex; align-items:center; justify-content:space-between; gap:12px; margin:8px 0 10px; min-height:34px;}
.sec-t{display:flex; align-items:center; gap:10px; font-size:12.5px; font-weight:800; letter-spacing:.07em;
  text-transform:uppercase; color:var(--navy);}
.sec-t::before{content:""; width:5px; height:18px; border-radius:4px; background:linear-gradient(180deg,#2563EB,#C026D3);}
.sec-sub{font-size:12.5px; color:var(--muted); margin:-4px 0 10px 15px;}
.pill{display:inline-flex; align-items:center; gap:7px; padding:5px 12px; border-radius:999px; font-size:12px; font-weight:700;
  background:#fff; border:1px solid var(--line); color:#1E293B; box-shadow:0 1px 2px rgba(15,23,42,.05);}

/* ---------- Kartu KPI ---------- */
.kpi-grid{display:grid; grid-template-columns:1fr 1fr; grid-template-rows:repeat(3,1fr); gap:12px; height:var(--map-h);}
.kpi-grid.auto{height:auto; grid-template-rows:none;}
.kpi-grid.cols3{grid-template-columns:repeat(3,1fr);}
.kpi{position:relative; display:flex; align-items:center; gap:14px; padding:16px 18px 16px 22px; border-radius:18px;
  background:#fff; border:1px solid var(--line); box-shadow:var(--shadow); overflow:hidden; min-width:0;}
.kpi::before{content:""; position:absolute; left:0; top:0; bottom:0; width:6px; background:var(--accent);}
.kpi-icon{flex:0 0 48px; width:48px; height:48px; border-radius:15px; display:grid; place-items:center;
  background:var(--soft); color:var(--accent);}
.kpi-body{min-width:0;}
.kpi-label{font-size:10.5px; font-weight:800; letter-spacing:.06em; text-transform:uppercase; color:var(--muted); line-height:1.3;}
.kpi-value{font-size:28px; font-weight:800; line-height:1.15; color:var(--ink); letter-spacing:-.02em; margin-top:3px;}
.kpi-unit{font-size:12px; color:var(--muted); line-height:1.35;}
.kpi-extra{font-size:11.5px; color:var(--muted); margin-top:2px;}
.kpi.wide{grid-column:1 / -1;}
.green{--accent:#16A34A; --soft:#DCFCE7;} .red{--accent:#DC2626; --soft:#FEE2E2;}
.purple{--accent:#7C3AED; --soft:#EDE9FE;} .blue{--accent:#2563EB; --soft:#DBEAFE;}
.amber{--accent:#D97706; --soft:#FEF3C7;} .teal{--accent:#0D9488; --soft:#CCFBF1;} .slate{--accent:#475569; --soft:#E2E8F0;}

.delta{display:inline-flex; align-items:center; gap:4px; font-size:11.5px; font-weight:700; padding:2px 9px;
  border-radius:999px; margin-top:5px; white-space:nowrap;}
.delta.pos{background:#DCFCE7; color:#166534;} .delta.neg{background:#FEE2E2; color:#991B1B;}
.delta.neu{background:#E2E8F0; color:#334155;}

/* ---------- Kartu statistik kecil ---------- */
.stat-grid{display:grid; grid-template-columns:repeat(auto-fit,minmax(190px,1fr)); gap:12px; margin:4px 0 14px;}
.stat{background:#fff; border:1px solid var(--line); border-radius:16px; padding:14px 18px; box-shadow:var(--shadow);}
.stat-l{font-size:10.5px; font-weight:800; letter-spacing:.06em; text-transform:uppercase; color:var(--muted);}
.stat-v{font-size:25px; font-weight:800; color:var(--ink); letter-spacing:-.02em; margin-top:2px;}
.stat-s{font-size:11.5px; color:var(--muted);}

/* ---------- Legenda ---------- */
.legend{background:#fff; border:1px solid var(--line); border-radius:18px; padding:14px 16px; box-shadow:var(--shadow);
  height:var(--map-h); overflow:auto;}
.legend h4{margin:14px 0 4px; font-size:10.5px; letter-spacing:.09em; text-transform:uppercase; color:#94A3B8; font-weight:800; padding:0;}
.legend h4:first-child{margin-top:0;}
.legend-row{display:flex; align-items:center; gap:10px; font-size:12px; color:#1E293B; margin:8px 0; line-height:1.25;}
.legend-ico{flex:0 0 24px; display:flex; justify-content:center; align-items:center;}
.legend-ico svg{filter:drop-shadow(0 1px 1px rgba(15,23,42,.45));}
.legend-note{font-size:10.5px; color:#94A3B8; margin-top:12px; line-height:1.4;}
.legend-inline{display:flex; flex-wrap:wrap; gap:6px 22px; background:#fff; border:1px solid var(--line); border-radius:14px;
  padding:10px 16px; margin-top:10px; box-shadow:var(--shadow);}
.legend-inline .legend-row{margin:2px 0;}
.ln-route{display:block; width:24px; height:4px; border-radius:3px; background:%ROUTE%; box-shadow:0 0 0 1.5px #fff, 0 0 0 2.5px #CBD5E1;}
.ln-road{display:block; width:24px; height:2px; background:#94A3B8;}
.ln-dash{display:block; width:24px; height:0; border-top:2px dashed #94A3B8;}
.sw-area{display:block; width:22px; height:14px; border-radius:4px; background:rgba(246,181,68,.30); border:1.5px solid %AREA%;}

.map-chip{display:inline-flex; align-items:center; gap:8px; padding:6px 14px; border-radius:999px; background:#fff;
  border:2px solid var(--c); font-size:12.5px; font-weight:800; color:#0F172A; box-shadow:var(--shadow); margin-bottom:8px;}

/* ---------- Tabel HTML ---------- */
.tbl-wrap{background:#fff; border:1px solid var(--line); border-radius:18px; box-shadow:var(--shadow); overflow:auto; max-height:560px;}
table.tbl{width:100%; border-collapse:collapse; font-size:12.5px;}
table.tbl th{position:sticky; top:0; background:#F8FAFC; color:#475569; text-align:left; padding:11px 14px; font-size:10.5px;
  text-transform:uppercase; letter-spacing:.06em; border-bottom:1px solid var(--line); white-space:nowrap;}
table.tbl td{padding:11px 14px; border-bottom:1px solid #F1F5F9; color:#1E293B; vertical-align:top;}
table.tbl tr:last-child td{border-bottom:none;}
table.tbl tr:hover td{background:#F8FAFF;}
.badge{display:inline-block; padding:3px 10px; border-radius:999px; font-size:11.5px; font-weight:700; white-space:nowrap;}
.b-green{background:#DCFCE7; color:#166534;} .b-orange{background:#FFEDD5; color:#9A3412;}
.b-blue{background:#DBEAFE; color:#1E40AF;} .b-gray{background:#E2E8F0; color:#334155;}

/* ---------- Kartu teks ---------- */
.card{background:#fff; border:1px solid var(--line); border-radius:18px; padding:16px 20px; box-shadow:var(--shadow);}
.card ul{margin:0; padding-left:18px;}
.card li{margin:7px 0; font-size:13px; color:#1E293B; line-height:1.55;}
.insight{background:linear-gradient(135deg,#EFF6FF,#FAF5FF); border:1px solid #DBEAFE; border-radius:18px; padding:16px 22px;}
.insight-t{font-size:11px; font-weight:800; letter-spacing:.08em; text-transform:uppercase; color:#1D4ED8; margin-bottom:4px;}
.insight li{margin:6px 0; font-size:13.5px; color:#1E293B; line-height:1.55;}
.insight ul{margin:0; padding-left:18px;}

/* ---------- Footer ---------- */
.foot-grid{display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-top:22px;}
.foot{display:flex; gap:14px; align-items:flex-start; padding:16px 18px; border-radius:18px; color:#fff;
  background:linear-gradient(135deg,#0B1B4D,#13307D); box-shadow:0 8px 22px rgba(11,27,77,.22);}
.foot-ico{flex:0 0 38px; width:38px; height:38px; border-radius:12px; display:grid; place-items:center; background:rgba(255,255,255,.12); color:#BFDBFE;}
.foot b{display:block; font-size:12px; letter-spacing:.06em; text-transform:uppercase; margin-bottom:3px; color:#fff;}
.foot span{font-size:12px; line-height:1.45; color:#D6E2FF;}

/* ---------- Komponen bawaan Streamlit ---------- */
[data-testid="stPlotlyChart"]{background:#fff; border:1px solid var(--line); border-radius:18px; box-shadow:var(--shadow); padding:6px 8px;}
[data-testid="stDataFrame"]{border:1px solid var(--line); border-radius:14px; overflow:hidden; box-shadow:var(--shadow);}
iframe{border-radius:18px; border:1px solid var(--line) !important; box-shadow:var(--shadow); background:#fff;}
[data-testid="stExpander"]{border:1px solid var(--line); border-radius:14px; background:#fff; box-shadow:var(--shadow);}
[data-testid="stAlert"]{border-radius:14px;}
button[data-baseweb="tab"]{font-weight:700;}
div[data-testid="stDownloadButton"] button{border-radius:999px; font-weight:700; border:1px solid var(--line);}

@media (max-width: 1100px){
  .hero{flex-direction:column; align-items:flex-start;}
  .kpi-grid{height:auto; grid-template-rows:none;}
  .foot-grid{grid-template-columns:1fr 1fr;}
  .kpi-grid.cols3{grid-template-columns:1fr 1fr;}
  .legend{height:auto;}
}
"""
CSS = (CSS.replace("%MAP_H%", str(MAP_H))
          .replace("%ROUTE%", ROUTE_COLOR)
          .replace("%AREA%", SERVICE_AREA_COLOR))


def inject_css():
    st.markdown(f"<style>{CSS}</style>", unsafe_allow_html=True)


# ============================================================
# 3. HELPER UMUM (format, HTML, ikon)
# ============================================================
def md(html: str):
    """Render HTML ke Streamlit; baris dirapatkan supaya tidak dianggap code block markdown."""
    st.markdown(re.sub(r"\s*\n\s*", " ", html.strip()), unsafe_allow_html=True)


def esc(value) -> str:
    return html_lib.escape("" if value is None else str(value))


def _stretch_kwargs(fn):
    """Kompatibel dengan Streamlit lama (use_container_width) maupun baru (width='stretch')."""
    try:
        p = inspect.signature(fn).parameters.get("width")
        if p is not None and p.default in ("stretch", "content"):
            return {"width": "stretch"}
    except (TypeError, ValueError):
        pass
    return {"use_container_width": True}


PLOT_KW = _stretch_kwargs(st.plotly_chart)
DF_KW = _stretch_kwargs(st.dataframe)


def show_chart(fig):
    st.plotly_chart(fig, config={"displayModeBar": False}, **PLOT_KW)


def show_df(df: pd.DataFrame):
    st.dataframe(df, hide_index=True, **DF_KW)


def format_int(value):
    if value is None or pd.isna(value):
        return "Belum tersedia"
    return f"{int(round(float(value))):,}".replace(",", ".")


def format_float(value, digits=2):
    if value is None or pd.isna(value):
        return "Belum tersedia"
    return f"{float(value):,.{digits}f}".replace(",", "X").replace(".", ",").replace("X", ".")


def format_num(value, digits=0):
    return format_int(value) if digits == 0 else format_float(value, digits)


def format_signed(value, digits=0):
    if value is None or pd.isna(value):
        return "-"
    sign = "+" if value > 0 else ("-" if value < 0 else "")
    return sign + format_num(abs(value), digits)


def today_id() -> str:
    d = date.today()
    return f"{d.day} {MONTHS_ID[d.month - 1]} {d.year}"


def num(row, key):
    """Ambil nilai numerik dari baris metrik; None jika tidak ada / NaN."""
    if row is None or key not in row.index:
        return None
    try:
        v = float(row[key])
    except (TypeError, ValueError):
        return None
    return None if pd.isna(v) else v


ICON_PATHS = {
    "bus": '<path d="M8 6v6"/><path d="M15 6v6"/><path d="M2 12h19.6"/>'
           '<path d="M18 18h3s.5-1.7.8-2.8c.1-.4.2-.8.2-1.2 0-.4-.1-.8-.2-1.2l-1.4-5C20.1 6.8 19.1 6 18 6H4a2 2 0 0 0-2 2v10h3"/>'
           '<circle cx="7" cy="18" r="2"/><path d="M9 18h5"/><circle cx="16" cy="18" r="2"/>',
    "users": '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/>'
             '<path d="M22 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/>',
    "pie": '<path d="M21.21 15.89A10 10 0 1 1 8 2.83"/><path d="M22 12A10 10 0 0 0 12 2v10z"/>',
    "building": '<rect x="4" y="2" width="16" height="20" rx="2"/><path d="M9 22v-4h6v4"/>'
                '<path d="M8 6h.01M12 6h.01M16 6h.01M8 10h.01M12 10h.01M16 10h.01M8 14h.01M12 14h.01M16 14h.01"/>',
    "route": '<circle cx="6" cy="19" r="3"/><path d="M9 19h8.5a3.5 3.5 0 0 0 0-7h-11a3.5 3.5 0 0 1 0-7H15"/><circle cx="18" cy="5" r="3"/>',
    "ruler": '<path d="M21.3 15.3a2.4 2.4 0 0 1 0 3.4l-2.6 2.6a2.4 2.4 0 0 1-3.4 0L2.7 8.7a2.4 2.4 0 0 1 0-3.4l2.6-2.6a2.4 2.4 0 0 1 3.4 0z"/>'
             '<path d="m14.5 12.5 2-2"/><path d="m11.5 9.5 2-2"/><path d="m8.5 6.5 2-2"/><path d="m17.5 15.5 2-2"/>',
    "database": '<ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M3 5v14a9 3 0 0 0 18 0V5"/><path d="M3 12a9 3 0 0 0 18 0"/>',
    "layers": '<path d="m12 2 10 5-10 5L2 7z"/><path d="m2 17 10 5 10-5"/><path d="m2 12 10 5 10-5"/>',
    "file": '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M16 13H8M16 17H8M10 9H8"/>',
    "calendar": '<rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/>',
}


def icon(name: str, size: int = 24) -> str:
    return (f'<svg viewBox="0 0 24 24" width="{size}" height="{size}" fill="none" stroke="currentColor" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{ICON_PATHS.get(name, "")}</svg>')


# ---------- simbol (SVG untuk legenda) ----------
def svg_marker(shape: str, color: str, size: int = 18, ring: str = "#fff") -> str:
    common = f'fill="{color}" stroke="{ring}" stroke-width="1.6" stroke-linejoin="round"'
    shapes = {
        "square": f'<rect x="1.6" y="1.6" width="12.8" height="12.8" rx="3" {common}/>',
        "diamond": f'<polygon points="8,0.8 15.2,8 8,15.2 0.8,8" {common}/>',
        "triangle": f'<polygon points="8,1.2 15.2,14.6 0.8,14.6" {common}/>',
        "hexagon": f'<polygon points="4.2,1.4 11.8,1.4 15.5,8 11.8,14.6 4.2,14.6 0.5,8" {common}/>',
        "circle": f'<circle cx="8" cy="8" r="5" {common}/>',
    }
    return f'<svg width="{size}" height="{size}" viewBox="0 0 16 16">{shapes[shape]}</svg>'


def legend_row(ico_html: str, text: str) -> str:
    return f'<div class="legend-row"><span class="legend-ico">{ico_html}</span><span>{text}</span></div>'


def legend_html(inline: bool = False) -> str:
    groups = [
        ("Jaringan", [
            ('<span class="ln-route"></span>', "Rute BRT Koridor VII"),
            ('<span class="ln-road"></span>', "Jaringan jalan"),
            ('<span class="ln-dash"></span>', "Batas administrasi"),
        ]),
        ("Halte", [
            (svg_marker("square", SCENARIO_COLORS["Existing"], 20), "Halte eksisting"),
            (svg_marker("diamond", SCENARIO_COLORS["A1"], 20), "Halte A1 (relokasi lokal)"),
            (svg_marker("triangle", SCENARIO_COLORS["A2"], 20), "Halte A2 (redistribusi)"),
            (svg_marker("square", "#CBD5E1", 13, ring="#475569"), "Eksisting (referensi)"),
        ]),
        ("Demand / centroid", [
            (svg_marker("circle", DEMAND_SERVED, 16), "Terlayani"),
            (svg_marker("circle", DEMAND_UNSERVED, 16), "Belum terlayani"),
        ]),
        ("Fasilitas", [
            (svg_marker("hexagon", FAC_SERVED, 20), "Terjangkau (≤ 400 m)"),
            (svg_marker("hexagon", FAC_UNSERVED, 20), "Belum terjangkau"),
        ]),
        ("Area", [
            ('<span class="sw-area"></span>', "Service area jaringan 400 m (skenario aktif)"),
        ]),
    ]
    if inline:
        rows = "".join(legend_row(i, t) for _, items in groups for i, t in items)
        return f'<div class="legend-inline">{rows}</div>'
    body = ""
    for title, items in groups:
        body += f"<h4>{title}</h4>" + "".join(legend_row(i, t) for i, t in items)
    body += ('<div class="legend-note">Titik demand disampling untuk tampilan peta. '
             'Angka KPI dibaca dari hasil analisis lengkap.</div>')
    return f'<div class="legend">{body}</div>'


def section(title: str, right_html: str = "", sub: str = ""):
    md(f'<div class="sec"><div class="sec-t">{esc(title)}</div><div>{right_html}</div></div>'
       + (f'<div class="sec-sub">{esc(sub)}</div>' if sub else ""))


def scenario_pill(scenario: str, stops=None) -> str:
    color = SCENARIO_COLORS.get(scenario, FALLBACK_COLOR)
    shape = SCENARIO_SHAPES.get(scenario, "circle")
    extra = f" · {format_int(stops)} halte" if stops is not None else ""
    return f'<span class="pill">{svg_marker(shape, color, 16)}{esc(SCENARIO_LABELS.get(scenario, scenario))}{extra}</span>'


def delta_chip(delta, better, digits=0, unit="", suffix="") -> str:
    if delta is None or pd.isna(delta):
        return ""
    if round(float(delta), digits) == 0:
        return '<span class="delta neu">● Tidak berubah</span>'
    up = delta > 0
    arrow = "▲" if up else "▼"
    if better is None:
        cls = "neu"
    else:
        cls = "pos" if up == (better == "up") else "neg"
    return f'<span class="delta {cls}">{arrow} {format_signed(delta, digits)}{unit}{suffix}</span>'


def kpi_card(label, value, unit="", icon_name="users", accent="blue", extra="", wide=False) -> str:
    return (
        f'<div class="kpi {accent}{" wide" if wide else ""}">'
        f'<div class="kpi-icon">{icon(icon_name, 24)}</div>'
        f'<div class="kpi-body"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div>'
        f'<div class="kpi-unit">{unit}</div>{extra}</div></div>'
    )


def stat_grid(items) -> str:
    cards = "".join(
        f'<div class="stat"><div class="stat-l">{esc(label)}</div><div class="stat-v">{esc(value)}</div>'
        + (f'<div class="stat-s">{esc(sub)}</div>' if sub else "")
        + "</div>"
        for label, value, sub in items
    )
    return f'<div class="stat-grid">{cards}</div>'


def pretty_col(name) -> str:
    text = str(name).replace("_", " ").strip()
    return text[:1].upper() + text[1:]


def badge_for(text: str) -> str:
    low = text.lower()
    if "tambah" in low:
        cls = "b-green"
    elif any(k in low for k in ("evaluasi", "atur", "geser", "relok")):
        cls = "b-orange"
    elif "pertahan" in low:
        cls = "b-blue"
    else:
        cls = "b-gray"
    return f'<span class="badge {cls}">{esc(text)}</span>'


def table_html(headers, rows, raw_cols=()) -> str:
    """rows: list of list. Kolom di raw_cols (index) tidak di-escape (berisi HTML)."""
    th = "".join(f"<th>{esc(h)}</th>" for h in headers)
    trs = ""
    for r in rows:
        tds = ""
        for i, cell in enumerate(r):
            tds += f"<td>{cell if i in raw_cols else esc(cell)}</td>"
        trs += f"<tr>{tds}</tr>"
    return f'<div class="tbl-wrap"><table class="tbl"><thead><tr>{th}</tr></thead><tbody>{trs}</tbody></table></div>'


def reco_table_html(df: pd.DataFrame, limit: int | None = None) -> str:
    d = df.copy()
    if "scenario" in d.columns:
        d = d.drop(columns="scenario")
    if limit:
        d = d.head(limit)
    d = d.reset_index(drop=True)
    cols = list(d.columns)
    if not any(str(c).strip().lower() in ("no", "no.", "nomor") for c in cols):
        d.insert(0, "No", range(1, len(d) + 1))
        cols = list(d.columns)
    badge_idx = next((i for i, c in enumerate(cols) if "jenis" in str(c).lower()), None)
    rows = []
    for _, r in d.iterrows():
        cells = []
        for i, c in enumerate(cols):
            v = r[c]
            text = "-" if pd.isna(v) else str(v)
            cells.append(badge_for(text) if i == badge_idx and text != "-" else text)
        rows.append(cells)
    raw = {badge_idx} if badge_idx is not None else set()
    return table_html([pretty_col(c) for c in cols], rows, raw_cols=raw)


# ============================================================
# 4. FUNGSI BACA DATA
# ============================================================
@st.cache_data(show_spinner=False)
def read_table(path_string: str) -> pd.DataFrame:
    return pd.read_csv(path_string)


@st.cache_data(show_spinner=False)
def read_layer(path_string: str):
    """Baca GPKG, pastikan EPSG:4326. Return (gdf | None, pesan_error | None)."""
    path = Path(path_string)
    if not path.exists():
        return None, f"{path.name} tidak ditemukan"
    try:
        gdf = gpd.read_file(path)
        if gdf.crs is None:
            return None, f"CRS {path.name} tidak tersedia; layer tidak ditampilkan."
        if gdf.crs.to_epsg() != 4326:
            gdf = gdf.to_crs(epsg=4326)
        return gdf, None
    except Exception as exc:  # noqa: BLE001
        return None, f"Layer {path.name} gagal dibaca: {exc}"


def get_layer(key: str):
    return read_layer(str(GPKG_FILES[key]))[0]


def scenario_filter(gdf, scenario: str):
    if gdf is None:
        return None
    col = FIELD["scenario"]
    if col not in gdf.columns:
        return gdf if scenario == "Existing" else gdf.iloc[0:0].copy()
    values = gdf[col].astype(str).str.strip().str.lower()
    allowed = {
        "existing": ["existing", "eksisting"],
        "a1": ["a1", "a1 - relokasi lokal", "relokasi lokal"],
        "a2": ["a2", "a2 - redistribusi koridor", "redistribusi koridor"],
    }.get(scenario.lower(), [scenario.lower()])
    return gdf.loc[values.isin(allowed)].copy()


def service_area_path(scenario: str):
    """Cari file service area hasil generator untuk skenario tertentu."""
    filename = SERVICE_AREA_FILENAMES.get(scenario)
    if filename is None:
        return None
    for folder in SERVICE_AREA_DIRS:
        candidate = folder / filename
        if candidate.exists():
            return candidate
    return None


def get_service_area(scenario: str):
    """Existing tetap memakai layer dashboard yang lama; A1/A2 memakai GPKG hasil generator."""
    if scenario == "Existing":
        existing = get_layer("service_area")
        if existing is not None and not existing.empty:
            return scenario_filter(existing, "Existing")

    path = service_area_path(scenario)
    if path is not None:
        layer, _ = read_layer(str(path))
        return layer

    # Fallback jika service area disimpan sebagai satu GPKG berisi kolom scenario.
    combined = get_layer("service_area")
    return scenario_filter(combined, scenario)


def row_of(metrics: pd.DataFrame, scenario: str):
    sub = metrics.loc[metrics["scenario"] == scenario]
    return None if sub.empty else sub.iloc[0]


# ============================================================
# 5. PETA (Folium) - simbol berbeda bentuk & warna
# ============================================================
SHAPE_CLIP = {
    "diamond": "polygon(50% 0, 100% 50%, 50% 100%, 0 50%)",
    "triangle": "polygon(50% 2%, 100% 98%, 0 98%)",
    "hexagon": "polygon(25% 4%, 75% 4%, 100% 50%, 75% 96%, 25% 96%, 0 50%)",
}


def shape_html(shape: str, color: str, size: int = 18, border: float = 2.4, opacity: float = 1.0) -> str:
    """Simbol HTML/CSS: bentuk berwarna dengan outline putih + bayangan tipis (kontras di semua basemap)."""
    outer = (f"width:{size}px;height:{size}px;position:relative;opacity:{opacity};"
             "filter:drop-shadow(0 1px 2px rgba(15,23,42,.65));")

    def layer(inset, bg):
        style = f"position:absolute;top:{inset}px;left:{inset}px;right:{inset}px;bottom:{inset}px;background:{bg};"
        clip = SHAPE_CLIP.get(shape)
        if clip:
            style += f"clip-path:{clip};-webkit-clip-path:{clip};"
        else:
            style += "border-radius:%s;" % ("50%" if shape == "circle" else "4px")
        return f'<div style="{style}"></div>'

    return f'<div style="{outer}">{layer(0, "#ffffff")}{layer(border, color)}</div>'


def shape_marker(geom, shape, color, size, tooltip, opacity=1.0, border=2.4):
    return folium.Marker(
        [geom.y, geom.x],
        icon=folium.DivIcon(
            html=shape_html(shape, color, size, border=border, opacity=opacity),
            icon_size=(size, size),
            icon_anchor=(size // 2, size // 2),
            class_name="brt-marker",
        ),
        tooltip=folium.Tooltip(tooltip, sticky=True),
    )


def add_tiles(m):
    for i, (name, (url, attr)) in enumerate(BASEMAPS.items()):
        folium.TileLayer(tiles=url, attr=attr, name=name, overlay=False, control=True,
                         show=(i == 0), max_zoom=19).add_to(m)


def add_geojson(m, gdf, name, color, weight=1, fill=False, fill_color=None,
                fill_opacity=0.15, dash_array=None, opacity=1.0):
    if gdf is None or gdf.empty:
        return
    style = {"color": color, "weight": weight, "opacity": opacity, "fill": fill,
             "fillColor": fill_color or color, "fillOpacity": fill_opacity}
    if dash_array:
        style["dashArray"] = dash_array
    folium.GeoJson(gdf[[gdf.geometry.name]].to_json(), name=name,
                   style_function=lambda feature, s=style: s, show=True).add_to(m)


@st.cache_data(show_spinner=False)
def roads_geojson():
    """GeoJSON jalan yang disederhanakan untuk tampilan web (geometri analisis asli tidak diubah)."""
    roads = get_layer("roads")
    if roads is None or roads.empty:
        return None
    view = roads.copy()
    if "kelas_jalan" not in view.columns:
        view["kelas_jalan"] = "Jalan lokal"
    view = view[["kelas_jalan", "geometry"]]
    try:
        # Penyederhanaan harus dilakukan dalam satuan METER (CRS UTM), bukan derajat.
        metric_crs = view.estimate_utm_crs()
        view = view.to_crs(metric_crs)
        view["geometry"] = view.geometry.simplify(8, preserve_topology=True)
        view = view.to_crs(epsg=4326)
    except Exception:  # noqa: BLE001
        pass
    view = view[view.geometry.notna() & ~view.geometry.is_empty]
    return view.to_json()


def add_roads(m):
    data = roads_geojson()
    if not data:
        return

    def road_style(feature):
        road_class = str(feature.get("properties", {}).get("kelas_jalan", "")).lower()
        if "provinsi" in road_class or "kabupaten" in road_class:
            return {"color": "#94A3B8", "weight": 1.5, "opacity": 0.95}
        if "pejalan" in road_class:
            return {"color": "#E4B363", "weight": 0.9, "opacity": 0.8, "dashArray": "2,3"}
        if "lokal" in road_class:
            return {"color": "#CBD5E1", "weight": 0.6, "opacity": 0.8}
        return {"color": "#D5DCE5", "weight": 0.5, "opacity": 0.65}

    folium.GeoJson(data, name="Jaringan jalan", style_function=road_style, show=True).add_to(m)


def add_demand_points(m, demand, scenario, max_points=3500):
    if demand is None or demand.empty:
        return
    status_col = f"{FIELD['status_prefix']}{scenario}"

    def dump(subset, label, color, limit):
        if subset.empty:
            return
        sample = subset.sample(min(limit, len(subset)), random_state=42)
        fg = folium.FeatureGroup(name=label, show=True)
        for geom in sample.geometry:
            if geom is None or geom.is_empty:
                continue
            folium.CircleMarker([geom.y, geom.x], radius=2.4, color="#FFFFFF", weight=0.5,
                                fill=True, fill_color=color, fill_opacity=0.9).add_to(fg)
        fg.add_to(m)

    if status_col not in demand.columns or demand[status_col].isna().all():
        dump(demand, "Centroid demand (sampel)", DEMAND_NEUTRAL, max_points)
        return

    status = demand[status_col].astype(str).str.upper().str.strip()
    per_group = max(1, max_points // 2)
    dump(demand.loc[status.isin(["TERLAYANI", "SERVED", "COVERED"])],
         "Centroid terlayani (sampel)", DEMAND_SERVED, per_group)
    dump(demand.loc[status.isin(["TIDAK TERLAYANI", "UNSERVED", "UNCOVERED"])],
         "Centroid belum terlayani (sampel)", DEMAND_UNSERVED, per_group)


def add_facilities(m, facilities):
    """Fasilitas = segi enam. Teal = terjangkau, merah tua = belum."""
    if facilities is None or facilities.empty:
        return
    fg_ok = folium.FeatureGroup(name="Fasilitas terjangkau (OD ≤ 400 m)", show=True)
    fg_no = folium.FeatureGroup(name="Fasilitas belum terjangkau", show=True)
    for _, row in facilities.iterrows():
        geom = row.geometry
        if geom is None or geom.is_empty:
            continue
        served = str(row.get("served_400m", "False")).lower() in {"true", "1", "yes"}
        name = esc(row.get("facility_name", "Nama tidak tersedia"))
        category = esc(row.get("facility_type", "Belum diklasifikasi"))
        distance = row.get("nearest_network_distance_m", float("nan"))
        nearest = esc(row.get("nearest_stop_label", "Tidak ada halte ≤ 400 m"))
        if served and pd.notna(distance):
            status_text = f"Terjangkau · {float(distance):.1f} m jaringan<br>Halte: {nearest}"
        else:
            status_text = "Belum terjangkau dalam ambang jaringan 400 m"
        tip = f"<b>{name}</b><br>{category}<br>{status_text}"
        marker = shape_marker(geom, "hexagon", FAC_SERVED if served else FAC_UNSERVED, 16, tip, border=2)
        marker.add_to(fg_ok if served else fg_no)
    fg_ok.add_to(m)
    fg_no.add_to(m)


def add_stops(m, stops, scenario):
    if stops is None or stops.empty:
        return
    existing = scenario_filter(stops, "Existing")
    selected = scenario_filter(stops, scenario)

    # Halte eksisting sebagai referensi (kecil, abu-abu) saat A1/A2 dipilih
    if scenario != "Existing" and existing is not None and not existing.empty:
        fg_ref = folium.FeatureGroup(name="Halte eksisting (referensi)", show=True)
        for _, row in existing.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            shape_marker(geom, "square", "#CBD5E1", 12, f"Eksisting · {esc(row.get('stop_id', ''))}",
                         opacity=0.9, border=2).add_to(fg_ref)
        fg_ref.add_to(m)

    if selected is not None and not selected.empty:
        color = SCENARIO_COLORS.get(scenario, FALLBACK_COLOR)
        shape = SCENARIO_SHAPES.get(scenario, "circle")
        size = 22 if shape == "triangle" else 20
        fg = folium.FeatureGroup(name=f"Halte {SCENARIO_LABELS.get(scenario, scenario)}", show=True)
        for _, row in selected.iterrows():
            geom = row.geometry
            if geom is None or geom.is_empty:
                continue
            tip = f"<b>{esc(SHORT_LABELS.get(scenario, scenario))}</b> · {esc(row.get('stop_id', ''))}"
            shape_marker(geom, shape, color, size, tip).add_to(fg)
        fg.add_to(m)


def populate_map(m, scenario, show_demand=True, show_facilities=True, show_service=True, max_points=3500):
    boundaries = get_layer("boundaries")
    corridor = get_layer("corridor")
    service = get_service_area(scenario)
    facilities = scenario_filter(get_layer("facilities"), scenario)

    add_geojson(m, boundaries, "Batas administrasi", "#94A3B8", 1.0, False, dash_array="5,5")
    add_roads(m)
    if show_service:
        add_geojson(m, service, "Service area jaringan 400 m", SERVICE_AREA_COLOR, 1.0, True,
                    "#F6B544", 0.30)
    # Rute BRT: garis putih (casing) di bawah garis navy supaya menonjol di atas jalan
    add_geojson(m, corridor, "Rute BRT (garis tepi)", "#FFFFFF", 8.0, False, opacity=0.95)
    add_geojson(m, corridor, "Rute BRT Koridor VII", ROUTE_COLOR, 4.5, False)
    if show_demand:
        add_demand_points(m, get_layer("demand"), scenario, max_points)
    if show_facilities:
        add_facilities(m, facilities)
    add_stops(m, get_layer("stops"), scenario)


def map_center_and_bounds():
    corridor = get_layer("corridor")
    boundaries = get_layer("boundaries")
    ref = corridor if corridor is not None and not corridor.empty else boundaries
    if ref is not None and not ref.empty:
        minx, miny, maxx, maxy = ref.total_bounds
        return [(miny + maxy) / 2, (minx + maxx) / 2], [[miny, minx], [maxy, maxx]]
    return [-7.65, 110.85], None


@st.cache_data(show_spinner="Menyiapkan peta…")
def map_html(scenario, show_demand=True, show_facilities=True, show_service=True, max_points=3500) -> str:
    center, bounds = map_center_and_bounds()
    m = folium.Map(location=center, zoom_start=10, tiles=None, control_scale=True, prefer_canvas=True)
    add_tiles(m)
    populate_map(m, scenario, show_demand, show_facilities, show_service, max_points)
    if bounds:
        m.fit_bounds(bounds, padding=(18, 18))
    try:
        folium_plugins.Fullscreen(position="topright").add_to(m)
        folium_plugins.MiniMap(toggle_display=True, position="bottomleft", width=130, height=130,
                               zoom_level_offset=-5).add_to(m)
    except Exception:  # noqa: BLE001
        pass
    folium.LayerControl(collapsed=True, position="topright").add_to(m)
    return m.get_root().render()


@st.cache_data(show_spinner="Menyiapkan peta perbandingan…")
def dual_map_html(left, right, show_demand=True, show_facilities=True, show_service=True, max_points=2500):
    """Dua peta berdampingan dengan zoom/geser tersinkron. Return None bila gagal."""
    try:
        center, bounds = map_center_and_bounds()
        dm = folium_plugins.DualMap(location=center, zoom_start=10, layout="horizontal", tiles=None)
        for sub, scn in ((dm.m1, left), (dm.m2, right)):
            add_tiles(sub)
            populate_map(sub, scn, show_demand, show_facilities, show_service, max_points)
            folium.LayerControl(collapsed=True, position="topright").add_to(sub)
        if bounds:
            dm.fit_bounds(bounds, padding=(18, 18))
        return dm.get_root().render()
    except Exception:  # noqa: BLE001
        return None


def show_map(html_str: str, height: int = MAP_H):
    components.html(html_str, height=height, scrolling=False)


# ============================================================
# 6. GRAFIK (Plotly)
# ============================================================
def style_fig(fig, height=300, title=None, legend=False):
    fig.update_layout(
        template="plotly_white", height=height,
        margin=dict(l=18, r=18, t=58 if title else 24, b=16),
        font=dict(family=FONT, size=12, color="#334155"),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        title=dict(text=title, x=0.03, xanchor="left", font=dict(size=14, color=NAVY)) if title else None,
        showlegend=legend,
        hoverlabel=dict(font_family=FONT, bgcolor="#0B1B4D", font_color="#fff", bordercolor="#0B1B4D"),
        bargap=0.35,
    )
    if legend:
        fig.update_layout(legend=dict(orientation="h", y=1.14, x=1, xanchor="right", font=dict(size=12)))
    fig.update_yaxes(gridcolor="#EEF2F7", zeroline=False, showline=False, tickfont=dict(size=11, color=MUTED))
    fig.update_xaxes(showgrid=False, showline=False, tickfont=dict(size=12, color="#334155"))
    try:
        fig.update_layout(barcornerradius=9)  # plotly >= 6
    except Exception:  # noqa: BLE001
        pass
    return fig


def scenario_bar(df, col, title, selected, digits=0, suffix=""):
    d = df.dropna(subset=[col])
    if d.empty:
        return None
    keys = d["scenario"].tolist()
    vals = d[col].astype(float).tolist()
    stops = d["stops"].tolist() if "stops" in d.columns else [None] * len(keys)
    labels = [f"{SHORT_LABELS.get(k, k)}<br>({format_int(s)} halte)" if s is not None else SHORT_LABELS.get(k, k)
              for k, s in zip(keys, stops)]
    fig = go.Figure(go.Bar(
        x=labels, y=vals,
        marker=dict(color=[SCENARIO_COLORS.get(k, FALLBACK_COLOR) for k in keys],
                    line=dict(color=[NAVY if k == selected else "rgba(0,0,0,0)" for k in keys],
                              width=[2.5 if k == selected else 0 for k in keys])),
        text=[format_num(v, digits) + suffix for v in vals], textposition="outside", cliponaxis=False,
        textfont=dict(size=12.5, color=INK, family=FONT),
        hovertemplate="%{x}<br><b>%{text}</b><extra></extra>",
    ))
    fig.update_yaxes(range=[0, max(vals) * 1.22 if max(vals) > 0 else 1])
    return style_fig(fig, 320, title)


def pair_bar(spec, base_v, tgt_v, tgt_key):
    cats = [SHORT_LABELS["Existing"], SHORT_LABELS.get(tgt_key, tgt_key)]
    vals = [base_v, tgt_v]
    suffix = {"%": "%", "m": " m"}.get(spec["unit"], "")
    fig = go.Figure(go.Bar(
        x=cats, y=vals,
        marker=dict(color=[SCENARIO_COLORS["Existing"], SCENARIO_COLORS.get(tgt_key, FALLBACK_COLOR)]),
        text=[format_num(v, spec["digits"]) + suffix for v in vals],
        textposition="outside", cliponaxis=False, textfont=dict(size=13, color=INK, family=FONT),
        hovertemplate="%{x}<br><b>%{text}</b><extra></extra>",
    ))
    top = max(vals) * 1.25 if max(vals) > 0 else 1
    fig.update_yaxes(range=[0, top])
    fig.update_layout(bargap=0.45)
    return style_fig(fig, 270, f"{spec['label']} ({spec['unit']})")


# ============================================================
# 7. KOMPONEN HALAMAN YANG DIPAKAI BERSAMA
# ============================================================
def render_hero():
    md(f"""
    <div class="hero">
      <div class="hero-left">
        <div class="hero-badge">{icon('bus', 30)}</div>
        <div>
          <div class="hero-title">Dashboard Aksesibilitas &amp; Optimasi Lokasi Halte BRT Koridor VII</div>
          <div class="hero-sub">Wonogiri <span class="sep">●</span> Sukoharjo <span class="sep">●</span> Surakarta</div>
        </div>
      </div>
      <div class="hero-chips">
        <span class="chip">Network Analysis</span>
        <span class="chip">OD ≤ 400 m</span>
        <span class="chip">Location–Allocation (MCLP)</span>
      </div>
    </div>
    """)


def render_footer(selected: str):
    md(f"""
    <div class="foot-grid">
      <div class="foot"><div class="foot-ico">{icon('database', 20)}</div><div><b>Sumber Data</b>
        <span>BPS, BIG, OpenStreetMap, Dinas Perhubungan, dan hasil pengolahan penelitian.</span></div></div>
      <div class="foot"><div class="foot-ico">{icon('layers', 20)}</div><div><b>Metode Analisis</b>
        <span>Network analysis, OD 400 m, QGIS/QNEAT3, Python, dan Location–Allocation (MCLP).</span></div></div>
      <div class="foot"><div class="foot-ico">{icon('file', 20)}</div><div><b>Catatan</b>
        <span>Cakupan dihitung berdasarkan jaringan jalan eksisting dengan jarak jaringan 400 meter.</span></div></div>
      <div class="foot"><div class="foot-ico">{icon('calendar', 20)}</div><div><b>Skenario aktif / Tanggal</b>
        <span>{esc(SCENARIO_LABELS.get(selected, selected))} · {today_id()}</span></div></div>
    </div>
    """)


def load_recommendations(selected: str):
    if not RECOMMENDATIONS_FILE.exists():
        return None, "File recommendations.csv belum tersedia."
    rec = read_table(str(RECOMMENDATIONS_FILE))
    if rec.empty:
        return None, "Data rekomendasi belum dimasukkan. Isi setelah lokasi prioritas divalidasi."
    if "scenario" in rec.columns:
        rec = rec[rec["scenario"].astype(str) == selected]
    if rec.empty:
        return None, "Belum ada rekomendasi untuk skenario terpilih."
    return rec, None


def relocation_stats(scn: str):
    """Ringkasan perubahan lokasi halte untuk skenario scn (A1/A2); None jika data tidak ada."""
    try:
        if scn == "A1" and A1_MAPPING_FILE.exists():
            a1 = read_table(str(A1_MAPPING_FILE))
            moved = a1.loc[a1["status"] == "Direlokasi"]
            kept = a1.loc[a1["status"] == "Dipertahankan"]
            return [
                ("Halte direlokasi", f"{len(moved)} dari {len(a1)}", "halte lama yang berpindah lokasi"),
                ("Halte dipertahankan", str(len(kept)), "tetap di lokasi eksisting"),
                ("Rata-rata pergeseran", f"{format_float(moved['jarak_pergeseran_m'].mean(), 2)} m", "hanya halte yang berpindah"),
                ("Pergeseran maksimum", f"{format_float(moved['jarak_pergeseran_m'].max(), 2)} m", "sepanjang koridor"),
            ]
        if scn == "A2" and A2_SELECTED_FILE.exists():
            sel = read_table(str(A2_SELECTED_FILE))
            kept = sel.loc[sel["tipe_lokasi"] == "EKSISTING"]
            new = sel.loc[sel["tipe_lokasi"] == "KANDIDAT"]
            return [
                ("Lokasi A2 terpilih", str(len(sel)), "total halte hasil redistribusi"),
                ("Kandidat baru", str(len(new)), "lokasi yang belum ada halte"),
                ("Halte lama dipertahankan", str(len(kept)), "lokasi eksisting terpilih ulang"),
            ]
    except Exception:  # noqa: BLE001
        return None
    return None


# ============================================================
# 8. HALAMAN 1 - DASHBOARD
# ============================================================
def dashboard_kpis(selected: str, metrics: pd.DataFrame) -> str:
    row = row_of(metrics, selected)
    base = row_of(metrics, "Existing")
    compare = selected != "Existing" and base is not None

    def chip(key, better, digits=0, unit=""):
        if not compare:
            return ""
        a, b = num(row, key), num(base, key)
        if a is None or b is None:
            return ""
        return delta_chip(a - b, better, digits, unit, " vs eksisting")

    facilities_served = num(row, "facilities_served")
    facility_total = num(row, "facilities_total")
    facility_total = int(facility_total) if facility_total is not None else 179
    mean_distance = num(row, "mean_nearest_distance_m")

    cards = [
        kpi_card("Penduduk terlayani", format_int(num(row, "covered_population_weight")),
                 "jiwa · estimasi berbobot", "users", "green",
                 chip("covered_population_weight", "up")),
        kpi_card("Cakupan penduduk", format_float(num(row, "coverage_pct"), 2) + "%",
                 "dari total bobot demand", "pie", "green",
                 chip("coverage_pct", "up", 2, " pp")),
        kpi_card("Penduduk belum terlayani", format_int(num(row, "uncovered_population_weight")),
                 "jiwa · estimasi berbobot", "users", "red",
                 chip("uncovered_population_weight", "down")),
        kpi_card("Fasilitas terjangkau",
                 format_int(facilities_served) if facilities_served is not None else "Belum dianalisis",
                 f"unit dari {facility_total} fasilitas unik", "building", "purple",
                 chip("facilities_served", "up")),
        kpi_card("Rata-rata jarak centroid ke halte terdekat",
                 format_float(mean_distance, 0) if mean_distance is not None else "Belum tersedia",
                 "meter · hanya demand terlayani (OD ≤ 400 m)", "route", "blue",
                 chip("mean_nearest_distance_m", "down", 1, " m"), wide=True),
    ]
    return f'<div class="kpi-grid">{"".join(cards)}</div>'


def page_dashboard(selected: str, metrics: pd.DataFrame):
    row = row_of(metrics, selected)
    left, center, right = st.columns([1.1, 4.3, 2.35], gap="medium")

    with left:
        section("Keterangan peta")
        md(legend_html())

    with center:
        section("Peta aksesibilitas berdasarkan network analysis",
                scenario_pill(selected, num(row, "stops")))
        show_map(map_html(selected))

    with right:
        section("Ringkasan indikator")
        md(dashboard_kpis(selected, metrics))

    with st.expander("Catatan metodologi peta dan KPI"):
        st.caption("Demand hijau = terlayani dan merah = belum terlayani menurut direct OD 400 m untuk skenario terpilih. "
                   "Fasilitas (segi enam) teal = terjangkau dan merah tua = belum terjangkau menurut direct network OD 400 m.")
        st.caption("Poligon service area 400 m ditampilkan sesuai skenario aktif: Existing, A1, atau A2. "
                   "Layer A1/A2 dibaca dari GPKG hasil generator service area.")
        if selected == "Existing":
            st.caption("Klasifikasi demand Existing menggunakan direct OD 400 m. Poligon service area QGIS ditampilkan sebagai "
                       "layer visual/cross-check; klasifikasi fasilitas direct OD dapat berbeda dari poligon QGIS.")
        st.caption("Jumlah fasilitas terjangkau dihitung dari direct network OD ≤ 400 m pada 179 fasilitas unik. "
                   "Dataset sumber berisi 186 rekaman; 7 rekaman duplikat identik dihapus.")
        st.caption("Status poligon service-area QGIS Existing (37/186 rekaman) adalah klasifikasi berbeda dan tidak dicampur "
                   "dengan hasil direct network OD ini.")
        st.caption(f"Jumlah halte: {format_int(num(row, 'stops'))} | Status solver: "
                   f"{row.get('solver_status', 'Belum dicatat') if row is not None else 'Belum dicatat'}")

    # ----- baris bawah: grafik antar skenario + rekomendasi -----
    chart_area, rec_area = st.columns([2.4, 1.2], gap="medium")
    with chart_area:
        section("Perbandingan kinerja antar skenario")
        plot_data = metrics[metrics["scenario"].isin(SCENARIO_LABELS.keys())].copy()
        order = {k: i for i, k in enumerate(SCENARIO_LABELS)}
        plot_data = plot_data.sort_values("scenario", key=lambda s: s.map(order))
        c1, c2, c3 = st.columns(3, gap="small")
        with c1:
            fig = scenario_bar(plot_data, "coverage_pct", "Cakupan penduduk (%)", selected, 2, "%")
            if fig:
                show_chart(fig)
        with c2:
            fig = scenario_bar(plot_data, "uncovered_population_weight", "Penduduk belum terlayani (jiwa)", selected)
            if fig:
                show_chart(fig)
        with c3:
            if "facilities_served" in plot_data.columns and plot_data["facilities_served"].notna().any():
                fig = scenario_bar(plot_data, "facilities_served", "Fasilitas terjangkau (unit)", selected)
                if fig:
                    show_chart(fig)
            else:
                st.info("Hasil aksesibilitas fasilitas belum tersedia. Jalankan notebook analisis fasilitas terlebih dahulu.")

    with rec_area:
        section("Rekomendasi lokasi halte prioritas")
        rec, msg = load_recommendations(selected)
        if rec is None:
            st.info(msg)
        else:
            md(reco_table_html(rec, limit=5))
            st.caption("Daftar lengkap ada di halaman **Rekomendasi & Catatan**.")


# ============================================================
# 9. HALAMAN 2 - PERBANDINGAN SKENARIO (BARU)
# ============================================================
def build_insights(tgt: str, brow, trow) -> list[str]:
    name = SHORT_LABELS.get(tgt, tgt)
    out = []
    b, t = num(brow, "coverage_pct"), num(trow, "coverage_pct")
    if b is not None and t is not None:
        d = t - b
        verb = "naik" if d > 0 else "turun" if d < 0 else "tidak berubah"
        extra = f" sebesar {format_float(abs(d), 2)} poin persentase" if d != 0 else ""
        out.append(f"Cakupan penduduk <b>{verb}</b>{extra}, dari {format_float(b, 2)}% (Eksisting) "
                   f"menjadi {format_float(t, 2)}% ({name}).")
    b, t = num(brow, "uncovered_population_weight"), num(trow, "uncovered_population_weight")
    if b is not None and t is not None and b > 0:
        d = t - b
        verb = "berkurang" if d < 0 else "bertambah" if d > 0 else "tetap"
        out.append(f"Penduduk belum terlayani <b>{verb}</b> {format_int(abs(d))} jiwa "
                   f"({format_float(abs(d) / b * 100, 1)}% dari kondisi Eksisting).")
    b, t = num(brow, "facilities_served"), num(trow, "facilities_served")
    if b is not None and t is not None:
        d = t - b
        verb = "bertambah" if d > 0 else "berkurang" if d < 0 else "tetap"
        out.append(f"Fasilitas yang terjangkau halte <b>{verb}</b> {format_int(abs(d))} unit "
                   f"({format_int(b)} → {format_int(t)}).")
    b, t = num(brow, "mean_nearest_distance_m"), num(trow, "mean_nearest_distance_m")
    if b is not None and t is not None:
        d = t - b
        verb = "makin dekat" if d < 0 else "makin jauh" if d > 0 else "tidak berubah"
        out.append(f"Rata-rata jarak centroid terlayani ke halte terdekat <b>{verb}</b> "
                   f"({format_float(b, 1)} m → {format_float(t, 1)} m).")
    b, t = num(brow, "stops"), num(trow, "stops")
    if b is not None and t is not None:
        out.append("Jumlah halte sama (" + format_int(t) + ")." if b == t
                   else f"Jumlah halte berubah dari {format_int(b)} menjadi {format_int(t)}.")
    return out


def facility_type_compare(base: str, tgt: str):
    if not FACILITY_TYPE_SUMMARY_FILE.exists():
        return
    df = read_table(str(FACILITY_TYPE_SUMMARY_FILE))
    need = {"scenario", "facility_type", "facilities_served"}
    if not need.issubset(df.columns):
        return
    b = df[df["scenario"] == base].set_index("facility_type")
    t = df[df["scenario"] == tgt].set_index("facility_type")
    types = [x for x in b.index if x in t.index]
    if not types:
        return
    fig = go.Figure()
    for key, src in ((base, b), (tgt, t)):
        vals = [float(src.loc[x, "facilities_served"]) for x in types]
        fig.add_bar(name=SHORT_LABELS.get(key, key), x=types, y=vals,
                    marker_color=SCENARIO_COLORS.get(key, FALLBACK_COLOR),
                    text=[format_int(v) for v in vals], textposition="outside", cliponaxis=False,
                    hovertemplate="%{x}<br>" + SHORT_LABELS.get(key, key) + ": <b>%{y}</b><extra></extra>")
    fig.update_layout(barmode="group")
    fig.update_yaxes(rangemode="tozero")
    style_fig(fig, 340, "Fasilitas terjangkau menurut jenis (unit)", legend=True)
    fig.update_layout(bargap=0.3, bargroupgap=0.08)
    show_chart(fig)


def page_compare(metrics: pd.DataFrame):
    targets = [s for s in ("A1", "A2") if s in metrics["scenario"].tolist()]
    base_row = row_of(metrics, "Existing")
    if base_row is None or not targets:
        st.warning("Halaman ini membutuhkan baris 'Existing' serta minimal satu skenario A1/A2 di scenario_metrics.csv.")
        return

    section("Bandingkan dengan kondisi eksisting")
    tgt = st.radio(
        "Pembanding", targets, horizontal=True, key="cmp_target", label_visibility="collapsed",
        format_func=lambda x: f"Eksisting  vs  {SCENARIO_LABELS.get(x, x)}",
    )
    trow = row_of(metrics, tgt)

    # --- temuan utama ---
    insights = build_insights(tgt, base_row, trow)
    if insights:
        md('<div class="insight"><div class="insight-t">Temuan utama</div><ul>'
           + "".join(f"<li>{i}</li>" for i in insights) + "</ul></div>")

    # --- kartu selisih ---
    section("Selisih indikator utama", sub=f"Nilai besar = {SHORT_LABELS.get(tgt, tgt)}. Chip = selisih terhadap Eksisting "
                                         "(hijau = membaik, merah = memburuk).")
    cards = []
    for spec in METRIC_SPECS[:6]:
        a, b = num(trow, spec["key"]), num(base_row, spec["key"])
        if a is None:
            continue
        suffix = {"%": "%", "m": " m"}.get(spec["unit"], "")
        extra = ""
        if b is not None:
            extra = (f'<div class="kpi-extra">Eksisting: {format_num(b, spec["digits"])}{suffix}</div>'
                     + delta_chip(a - b, spec["better"], spec["digits"], spec["dunit"]))
        cards.append(kpi_card(spec["label"], format_num(a, spec["digits"]) + suffix, spec["unit"] if suffix == "" else "",
                              spec["icon"], spec["accent"], extra))
    md(f'<div class="kpi-grid auto cols3">{"".join(cards)}</div>')

    # --- peta berdampingan ---
    section("Peta berdampingan", sub="Geser atau zoom di salah satu peta — peta lainnya mengikuti.")
    o1, o2, o3, _ = st.columns([1, 1, 1, 2])
    show_demand = o1.checkbox("Centroid demand", value=True, key="cmp_demand")
    show_fac = o2.checkbox("Fasilitas", value=True, key="cmp_fac")
    show_service = o3.checkbox("Service area", value=True, key="cmp_service")

    ca, cb = st.columns(2, gap="small")
    chip_html = lambda s: (f'<span class="map-chip" style="--c:{SCENARIO_COLORS.get(s, FALLBACK_COLOR)}">'
                         f'{svg_marker(SCENARIO_SHAPES.get(s, "circle"), SCENARIO_COLORS.get(s, FALLBACK_COLOR), 16)}'
                         f'{esc(SCENARIO_LABELS.get(s, s))} · {format_int(num(row_of(metrics, s), "stops"))} halte</span>')
    with ca:
        md(chip_html("Existing"))
    with cb:
        md(chip_html(tgt))

    dual = dual_map_html("Existing", tgt, show_demand, show_fac, show_service)
    if dual:
        show_map(dual, MAP_H)
    else:  # fallback bila DualMap tidak tersedia di versi folium
        m1, m2 = st.columns(2, gap="small")
        with m1:
            show_map(map_html("Existing", show_demand, show_fac, show_service, 2500))
        with m2:
            show_map(map_html(tgt, show_demand, show_fac, show_service, 2500))
    md(legend_html(inline=True))

    # --- grafik berpasangan ---
    section("Grafik perbandingan", sub=f"Eksisting (biru) vs {SHORT_LABELS.get(tgt, tgt)}.")
    specs = [s for s in METRIC_SPECS if num(base_row, s["key"]) is not None and num(trow, s["key"]) is not None
             and s["key"] != "stops"]
    for i in range(0, len(specs), 3):
        cols = st.columns(3, gap="small")
        for col, spec in zip(cols, specs[i:i + 3]):
            with col:
                show_chart(pair_bar(spec, num(base_row, spec["key"]), num(trow, spec["key"]), tgt))
    facility_type_compare("Existing", tgt)

    # --- perubahan lokasi halte ---
    stats = relocation_stats(tgt)
    if stats:
        section(f"Perubahan posisi halte ({SHORT_LABELS.get(tgt, tgt)})")
        md(stat_grid(stats))
        st.caption("Detail per halte tersedia di halaman **Perubahan Halte**.")

    # --- tabel lengkap ---
    section("Tabel perbandingan lengkap")
    rows = []
    for spec in METRIC_SPECS:
        a, b = num(trow, spec["key"]), num(base_row, spec["key"])
        if a is None and b is None:
            continue
        suffix = {"%": "%", "m": " m"}.get(spec["unit"], "")
        d = (a - b) if (a is not None and b is not None) else None
        pct = ""
        if d is not None and b not in (None, 0) and spec["unit"] != "%":
            pct = f"{format_signed(d / b * 100, 1)}%"
        rows.append([
            spec["label"],
            (format_num(b, spec["digits"]) + suffix) if b is not None else "-",
            (format_num(a, spec["digits"]) + suffix) if a is not None else "-",
            delta_chip(d, spec["better"], spec["digits"], spec["dunit"]) if d is not None else "-",
            pct or "-",
        ])
    md(table_html(["Indikator", "Eksisting", SHORT_LABELS.get(tgt, tgt), "Selisih", "Perubahan relatif"],
                  rows, raw_cols={3}))


# ============================================================
# 10. HALAMAN 3 - PERUBAHAN POSISI HALTE
# ============================================================
def page_changes():
    section("Perubahan posisi halte: dari eksisting ke hasil optimasi")
    a1_tab, a2_tab = st.tabs(["A1 - Relokasi lokal", "A2 - Redistribusi koridor"])

    with a1_tab:
        if not A1_MAPPING_FILE.exists():
            st.warning("File data/a1_relocation_mapping.csv belum ditemukan.")
        else:
            a1_map = read_table(str(A1_MAPPING_FILE))
            moved = a1_map.loc[a1_map["status"] == "Direlokasi"]
            kept = a1_map.loc[a1_map["status"] == "Dipertahankan"]
            md(stat_grid([
                ("Halte direlokasi", f"{len(moved)} dari {len(a1_map)}", ""),
                ("Halte dipertahankan", str(len(kept)), ""),
                ("Rata-rata pergeseran (yang pindah)", f"{moved['jarak_pergeseran_m'].mean():.2f} m", ""),
                ("Pergeseran maksimum", f"{moved['jarak_pergeseran_m'].max():.2f} m", ""),
            ]))
            mean_all = a1_map["jarak_pergeseran_m"].mean()

            g1, g2 = st.columns([1.3, 1], gap="medium")
            with g1:
                fig = go.Figure(go.Histogram(
                    x=a1_map["jarak_pergeseran_m"], nbinsx=24,
                    marker=dict(color=SCENARIO_COLORS["A1"], line=dict(color="#fff", width=1)),
                    hovertemplate="Pergeseran %{x} m<br>%{y} halte<extra></extra>"))
                fig.update_xaxes(title_text="Pergeseran sepanjang koridor (m)", title_font=dict(size=11, color=MUTED))
                fig.update_yaxes(title_text="Jumlah halte", title_font=dict(size=11, color=MUTED))
                show_chart(style_fig(fig, 300, "Sebaran jarak pergeseran halte A1"))
            with g2:
                md('<div class="card"><ul>'
                   "<li>Pemetaan A1 bersifat langsung berdasarkan file <b>A1_pergeseran_65_halte.csv</b>.</li>"
                   "<li>Jarak adalah perubahan <i>chainage</i> sepanjang koridor, bukan jarak garis lurus.</li>"
                   "<li>Nilai positif bergerak ke arah <b>Surakarta</b>; nilai negatif ke arah <b>Wonogiri</b>.</li>"
                   f"<li>Rata-rata 89,06 m dihitung hanya untuk 59 halte yang berpindah; rata-rata seluruh {len(a1_map)} halte "
                   f"termasuk enam halte tetap adalah <b>{mean_all:.2f} m</b> (angka ini yang digunakan pada rekap artikel).</li>"
                   "</ul></div>")

            a1_display = a1_map[[
                "halte_lama_id", "halte_lama_nama", "halte_baru_id",
                "halte_baru_kelurahan", "jarak_pergeseran_m", "arah_pergeseran", "status",
            ]].rename(columns={
                "halte_lama_id": "ID halte lama", "halte_lama_nama": "Nama halte lama",
                "halte_baru_id": "ID lokasi A1", "halte_baru_kelurahan": "Kelurahan lokasi A1",
                "jarak_pergeseran_m": "Pergeseran (m)", "arah_pergeseran": "Arah pergeseran", "status": "Status",
            })
            st.write("")
            show_df(a1_display)
            st.download_button(
                "Unduh tabel perubahan halte A1 (CSV)",
                data=a1_map.to_csv(index=False).encode("utf-8-sig"),
                file_name="A1_perubahan_halte_lama_ke_lokasi_baru.csv", mime="text/csv",
            )

    with a2_tab:
        if not (A2_CROSSWALK_FILE.exists() and A2_SELECTED_FILE.exists()):
            st.warning("File pemetaan A2 belum ditemukan di folder data/.")
        else:
            a2_map = read_table(str(A2_CROSSWALK_FILE))
            a2_sel = read_table(str(A2_SELECTED_FILE))
            retained = a2_sel.loc[a2_sel["tipe_lokasi"] == "EKSISTING"]
            new = a2_sel.loc[a2_sel["tipe_lokasi"] == "KANDIDAT"]
            unique_targets = a2_map["lokasi_A2_terpilih_terdekat_id"].nunique()
            md(stat_grid([
                ("Lokasi A2 terpilih", str(len(a2_sel)), ""),
                ("Kandidat baru", str(len(new)), ""),
                ("Halte lama dipertahankan", str(len(retained)), ""),
            ]))

            g1, g2 = st.columns([1, 1.3], gap="medium")
            with g1:
                fig = go.Figure(go.Pie(
                    labels=["Halte lama dipertahankan", "Kandidat baru"], values=[len(retained), len(new)],
                    hole=0.62, marker=dict(colors=[SCENARIO_COLORS["Existing"], SCENARIO_COLORS["A2"]],
                                           line=dict(color="#fff", width=3)),
                    textinfo="value", textfont=dict(size=14, color="#fff", family=FONT), sort=False))
                style_fig(fig, 300, "Komposisi lokasi A2", legend=True)
                fig.update_layout(legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center"))
                show_chart(fig)
            with g2:
                md('<div class="card"><ul>'
                   "<li><b>Penting:</b> A2 adalah redistribusi koridor secara menyeluruh, bukan relokasi satu-per-satu.</li>"
                   "<li>Karena model tidak menyimpan pasangan asal untuk setiap kandidat baru, tabel di bawah menunjukkan "
                   "lokasi A2 terpilih yang paling dekat dengan setiap halte lama berdasarkan chainage koridor.</li>"
                   "<li>Satu lokasi A2 dapat menjadi lokasi terdekat bagi lebih dari satu halte lama, jadi kolom ini "
                   "<b>bukan</b> klaim bahwa halte lama tersebut secara langsung dipindahkan ke sana.</li>"
                   f"<li>Dari 65 halte lama, terdapat <b>{unique_targets}</b> ID lokasi A2 terpilih yang menjadi padanan terdekat. "
                   "Empat lokasi eksisting dipertahankan persis: H001, H021, H055, dan H059.</li>"
                   "</ul></div>")

            a2_display = a2_map[[
                "halte_lama_id", "halte_lama_nama", "lokasi_A2_terpilih_terdekat_id",
                "lokasi_A2_kelurahan", "tipe_lokasi_A2", "jarak_chainage_ke_lokasi_A2_terdekat_m", "status",
            ]].rename(columns={
                "halte_lama_id": "ID halte lama", "halte_lama_nama": "Nama halte lama",
                "lokasi_A2_terpilih_terdekat_id": "Lokasi A2 terdekat", "lokasi_A2_kelurahan": "Kelurahan lokasi A2",
                "tipe_lokasi_A2": "Tipe lokasi terpilih",
                "jarak_chainage_ke_lokasi_A2_terdekat_m": "Selisih chainage (m)", "status": "Keterangan",
            })
            st.write("")
            show_df(a2_display)
            st.download_button(
                "Unduh padanan halte lama ke lokasi A2 terdekat (CSV)",
                data=a2_map.to_csv(index=False).encode("utf-8-sig"),
                file_name="A2_halte_lama_ke_lokasi_terdekat.csv", mime="text/csv",
            )
            with st.expander("Lihat seluruh 65 lokasi halte yang dipilih pada A2"):
                a2_sel_display = a2_sel[[
                    "urutan_A2", "lokasi_A2_id", "tipe_lokasi", "kelurahan", "halte_existing_terdekat_id",
                    "halte_existing_terdekat_nama", "jarak_chainage_ke_existing_terdekat_m", "status",
                ]].rename(columns={
                    "urutan_A2": "Urutan koridor", "lokasi_A2_id": "ID lokasi A2", "tipe_lokasi": "Tipe",
                    "kelurahan": "Kelurahan", "halte_existing_terdekat_id": "ID halte lama terdekat",
                    "halte_existing_terdekat_nama": "Nama halte lama terdekat",
                    "jarak_chainage_ke_existing_terdekat_m": "Selisih chainage (m)", "status": "Status lokasi",
                })
                show_df(a2_sel_display)
                st.download_button(
                    "Unduh 65 lokasi terpilih A2 (CSV)",
                    data=a2_sel.to_csv(index=False).encode("utf-8-sig"),
                    file_name="A2_65_lokasi_terpilih_dan_referensi_halte_lama.csv", mime="text/csv",
                )


# ============================================================
# 11. HALAMAN 4 - FASILITAS
# ============================================================
def page_facilities(selected: str):
    section("Daftar fasilitas yang terjangkau oleh halte", scenario_pill(selected))
    if not FACILITY_ACCESS_FILE.exists():
        st.warning("File facility_accessibility_by_scenario.csv belum tersedia. Jalankan notebook analisis fasilitas terlebih dahulu.")
        return

    fa = read_table(str(FACILITY_ACCESS_FILE))
    fa = fa.loc[fa["scenario"].astype(str) == selected].copy()
    fa["_served"] = fa["served_400m"].fillna(False).astype(bool)
    served = int(fa["_served"].sum())
    total = int(fa["facility_uid"].nunique())
    md(stat_grid([
        ("Fasilitas terjangkau", f"{served} / {total}", "unit unik"),
        ("Belum terjangkau", str(total - served), "unit unik"),
        ("Persentase terjangkau", f"{format_float(served / total * 100, 2)}%" if total else "-", "ambang jaringan 400 m"),
    ]))

    g1, g2 = st.columns([1, 1.5], gap="medium")
    with g1:
        fig = go.Figure(go.Pie(
            labels=["Terjangkau", "Belum terjangkau"], values=[served, total - served], hole=0.65, sort=False,
            marker=dict(colors=[FAC_SERVED, FAC_UNSERVED], line=dict(color="#fff", width=3)),
            textinfo="value", textfont=dict(size=14, color="#fff", family=FONT)))
        style_fig(fig, 320, "Status akses fasilitas", legend=True)
        fig.update_layout(legend=dict(orientation="h", y=-0.05, x=0.5, xanchor="center"))
        show_chart(fig)
    with g2:
        by_type = (fa.assign(ok=fa["_served"].astype(int), no=(~fa["_served"]).astype(int))
                     .groupby(fa["facility_type"].fillna("Belum diklasifikasi").astype(str))[["ok", "no"]].sum()
                     .sort_values("ok", ascending=False))
        fig = go.Figure()
        fig.add_bar(name="Terjangkau", x=by_type.index, y=by_type["ok"], marker_color=FAC_SERVED,
                    text=by_type["ok"], textposition="inside", textfont=dict(color="#fff"))
        fig.add_bar(name="Belum terjangkau", x=by_type.index, y=by_type["no"], marker_color=FAC_UNSERVED,
                    text=by_type["no"], textposition="inside", textfont=dict(color="#fff"))
        fig.update_layout(barmode="stack")
        style_fig(fig, 320, "Akses fasilitas menurut jenis (unit)", legend=True)

        show_chart(fig)

    f1, f2 = st.columns(2)
    with f1:
        type_options = ["Semua"] + sorted(fa["facility_type"].dropna().astype(str).unique().tolist())
        selected_type = st.selectbox("Filter jenis fasilitas", type_options, key="facility_type_filter")
    with f2:
        selected_status = st.selectbox("Filter status akses",
                                       ["Terjangkau saja", "Belum terjangkau saja", "Semua fasilitas"],
                                       key="facility_status_filter")

    view = fa.copy()
    if selected_type != "Semua":
        view = view.loc[view["facility_type"] == selected_type]
    if selected_status == "Terjangkau saja":
        view = view.loc[view["_served"]]
    elif selected_status == "Belum terjangkau saja":
        view = view.loc[~view["_served"]]

    display_cols = ["facility_name", "facility_type", "kelurahan", "nearest_stop_label",
                    "nearest_network_distance_m", "served_400m"]
    display = view[display_cols].rename(columns={
        "facility_name": "Nama fasilitas", "facility_type": "Jenis fasilitas", "kelurahan": "Kelurahan",
        "nearest_stop_label": "Halte terdekat", "nearest_network_distance_m": "Jarak jaringan (m)",
        "served_400m": "Terjangkau ≤400 m",
    }).copy()
    display["Terjangkau ≤400 m"] = display["Terjangkau ≤400 m"].map({True: "Ya", False: "Tidak"})
    st.caption(f"Menampilkan {len(display)} fasilitas untuk skenario {SCENARIO_LABELS.get(selected, selected)}. "
               "Jarak adalah jarak jaringan termasuk offset akses ke jalan.")
    show_df(display)
    st.download_button(
        "Unduh daftar fasilitas sesuai filter (CSV)",
        data=view.drop(columns="_served").to_csv(index=False).encode("utf-8-sig"),
        file_name=f"Fasilitas_{selected}_400m.csv", mime="text/csv",
    )

    if FACILITY_TYPE_SUMMARY_FILE.exists():
        with st.expander("Lihat ringkasan fasilitas terjangkau menurut jenis"):
            by_t = read_table(str(FACILITY_TYPE_SUMMARY_FILE))
            by_t = by_t.loc[by_t["scenario"] == selected].copy().rename(columns={
                "facility_type": "Jenis fasilitas", "total_facilities": "Total unik",
                "facilities_served": "Terjangkau", "facilities_unserved": "Belum terjangkau",
                "coverage_pct": "Cakupan (%)",
            })
            show_df(by_t)

    if FACILITY_PAIRS_FILE.exists():
        with st.expander("Lihat semua pasangan fasilitas–halte dalam jarak 400 m"):
            pairs = read_table(str(FACILITY_PAIRS_FILE))
            pairs = pairs.loc[pairs["scenario"] == selected].copy()
            pairs = pairs[["facility_name", "facility_type", "facility_kelurahan", "stop_id",
                           "stop_name", "stop_kelurahan", "distance_m"]].rename(columns={
                "facility_name": "Nama fasilitas", "facility_type": "Jenis",
                "facility_kelurahan": "Kelurahan fasilitas", "stop_id": "ID halte",
                "stop_name": "Nama/lokasi halte", "stop_kelurahan": "Kelurahan halte",
                "distance_m": "Jarak jaringan (m)",
            })
            st.caption("Satu fasilitas dapat terhubung ke lebih dari satu halte dalam ambang 400 m; tabel ini menampilkan "
                       "seluruh pasangan, bukan hanya halte terdekat.")
            show_df(pairs)
            st.download_button(
                "Unduh seluruh pasangan fasilitas–halte (CSV)",
                data=pairs.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"Pasangan_Fasilitas_Halte_{selected}_400m.csv", mime="text/csv",
            )


# ============================================================
# 12. HALAMAN 5 - REKOMENDASI & CATATAN
# ============================================================
NOTES = [
    "Bobot penduduk merupakan estimasi hasil alokasi proporsional luas residential, bukan jumlah penumpang aktual.",
    "Cakupan MCLP menggunakan direct OD 400 m; poligon service area dipakai sebagai visualisasi/cross-check.",
    "Titik demand pada peta disampling untuk performa; angka KPI memakai seluruh 63.838 demand point.",
    "Status demand Existing, A1, dan A2 berasal dari gabungan OD yang telah dideduplikasi per demand_id.",
    "Akses fasilitas pada dashboard dihitung dengan direct network OD ≤ 400 m untuk 179 fasilitas unik; "
    "7 rekaman identik dari 186 rekaman mentah dihapus.",
    "Hasil QGIS polygon Existing (37/186 rekaman) merupakan klasifikasi berbeda dan tidak dicampur dengan hasil direct network OD.",
    "Graph fasilitas pada notebook: 72.807 node dan 80.437 segmen; cocokkan dengan audit graph artikel "
    "(72.823 node dan 80.410 segmen) sebelum memakai angka fasilitas sebagai hasil final publikasi.",
]


def page_reco(selected: str):
    rec_col, note_col = st.columns([1.7, 1], gap="medium")
    with rec_col:
        section("Rekomendasi lokasi halte prioritas", scenario_pill(selected))
        rec, msg = load_recommendations(selected)
        if rec is None:
            st.info(msg)
        else:
            md(reco_table_html(rec))
            st.download_button(
                "Unduh rekomendasi (CSV)",
                data=rec.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"Rekomendasi_{selected}.csv", mime="text/csv",
            )
    with note_col:
        section("Catatan interpretasi")
        md('<div class="card"><ul>' + "".join(f"<li>{esc(n)}</li>" for n in NOTES) + "</ul></div>")


# ============================================================
# 13. ALUR UTAMA APLIKASI
# ============================================================
def main():
    inject_css()

    if not METRICS_FILE.exists():
        st.error("File data/scenario_metrics.csv tidak ditemukan.")
        st.stop()

    metrics = read_table(str(METRICS_FILE))
    required = {
        "scenario", "stops", "covered_demand_points", "covered_population_weight",
        "total_population_weight", "coverage_pct", "uncovered_population_weight",
        "gaps_within_interval_pct", "spacing_deviation_m",
    }
    missing_cols = required - set(metrics.columns)
    if missing_cols:
        st.error(f"Kolom wajib pada scenario_metrics.csv belum lengkap: {', '.join(sorted(missing_cols))}")
        st.stop()
    metrics["scenario"] = metrics["scenario"].astype(str).str.strip()
    scenario_options = metrics["scenario"].tolist()

    render_hero()
    st.write("")

    # ----- navigasi halaman + pilihan skenario -----
    nav_col, sel_col = st.columns([4.3, 1.5], gap="medium")
    with nav_col:
        page = st.radio("Halaman", PAGES, horizontal=True, key="page", label_visibility="collapsed")

    needs_scenario = page in ("Dashboard", "Fasilitas", "Rekomendasi & Catatan")
    default = st.session_state.get("scenario_value", scenario_options[0])
    if default not in scenario_options:
        default = scenario_options[0]
    if needs_scenario:
        with sel_col:
            selected = st.selectbox(
                "Pilih skenario", scenario_options, index=scenario_options.index(default),
                format_func=lambda x: f"Skenario: {SCENARIO_LABELS.get(x, x)}",
                label_visibility="collapsed", key="scenario_select",
            )
        st.session_state["scenario_value"] = selected
    else:
        selected = default

    # ----- peringatan layer -----
    missing_layers = [
        p.name for key, p in GPKG_FILES.items()
        if key != "service_area" and not p.exists()
    ]
    if missing_layers:
        st.warning("Layer belum ditemukan di folder data/: " + ", ".join(missing_layers))
    for key in GPKG_FILES:
        if key == "service_area":
            continue
        _, err = read_layer(str(GPKG_FILES[key]))
        if err and "tidak ditemukan" not in err:
            st.warning(err)

    missing_service_areas = []
    for scenario in ("Existing", "A1", "A2"):
        service_layer = get_service_area(scenario)
        if service_layer is None or service_layer.empty:
            missing_service_areas.append(scenario)
    if missing_service_areas:
        st.warning(
            "Service area belum ditemukan untuk: " + ", ".join(missing_service_areas)
            + ". Pastikan file GPKG berada di folder HASIL_SERVICE_AREA_PYTHON "
            "atau folder data dashboard."
        )

    st.write("")
    if page == "Dashboard":
        page_dashboard(selected, metrics)
    elif page == "Perbandingan Skenario":
        page_compare(metrics)
    elif page == "Perubahan Halte":
        page_changes()
    elif page == "Fasilitas":
        page_facilities(selected)
    else:
        page_reco(selected)

    render_footer(selected)


main()