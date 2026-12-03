# -*- coding: utf-8 -*-
"""
GENERATE BAB IV MAPS — TRANS JATENG BRT CORRIDOR VII
----------------------------------------------------
Script kartografi untuk menghasilkan gambar Bab IV dengan judul peta berbahasa Inggris.

Script ini TIDAK menghitung ulang:
- graph / Dijkstra / OD Matrix,
- MCLP / pemilihan halte,
- sensitivitas lambda.

Script hanya membaca output spasial dan tabel yang sudah dihasilkan notebook penelitian.

Cara pakai:
1. Ubah BASE_DIR sesuai folder proyek di komputer.
2. Pastikan input GPKG/CSV yang diperlukan tersedia.
3. Jalankan: python generate_bab4_maps.py
4. Hasil PNG disimpan ke BASE_DIR/gambar/bab4/

Library:
    geopandas, pyogrio, pandas, numpy, matplotlib, shapely

Catatan:
- Service area Figure 4.5 harus berasal dari polygon service-area QGIS yang benar.
  Script tidak membuat buffer Euclidean 400 m sebagai pengganti service area jaringan.
- Jika file batas administrasi tidak terdeteksi otomatis, isi BOUNDARIES_PATH.
"""

from pathlib import Path
import warnings
import math
import numpy as np
import pandas as pd
import geopandas as gpd
import pyogrio
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter
from shapely.geometry import LineString

# ============================================================
# 1. KONFIGURASI PROYEK — UBAH BAGIAN INI JIKA FOLDER BERBEDA
# ============================================================

BASE_DIR = Path(r"D:\SKRPS\SEMHAS_NOVEMBER_INSYAALLAH")

PRE_DIR = BASE_DIR / "02_PREPROCESSING"
EXISTING_DIR = BASE_DIR / "HASIL_MCLP_ZONA_2_SKENARIO"
OPT_DIR = BASE_DIR / "HASIL_MCLP_A_65_PENALTI_SENSITIVITY"
OD_DIR = BASE_DIR / "OUTPUT_OD"
FACILITY_AUDIT_DIR = BASE_DIR / "HASIL_AUDIT_FASILITAS_GRAPH_OD"

OUTPUT_DIR = BASE_DIR / "gambar" / "bab4"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

TARGET_CRS = "EPSG:32749"

# Jika auto-detection batas administrasi gagal, isi path lengkap, contoh:
# BOUNDARIES_PATH = BASE_DIR / "Streamlit_Dashboard_BRT_Updated" / "data" / "boundaries.gpkg"
BOUNDARIES_PATH = None
BOUNDARIES_LAYER = "02_batas_administrasi_studi"

# Isi path polygon service area yang benar-benar diekspor dari QGIS.
# Jangan isi dengan buffer Euclidean biasa.
# Contoh:
# SERVICE_AREA_PATH = BASE_DIR / "03_NETWORK_ANALYSIS" / "service_area_existing.gpkg"
SERVICE_AREA_PATH = None
SERVICE_AREA_LAYER = None

# ============================================================
# 2. PATH INPUT — DISESUAIKAN DENGAN NOTEBOOK ASLI
# ============================================================

PATHS = {
    "route": PRE_DIR / "02_rute_BRT.gpkg",
    "roads": PRE_DIR / "jalan_FULL_studi.gpkg",
    "existing": EXISTING_DIR / "halte_eksisting_untuk_OD.gpkg",
    "candidate": EXISTING_DIR / "kandidat_berzona_untuk_OD.gpkg",
    "pool": EXISTING_DIR / "pool_65_halte_dan_kandidat.gpkg",
    "a1": OPT_DIR / "A1_65_halte_optimal.gpkg",
    "a2": OPT_DIR / "A2_65_halte_optimal.gpkg",
    "demand": PRE_DIR / "02_final_demand_point.gpkg",
    "status_demand": OD_DIR / "Status_Demand_OD.csv",
    "sensitivity": OPT_DIR / "SENSITIVITY_LAMBDA" / "sensitivity_lambda_summary.csv",
    "a1_moves": OPT_DIR / "A1_pergeseran_65_halte.csv",
    "fac_existing": FACILITY_AUDIT_DIR / "facilities_Existing_status.gpkg",
    "fac_a1": FACILITY_AUDIT_DIR / "facilities_A1_status.gpkg",
    "fac_a2": FACILITY_AUDIT_DIR / "facilities_A2_status.gpkg",
}

# Alternatif file fasilitas dari notebook dashboard lama.
DASHBOARD_FACILITY_GPKG = (
    BASE_DIR / "Streamlit_Dashboard_BRT_Updated" / "data"
    / "facility_accessibility_by_scenario.gpkg"
)

# ============================================================
# 3. STYLE KARTOGRAFI
# ============================================================

COLORS = {
    "background": "#FFFFFF",
    "admin": "#9AA4B2",
    "roads": "#D9DEE5",
    "route": "#E87524",
    "existing": "#687386",
    "served": "#18865B",
    "unserved": "#C9CED6",
    "a1": "#168A70",
    "a2": "#356FC2",
    "retained": "#E2A52B",
    "movement": "#8B5CF6",
    "candidate": "#4C78A8",
}

ZONE_COLORS = {
    1: "#4477AA",
    2: "#66A61E",
    3: "#E6AB02",
    4: "#AA4499",
    5: "#CC6677",
}

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.titlesize": 15,
    "axes.titleweight": "bold",
    "figure.facecolor": "white",
    "savefig.facecolor": "white",
})


# ============================================================
# 4. FUNGSI BANTU MEMBACA DATA
# ============================================================

def log(message):
    print(message, flush=True)


def require_file(path, label):
    if path is None or not Path(path).exists():
        raise FileNotFoundError(
            f"Input '{label}' tidak ditemukan: {path}\n"
            "Periksa BASE_DIR dan struktur folder proyek."
        )


def read_gdf(path, label, layer=None, required=True, preserve_fid=False):
    if path is None or not Path(path).exists():
        if required:
            require_file(path, label)
        log(f"[SKIP] {label}: file tidak ditemukan ({path})")
        return None

    try:
        if preserve_fid:
            gdf = pyogrio.read_dataframe(path, layer=layer, fid_as_index=True)
        else:
            gdf = gpd.read_file(path, layer=layer)
    except Exception:
        # Fallback bila layer yang diminta tidak tersedia atau driver berbeda.
        if preserve_fid:
            gdf = pyogrio.read_dataframe(path, fid_as_index=True)
        else:
            gdf = gpd.read_file(path)

    if gdf.crs is None:
        raise ValueError(f"CRS tidak tersedia pada {label}: {path}")

    gdf = gdf.to_crs(TARGET_CRS)
    gdf = gdf[gdf.geometry.notna() & ~gdf.geometry.is_empty].copy()

    log(f"[OK] {label}: {len(gdf):,} fitur | CRS {gdf.crs}")
    return gdf


def find_boundary_file():
    if BOUNDARIES_PATH is not None:
        return Path(BOUNDARIES_PATH)

    likely = [
        BASE_DIR / "Streamlit_Dashboard_BRT_Updated" / "data" / "boundaries.gpkg",
        PRE_DIR / "batas_administrasi_studi.gpkg",
        PRE_DIR / "batas_administrasi.gpkg",
        PRE_DIR / "batas_admin.gpkg",
    ]
    for path in likely:
        if path.exists():
            return path

    # Cari file dengan nama yang mengindikasikan batas administrasi.
    candidates = []
    for p in BASE_DIR.rglob("*.gpkg"):
        name = p.name.lower()
        if ("batas" in name and ("admin" in name or "wilayah" in name)) or "boundary" in name:
            candidates.append(p)

    candidates = sorted(set(candidates))
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        log("[PERLU PILIH] Ditemukan beberapa file batas administrasi:")
        for p in candidates:
            log(f"  - {p}")
        log("Isi BOUNDARIES_PATH secara manual di bagian konfigurasi.")
    else:
        log("[PERINGATAN] File batas administrasi tidak terdeteksi. Peta tetap dapat dibuat tanpa batas administrasi.")
    return None


def first_existing(paths):
    for p in paths:
        if p is not None and Path(p).exists():
            return Path(p)
    return None


def check_columns(gdf, columns, label):
    missing = [c for c in columns if c not in gdf.columns]
    if missing:
        raise KeyError(
            f"Kolom {missing} tidak ditemukan pada {label}. "
            f"Kolom yang tersedia: {list(gdf.columns)}"
        )


# ============================================================
# 5. FUNGSI BANTU PETA
# ============================================================

def combine_bounds(layers, fallback=None):
    valid = [g for g in layers if g is not None and len(g) > 0]
    if not valid:
        if fallback is not None:
            return fallback
        raise ValueError("Tidak ada layer geometri untuk menentukan extent peta.")

    bounds = np.array([g.total_bounds for g in valid])
    xmin = float(np.nanmin(bounds[:, 0]))
    ymin = float(np.nanmin(bounds[:, 1]))
    xmax = float(np.nanmax(bounds[:, 2]))
    ymax = float(np.nanmax(bounds[:, 3]))

    width = xmax - xmin
    height = ymax - ymin
    pad_x = max(width * 0.035, 500)
    pad_y = max(height * 0.035, 500)
    return xmin - pad_x, ymin - pad_y, xmax + pad_x, ymax + pad_y


def add_north_arrow(ax):
    ax.annotate(
        "N",
        xy=(0.955, 0.94),
        xytext=(0.955, 0.84),
        xycoords="axes fraction",
        textcoords="axes fraction",
        ha="center",
        va="center",
        fontsize=10,
        fontweight="bold",
        arrowprops=dict(arrowstyle="-|>", lw=1.4, color="#202833"),
        zorder=30,
    )


def add_scale_bar(ax):
    xmin, xmax = ax.get_xlim()
    ymin, ymax = ax.get_ylim()
    width = xmax - xmin
    height = ymax - ymin

    length = 5000 if width >= 25000 else 2000
    x0 = xmin + width * 0.055
    y0 = ymin + height * 0.065

    ax.plot(
        [x0, x0 + length], [y0, y0],
        color="#202833", linewidth=3,
        solid_capstyle="butt", zorder=30
    )
    ax.plot(
        [x0, x0], [y0 - height * 0.006, y0 + height * 0.006],
        color="#202833", linewidth=1, zorder=30
    )
    ax.plot(
        [x0 + length, x0 + length],
        [y0 - height * 0.006, y0 + height * 0.006],
        color="#202833", linewidth=1, zorder=30
    )
    label = f"{length/1000:g} km" if length >= 1000 else f"{length} m"
    ax.text(
        x0 + length / 2, y0 + height * 0.015, label,
        ha="center", va="bottom", fontsize=8,
        color="#202833", zorder=30
    )


def draw_base(
    ax,
    title,
    subtitle="Trans Jateng BRT Corridor VII | EPSG:32749",
    roads=None,
    boundaries=None,
    route=None,
    extent=None,
    show_scale=True,
):
    ax.set_facecolor("#FBFCFD")

    if boundaries is not None and len(boundaries):
        boundaries.boundary.plot(
            ax=ax, color=COLORS["admin"], linewidth=0.55,
            alpha=0.85, zorder=1
        )

    if roads is not None and len(roads):
        roads.plot(
            ax=ax, color=COLORS["roads"], linewidth=0.22,
            alpha=0.85, zorder=2
        )

    if route is not None and len(route):
        route.plot(
            ax=ax, color=COLORS["route"], linewidth=2.0,
            alpha=0.95, zorder=5
        )

    if extent is not None:
        ax.set_xlim(extent[0], extent[2])
        ax.set_ylim(extent[1], extent[3])

    ax.set_aspect("equal", adjustable="box")
    ax.set_axis_off()
    ax.set_title(title, loc="left", pad=18, fontsize=15, fontweight="bold")
    ax.text(
        0.0, 1.015, subtitle,
        transform=ax.transAxes, ha="left", va="bottom",
        fontsize=8.5, color="#5B6573"
    )

    if show_scale:
        add_scale_bar(ax)
    add_north_arrow(ax)


def save_figure(fig, filename):
    out = OUTPUT_DIR / filename
    fig.savefig(out, dpi=300, bbox_inches="tight", pad_inches=0.16)
    plt.close(fig)
    log(f"[SAVED] {out}")


def legend_handles(items):
    """items: list of (label, color, marker, linestyle)."""
    handles = []
    for label, color, marker, linestyle in items:
        if marker:
            handles.append(Line2D(
                [0], [0], marker=marker, color="none",
                markerfacecolor=color, markeredgecolor=color,
                markersize=7, label=label
            ))
        else:
            handles.append(Line2D(
                [0], [0], color=color, linewidth=2,
                linestyle=linestyle or "-", label=label
            ))
    return handles


def add_map_legend(ax, handles, loc="lower right"):
    ax.legend(
        handles=handles, loc=loc, frameon=True,
        facecolor="white", edgecolor="#D7DCE3",
        framealpha=0.96, fontsize=8
    )


# ============================================================
# 6. BACA DATA UTAMA
# ============================================================

log("\n=== MEMBACA INPUT PENELITIAN ===")

route = read_gdf(PATHS["route"], "BRT route", required=False)
roads = read_gdf(PATHS["roads"], "road network", required=False)
existing = read_gdf(PATHS["existing"], "existing stops", required=False)
candidate = read_gdf(PATHS["candidate"], "candidate locations", required=False)
pool = read_gdf(PATHS["pool"], "combined candidate pool", required=False)
a1 = read_gdf(PATHS["a1"], "A1 selected stops", required=False)
a2 = read_gdf(PATHS["a2"], "A2 selected stops", required=False)

boundary_path = find_boundary_file()
boundaries = read_gdf(
    boundary_path, "administrative boundaries",
    layer=BOUNDARIES_LAYER, required=False
) if boundary_path else None

# Demand mentah dipakai agar FID asli dapat dicocokkan dengan Status_Demand_OD.csv.
demand = read_gdf(
    PATHS["demand"], "demand points",
    required=False, preserve_fid=True
)

# Jika demand mentah tidak ada, coba output demand dari notebook OD.
if demand is None:
    demand_od_path = OD_DIR / "Demand_OD_ID_Unik.gpkg"
    demand = read_gdf(
        demand_od_path, "OD demand points",
        required=False, preserve_fid=True
    )

# ============================================================
# 7. EXTENT PETA KORIDOR
# ============================================================

extent_layers = [boundaries, route, existing, candidate, a1, a2]
if boundaries is not None:
    MAP_EXTENT = combine_bounds([boundaries, route])
else:
    MAP_EXTENT = combine_bounds([route, existing, candidate, a1, a2])

# ============================================================
# 8. FIGURE 4.1 — STUDY AREA
# ============================================================

def make_map_study_area():
    if route is None or existing is None:
        log("[SKIP] Study area map: route atau existing stops belum tersedia.")
        return

    fig, ax = plt.subplots(figsize=(12, 8))
    draw_base(
        ax,
        "Study Area and Trans Jateng BRT Corridor VII",
        roads=roads, boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )
    existing.plot(
        ax=ax, color=COLORS["existing"], markersize=17,
        edgecolor="white", linewidth=0.45, zorder=10
    )

    handles = [
        Line2D([0], [0], color=COLORS["route"], lw=2.5, label="BRT Corridor VII"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["existing"], markeredgecolor="white",
               markersize=7, label="65 Existing Stops"),
        Line2D([0], [0], color=COLORS["roads"], lw=1.5, label="Road Network"),
        Line2D([0], [0], color=COLORS["admin"], lw=1.0, label="Administrative Boundaries"),
    ]
    add_map_legend(ax, handles)
    save_figure(fig, "peta_wilayah_penelitian.png")


# ============================================================
# 9. FIGURE 4.2 — POPULATION-WEIGHTED DEMAND POINTS
# ============================================================

def make_map_demand_points():
    if demand is None:
        log("[SKIP] Demand map: demand GPKG belum tersedia.")
        return

    weight_col = "demand_populasi" if "demand_populasi" in demand.columns else None
    if weight_col is None:
        log("[SKIP] Demand map: kolom 'demand_populasi' tidak ditemukan.")
        return

    weights = pd.to_numeric(demand[weight_col], errors="coerce").fillna(0).clip(lower=0)
    fig, ax = plt.subplots(figsize=(12, 8))
    draw_base(
        ax,
        "Spatial Distribution of Population-Weighted Demand Points",
        subtitle="63,838 demand-point centroids | Total analytical weight: 361,630",
        boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )

    sc = ax.scatter(
        demand.geometry.x,
        demand.geometry.y,
        c=weights,
        s=2.0 + 3.5 * np.sqrt(weights / max(float(weights.max()), 1.0)),
        cmap="viridis",
        alpha=0.72,
        linewidths=0,
        rasterized=True,
        zorder=8,
    )
    cbar = fig.colorbar(sc, ax=ax, fraction=0.025, pad=0.012)
    cbar.set_label("Allocated population weight per demand point", fontsize=8)
    cbar.ax.tick_params(labelsize=7)
    save_figure(fig, "peta_demand_point.png")


# ============================================================
# 10. FIGURE 4.3 — ROAD NETWORK, STOPS, CANDIDATES, AND ZONES
# ============================================================

def make_map_candidate_zones():
    if candidate is None or existing is None or route is None:
        log("[SKIP] Candidate-zone map: candidate, existing, atau route belum tersedia.")
        return

    zone_col = next(
        (c for c in ["zona", "seg_zona_halte", "zona_halte"] if c in candidate.columns),
        None
    )
    if zone_col is None:
        log("[SKIP] Candidate-zone map: field zona tidak ditemukan pada candidate GPKG.")
        return

    fig, ax = plt.subplots(figsize=(13, 8))
    draw_base(
        ax,
        "Road Network, Existing Stops, Candidate Sites, and Spacing Zones",
        roads=roads, boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )

    for zone in sorted(pd.to_numeric(candidate[zone_col], errors="coerce").dropna().unique()):
        part = candidate[pd.to_numeric(candidate[zone_col], errors="coerce") == zone]
        part.plot(
            ax=ax, color=ZONE_COLORS.get(int(zone), "#777777"),
            markersize=7, alpha=0.88, zorder=8
        )

    existing.plot(
        ax=ax, color="#202833", marker="*", markersize=48,
        edgecolor="white", linewidth=0.5, zorder=12
    )

    handles = [
        Line2D([0], [0], color=COLORS["route"], lw=2.5, label="BRT Route"),
        Line2D([0], [0], marker="*", color="none",
               markerfacecolor="#202833", markeredgecolor="white",
               markersize=10, label="Existing Stops (65)"),
    ]
    for zone in sorted(pd.to_numeric(candidate[zone_col], errors="coerce").dropna().unique()):
        handles.append(Line2D(
            [0], [0], marker="o", color="none",
            markerfacecolor=ZONE_COLORS.get(int(zone), "#777777"),
            markersize=6, label=f"Candidate Sites — Zone {int(zone)}"
        ))
    add_map_legend(ax, handles)
    save_figure(fig, "jaringan_kandidat_zona.png")


# ============================================================
# 11. FIGURE 4.4 — EXISTING STOPS
# ============================================================

def make_map_existing_stops():
    if existing is None or route is None:
        log("[SKIP] Existing stops map: route atau existing stops belum tersedia.")
        return

    fig, ax = plt.subplots(figsize=(12, 8))
    draw_base(
        ax,
        "Distribution of 65 Existing Bus Stops",
        roads=roads, boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )
    existing.plot(
        ax=ax, color=COLORS["existing"], markersize=25,
        edgecolor="white", linewidth=0.7, zorder=10
    )
    add_map_legend(ax, [
        Line2D([0], [0], color=COLORS["route"], lw=2.5, label="BRT Route"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["existing"], markeredgecolor="white",
               markersize=8, label="Existing Bus Stops (n=65)")
    ])
    save_figure(fig, "persebaran_halte_eksisting.png")


# ============================================================
# 12. FIGURE 4.5 — QGIS NETWORK SERVICE AREA (OPTIONAL)
# ============================================================

def make_map_service_area():
    service_path = Path(SERVICE_AREA_PATH) if SERVICE_AREA_PATH else None

    if service_path is None or not service_path.exists():
        log(
            "[SKIP] Service-area map: SERVICE_AREA_PATH belum diisi. "
            "Ekspor polygon service area 400 m dari QGIS, lalu isi path di konfigurasi."
        )
        return
    if existing is None or route is None:
        log("[SKIP] Service-area map: existing stops atau route belum tersedia.")
        return

    service = read_gdf(
        service_path, "QGIS network service-area polygons",
        layer=SERVICE_AREA_LAYER, required=True
    )

    fig, ax = plt.subplots(figsize=(12, 8))
    draw_base(
        ax,
        "400 m Network-Based Service Areas of Existing Stops",
        subtitle="QGIS network service-area polygons | Existing configuration",
        roads=roads, boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )

    service.plot(
        ax=ax, color="#6BAED6", edgecolor="#3182BD",
        linewidth=0.25, alpha=0.34, zorder=6
    )
    existing.plot(
        ax=ax, color=COLORS["existing"], markersize=16,
        edgecolor="white", linewidth=0.5, zorder=12
    )

    add_map_legend(ax, [
        Patch(facecolor="#6BAED6", edgecolor="#3182BD",
              alpha=0.45, label="400 m QGIS Network Service Area"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["existing"], markeredgecolor="white",
               markersize=7, label="Existing Stops"),
        Line2D([0], [0], color=COLORS["route"], lw=2.5, label="BRT Route")
    ])
    save_figure(fig, "service_area_existing_qgis.png")


# ============================================================
# 13. FIGURE 4.6 — SERVED / UNSERVED DEMAND
# ============================================================

def make_map_demand_status():
    if demand is None:
        log("[SKIP] Demand-status map: demand GPKG belum tersedia.")
        return
    if not PATHS["status_demand"].exists():
        log("[SKIP] Demand-status map: Status_Demand_OD.csv belum tersedia.")
        return

    status = pd.read_csv(PATHS["status_demand"])
    check_columns(status, ["fid_asli", "terlayani_existing"], "Status_Demand_OD.csv")

    d = demand.copy()
    d["fid_asli"] = d.index.astype("int64")
    d = d.merge(
        status[["fid_asli", "terlayani_existing"]],
        on="fid_asli", how="left", validate="one_to_one"
    )
    d["terlayani_existing"] = d["terlayani_existing"].fillna(False).astype(bool)

    fig, ax = plt.subplots(figsize=(12, 8))
    draw_base(
        ax,
        "Served and Unserved Demand Points — Existing Configuration",
        subtitle="Direct Python network OD classification | Walking threshold: 400 m",
        boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )

    unserved = d[~d["terlayani_existing"]]
    served = d[d["terlayani_existing"]]

    ax.scatter(
        unserved.geometry.x, unserved.geometry.y,
        s=1.3, color=COLORS["unserved"], alpha=0.42,
        linewidths=0, rasterized=True, zorder=7
    )
    ax.scatter(
        served.geometry.x, served.geometry.y,
        s=2.0, color=COLORS["served"], alpha=0.82,
        linewidths=0, rasterized=True, zorder=9
    )

    add_map_legend(ax, [
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["served"], markersize=7,
               label=f"Served ({len(served):,})"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["unserved"], markersize=7,
               label=f"Unserved ({len(unserved):,})"),
        Line2D([0], [0], color=COLORS["route"], lw=2.5, label="BRT Route")
    ])
    save_figure(fig, "status_demand_existing.png")


# ============================================================
# 14. FIGURE 4.7 — PUBLIC FACILITY ACCESSIBILITY
# ============================================================

def read_facility_scenario(scenario):
    key = {
        "Existing": "fac_existing",
        "A1": "fac_a1",
        "A2": "fac_a2",
    }[scenario]
    path = PATHS[key]

    if path.exists():
        return read_gdf(path, f"{scenario} facility status", required=True)

    if DASHBOARD_FACILITY_GPKG.exists():
        gdf = read_gdf(
            DASHBOARD_FACILITY_GPKG,
            "dashboard facility accessibility",
            required=True
        )
        if "scenario" in gdf.columns:
            return gdf[gdf["scenario"].astype(str).str.lower() == scenario.lower()].copy()

    return None


def make_map_facility_accessibility():
    data = {s: read_facility_scenario(s) for s in ["Existing", "A1", "A2"]}
    if not any(v is not None and len(v) for v in data.values()):
        log("[SKIP] Facility map: GeoPackage status fasilitas belum tersedia.")
        return

    fig, axes = plt.subplots(1, 3, figsize=(18, 7))
    for ax, scenario in zip(axes, ["Existing", "A1", "A2"]):
        gdf = data[scenario]
        draw_base(
            ax,
            f"{scenario} Configuration",
            subtitle="Public-facility access | Network distance ≤ 400 m",
            boundaries=boundaries, route=route,
            extent=MAP_EXTENT, show_scale=False
        )
        if gdf is None or len(gdf) == 0:
            ax.text(0.5, 0.5, "Facility layer unavailable",
                    transform=ax.transAxes, ha="center", va="center")
            continue

        status_col = "served_400m" if "served_400m" in gdf.columns else None
        if status_col is None:
            log(f"[SKIP PANEL] Kolom served_400m tidak ada pada fasilitas {scenario}.")
            continue

        unserved = gdf[~gdf[status_col].fillna(False).astype(bool)]
        served = gdf[gdf[status_col].fillna(False).astype(bool)]

        if len(unserved):
            unserved.plot(
                ax=ax, color="#B9C0CA", markersize=13,
                edgecolor="white", linewidth=0.35, zorder=8
            )
        if len(served):
            served.plot(
                ax=ax, color=COLORS["served"], markersize=18,
                edgecolor="white", linewidth=0.45, zorder=10
            )

    handles = [
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["served"], markeredgecolor="white",
               markersize=7, label="Accessible within 400 m"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor="#B9C0CA", markeredgecolor="white",
               markersize=7, label="Not accessible within 400 m"),
    ]
    fig.legend(handles=handles, loc="lower center", ncol=2, frameon=True)
    fig.suptitle(
        "Public-Facility Accessibility across Stop Configurations",
        x=0.08, y=0.99, ha="left", fontsize=16, fontweight="bold"
    )
    fig.subplots_adjust(top=0.88, bottom=0.12, wspace=0.06)
    save_figure(fig, "aksesibilitas_fasilitas.png")


# ============================================================
# 15. FIGURE 4.8 — A1 LOCAL RELOCATION
# ============================================================

def make_map_a1():
    if existing is None or a1 is None or route is None:
        log("[SKIP] A1 map: existing, A1 selected stops, atau route belum tersedia.")
        return

    fig, ax = plt.subplots(figsize=(13, 8))
    draw_base(
        ax,
        "Local Stop Relocation under Scenario A1",
        subtitle="65 selected stops | Maximum local relocation: 200 m along the corridor",
        roads=roads, boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )

    # Existing stop locations.
    existing.plot(
        ax=ax, color="#9AA3AF", markersize=18,
        edgecolor="white", linewidth=0.45, zorder=8
    )

    # Connect old stop to its selected A1 location using the explicit assignment CSV.
    if PATHS["a1_moves"].exists() and "id_halte" in existing.columns and "candidate_id" in a1.columns:
        moves = pd.read_csv(PATHS["a1_moves"], dtype=str)
        if {"id_halte", "lokasi_baru"}.issubset(moves.columns):
            old_lookup = existing.set_index(existing["id_halte"].astype(str)).geometry.to_dict()
            new_lookup = a1.set_index(a1["candidate_id"].astype(str)).geometry.to_dict()
            line_geoms = []
            for _, row in moves.iterrows():
                old_id = str(row["id_halte"])
                new_id = str(row["lokasi_baru"])
                if old_id in old_lookup and new_id in new_lookup and old_id != new_id:
                    line_geoms.append(LineString([old_lookup[old_id], new_lookup[new_id]]))
            if line_geoms:
                movement = gpd.GeoDataFrame(
                    geometry=line_geoms, crs=TARGET_CRS
                )
                movement.plot(
                    ax=ax, color=COLORS["movement"], linewidth=0.7,
                    alpha=0.55, zorder=9
                )

    if "tipe" in a1.columns:
        retained = a1[a1["tipe"].astype(str).str.upper() == "EKSISTING"]
        moved = a1[a1["tipe"].astype(str).str.upper() == "KANDIDAT"]
    else:
        retained = a1.iloc[0:0]
        moved = a1

    if len(moved):
        moved.plot(
            ax=ax, color=COLORS["a1"], marker="s", markersize=24,
            edgecolor="white", linewidth=0.5, zorder=12
        )
    if len(retained):
        retained.plot(
            ax=ax, color=COLORS["retained"], marker="o", markersize=30,
            edgecolor="white", linewidth=0.5, zorder=13
        )

    add_map_legend(ax, [
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor="#9AA3AF", markeredgecolor="white",
               markersize=7, label="Original Existing Stop"),
        Line2D([0], [0], color=COLORS["movement"], lw=1.2,
               label="Relocation Link"),
        Line2D([0], [0], marker="s", color="none",
               markerfacecolor=COLORS["a1"], markeredgecolor="white",
               markersize=7, label="New A1 Location"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["retained"], markeredgecolor="white",
               markersize=7, label="Existing Stop Retained"),
    ])
    save_figure(fig, "peta_hasil_a1.png")


# ============================================================
# 16. FIGURE 4.9 — A2 CORRIDOR-WIDE REDISTRIBUTION
# ============================================================

def make_map_a2():
    if existing is None or a2 is None or route is None:
        log("[SKIP] A2 map: existing, A2 selected stops, atau route belum tersedia.")
        return

    fig, ax = plt.subplots(figsize=(13, 8))
    draw_base(
        ax,
        "Corridor-Wide Stop Redistribution under Scenario A2",
        subtitle="65 selected locations from the combined pool of 455 alternatives",
        roads=roads, boundaries=boundaries, route=route,
        extent=MAP_EXTENT
    )

    existing.plot(
        ax=ax, color="#AAB2BD", markersize=17,
        edgecolor="white", linewidth=0.4, zorder=8
    )

    if "tipe" in a2.columns:
        retained = a2[a2["tipe"].astype(str).str.upper() == "EKSISTING"]
        new_sites = a2[a2["tipe"].astype(str).str.upper() == "KANDIDAT"]
    else:
        retained = a2.iloc[0:0]
        new_sites = a2

    if len(new_sites):
        new_sites.plot(
            ax=ax, color=COLORS["a2"], marker="^", markersize=26,
            edgecolor="white", linewidth=0.5, zorder=12
        )
    if len(retained):
        retained.plot(
            ax=ax, color=COLORS["retained"], marker="o", markersize=30,
            edgecolor="white", linewidth=0.5, zorder=13
        )

    add_map_legend(ax, [
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor="#AAB2BD", markeredgecolor="white",
               markersize=7, label="Original Existing Stops"),
        Line2D([0], [0], marker="^", color="none",
               markerfacecolor=COLORS["a2"], markeredgecolor="white",
               markersize=8, label="New A2 Candidate Locations"),
        Line2D([0], [0], marker="o", color="none",
               markerfacecolor=COLORS["retained"], markeredgecolor="white",
               markersize=7, label="Existing Stops Retained"),
    ])
    save_figure(fig, "peta_hasil_a2.png")


# ============================================================
# 17. FIGURE 4.10 — COMPARISON EXISTING / A1 / A2
# ============================================================

def make_map_comparison():
    if any(g is None for g in [existing, a1, a2, route]):
        log("[SKIP] Comparison map: route, existing, A1, atau A2 belum tersedia.")
        return

    fig, axes = plt.subplots(1, 3, figsize=(18, 7))
    layers = [
        ("Existing", existing, COLORS["existing"], "o"),
        ("A1 — Local Relocation", a1, COLORS["a1"], "s"),
        ("A2 — Corridor Redistribution", a2, COLORS["a2"], "^"),
    ]

    for ax, (label, stops, color, marker) in zip(axes, layers):
        draw_base(
            ax,
            label,
            subtitle="65 stops | Shared corridor extent and scale",
            boundaries=boundaries, route=route,
            extent=MAP_EXTENT, show_scale=False
        )
        stops.plot(
            ax=ax, color=color, marker=marker, markersize=22,
            edgecolor="white", linewidth=0.45, zorder=12
        )

    fig.suptitle(
        "Spatial Comparison of Existing, A1, and A2 Stop Configurations",
        x=0.08, y=0.99, ha="left", fontsize=16, fontweight="bold"
    )
    fig.legend(
        handles=[
            Line2D([0], [0], color=COLORS["route"], lw=2.5, label="BRT Route"),
            Line2D([0], [0], marker="o", color="none",
                   markerfacecolor=COLORS["existing"], markeredgecolor="white",
                   markersize=7, label="Existing"),
            Line2D([0], [0], marker="s", color="none",
                   markerfacecolor=COLORS["a1"], markeredgecolor="white",
                   markersize=7, label="A1"),
            Line2D([0], [0], marker="^", color="none",
                   markerfacecolor=COLORS["a2"], markeredgecolor="white",
                   markersize=7, label="A2"),
        ],
        loc="lower center", ncol=4, frameon=True
    )
    fig.subplots_adjust(top=0.88, bottom=0.14, wspace=0.06)
    save_figure(fig, "perbandingan_peta_a1_a2.png")


# ============================================================
# 18. FIGURE 4.11 — LAMBDA SENSITIVITY
# ============================================================

def make_lambda_sensitivity():
    path = PATHS["sensitivity"]
    if not path.exists():
        log(f"[SKIP] Sensitivity chart: file tidak ditemukan ({path})")
        return

    df = pd.read_csv(path)
    required = {"lambda", "scenario", "coverage_pct", "spacing_deviation_total_m"}
    missing = required - set(df.columns)
    if missing:
        raise KeyError(
            f"Kolom sensitivitas tidak lengkap: {missing}. "
            f"Kolom tersedia: {list(df.columns)}"
        )

    df["lambda"] = pd.to_numeric(df["lambda"], errors="coerce")
    df["coverage_pct"] = pd.to_numeric(df["coverage_pct"], errors="coerce")
    df["spacing_deviation_total_m"] = pd.to_numeric(
        df["spacing_deviation_total_m"], errors="coerce"
    )
    df = df.dropna(subset=["lambda", "coverage_pct", "spacing_deviation_total_m"])

    fig, axes = plt.subplots(1, 2, figsize=(12, 5.4))

    for scenario, color, marker in [
        ("A1", COLORS["a1"], "o"),
        ("A2", COLORS["a2"], "s"),
    ]:
        part = df[df["scenario"].astype(str).str.upper() == scenario].sort_values("lambda")
        if part.empty:
            continue

        axes[0].plot(
            part["lambda"], part["coverage_pct"],
            color=color, marker=marker, linewidth=2,
            markersize=7, label=scenario
        )
        axes[1].plot(
            part["lambda"], part["spacing_deviation_total_m"],
            color=color, marker=marker, linewidth=2,
            markersize=7, label=scenario
        )

    axes[0].set_xscale("log")
    axes[1].set_xscale("log")
    axes[0].set_title("Population-Weighted Coverage")
    axes[0].set_xlabel("Penalty weight (λ)")
    axes[0].set_ylabel("Coverage (%)")
    axes[0].grid(True, alpha=0.22)
    axes[0].legend(frameon=True)

    axes[1].set_title("Total Inter-Stop Spacing Deviation")
    axes[1].set_xlabel("Penalty weight (λ)")
    axes[1].set_ylabel("Total deviation (m)")
    axes[1].grid(True, alpha=0.22)
    axes[1].legend(frameon=True)

    fig.suptitle(
        "Sensitivity of Coverage and Spacing Deviation to Penalty Weight",
        x=0.08, y=1.02, ha="left", fontsize=15, fontweight="bold"
    )
    fig.tight_layout()
    save_figure(fig, "grafik_sensitivitas_lambda.png")


# ============================================================
# 19. JALANKAN SEMUA PEMBUATAN GAMBAR
# ============================================================

def main():
    log("\n=== GENERATING BAB IV FIGURES ===")
    log(f"Output directory: {OUTPUT_DIR}")

    tasks = [
        ("Figure 4.1 — Study area", make_map_study_area),
        ("Figure 4.2 — Demand points", make_map_demand_points),
        ("Figure 4.3 — Candidate sites and zones", make_map_candidate_zones),
        ("Figure 4.4 — Existing stops", make_map_existing_stops),
        ("Figure 4.5 — QGIS service area", make_map_service_area),
        ("Figure 4.6 — Demand status", make_map_demand_status),
        ("Figure 4.7 — Facility accessibility", make_map_facility_accessibility),
        ("Figure 4.8 — A1", make_map_a1),
        ("Figure 4.9 — A2", make_map_a2),
        ("Figure 4.10 — Spatial comparison", make_map_comparison),
        ("Figure 4.11 — Lambda sensitivity", make_lambda_sensitivity),
    ]

    for label, func in tasks:
        log(f"\n--- {label} ---")
        try:
            func()
        except Exception as exc:
            log(f"[ERROR] {label}: {type(exc).__name__}: {exc}")

    log("\n=== FINISHED ===")
    generated = sorted(OUTPUT_DIR.glob("*.png"))
    log(f"PNG berhasil dibuat: {len(generated)}")
    for p in generated:
        log(f"  - {p.name}")

    log("\nJika ada peta yang berstatus SKIP:")
    log("1. Periksa BASE_DIR dan nama file input.")
    log("2. Isi BOUNDARIES_PATH jika batas administrasi tidak terdeteksi.")
    log("3. Isi SERVICE_AREA_PATH dengan polygon service area QGIS yang benar.")
    log("4. Pastikan notebook OD, MCLP, dan audit fasilitas sudah menghasilkan output CSV/GPKG.")


if __name__ == "__main__":
    main()
