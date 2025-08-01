from interfaz import mostrar_inicio
mostrar_inicio()

import streamlit as st
import pandas as pd
import plotly.express as px
from google.oauth2.service_account import Credentials
import gspread
from datetime import datetime

# Configuración inicial
st.set_page_config(page_title="Monitor de Bases",
                   layout="wide",
                   page_icon="📊")
st.title("📊 Monitor de Progreso de Bases")

# 1. Conexión a Google Sheets
@st.cache_resource
def get_worksheet():
    SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
    CREDS = Credentials.from_service_account_info(
        st.secrets["gcp_service_account"], scopes=SCOPES)
    CLIENT = gspread.authorize(CREDS)
    SHEET_ID = "1QRhNvgQLDBE8bufsU5kqalwPqZm31ilI1C9bOj6f8QI"
    return CLIENT.open_by_key(SHEET_ID).worksheet("TOTAL")

worksheet = get_worksheet()

# 2. Carga de datos con caché
@st.cache_data(ttl=600)
def load_data(_worksheet):
    df = pd.DataFrame(_worksheet.get_all_records())

    # a) Parsear fecha: día/mes/año
    df["Fecha"] = pd.to_datetime(
        df["Fecha"],
        errors="coerce",
        dayfirst=True
    )

    # b) Mantener filas aunque Fecha sea NaT; solo limpiamos Base vacía
    df = df[df["Base"].notna() & (df["Base"].str.strip() != "")]

    # c) Estadísticas por base
    base_stats = (
        df.groupby("Base")
          .agg(
              Total=("Cuenta", "count"),
              Gestionados=("Gestion", lambda x: x.ne("").sum()),
              Aceptas=("Gestion", lambda x: (x == "Acepta").sum())
          )
          .reset_index()
    )

    return df, base_stats

df, base_stats = load_data(worksheet)

# 3. Filtros en sidebar
st.sidebar.header("Filtros")
all_bases = ["TODAS"] + sorted(df["Base"].unique())
selected_base = st.sidebar.selectbox("Seleccione Base", all_bases)

st.sidebar.markdown("### Fecha")
filtrar_hoy = st.sidebar.checkbox("📅 Filtrar solo por HOY")

if filtrar_hoy:
    today = datetime.today().date()
    date_range = [today, today]
else:
    min_date = df["Fecha"].dropna().min()
    max_date = df["Fecha"].dropna().max()
    if pd.isna(min_date):
        min_date = max_date = datetime.today()
    date_range = st.sidebar.date_input(
        "Rango de Fechas",
        value=[min_date, max_date],
        min_value=min_date,
        max_value=max_date
    )

# 4. Filtro por base
filtered_df = df if selected_base == "TODAS" else df[df["Base"] == selected_base]

# 5. Separamos gestionados / no gestionados
gestionados = filtered_df[filtered_df["Gestion"].notna()].copy()
gestionados = gestionados[
    (gestionados["Fecha"] >= pd.to_datetime(date_range[0])) &
    (gestionados["Fecha"] <= pd.to_datetime(date_range[1]))
]

no_gestion = filtered_df[filtered_df["Gestion"].isna()].copy()
filtered_df = pd.concat([gestionados, no_gestion])

# 6. Métricas principales
st.header("Progreso General")

if selected_base != "TODAS":
    base_df = df[df["Base"] == selected_base]
    base_total = base_df.shape[0]

    base_gestion = base_df[base_df["Gestion"].notna()]
    base_gestion = base_gestion[
        (base_gestion["Fecha"] >= pd.to_datetime(date_range[0])) &
        (base_gestion["Fecha"] <= pd.to_datetime(date_range[1]))
    ]

    gestionados_cnt = base_gestion.shape[0]
    aceptas_cnt = base_gestion[base_gestion["Gestion"] == "Acepta"].shape[0]
    activos_cnt = base_gestion[base_gestion["Gestion"] == "Activo"].shape[0]

    sin_gestion_cnt = base_total - gestionados_cnt
    pct_gestion = gestionados_cnt / base_total if base_total else 0
    pct_acepta = aceptas_cnt / gestionados_cnt if gestionados_cnt else 0
    pct_activo = activos_cnt / aceptas_cnt if aceptas_cnt else 0

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Total Base", base_total)
    c2.metric("Contactados", gestionados_cnt, f"{pct_gestion:.1%}")
    c3.metric("Aceptas", aceptas_cnt, f"{pct_acepta:.1%}")
    c4.metric("Activos", activos_cnt, f"{pct_activo:.1%}")
    c5.metric("Restantes",sin_gestion_cnt)

    st.progress(pct_gestion)
    st.caption(f"Progreso general: {pct_gestion:.1%}")
else:
    st.warning("Seleccione una base específica para ver métricas detalladas")

# 7. Gráfico de Gestión → Razón
st.header("Análisis por Gestión")

if not filtered_df.empty:
    gestion_counts = (
        filtered_df.groupby(["Gestion", "Razon"])
                   .size()
                   .reset_index(name="Count")
    )

    fig = px.treemap(
        gestion_counts,
        path=["Gestion", "Razon"],
        values="Count",
        color="Gestion",
        hover_data=["Count"]
    )
    st.plotly_chart(fig, use_container_width=True)

    with st.expander("📋 Ver Datos Detallados"):
        df_detalle = filtered_df.copy()
        df_detalle["Activo"] = df_detalle["Gestion"] == "Activo"
        st.dataframe(
            df_detalle[["Base", "SUSCRIPTOR", "Cuenta",
                        "Agente", "Fecha", "Gestion", "Razon", "Activo"]]
        )
else:
    st.warning("No hay datos con los filtros seleccionados")

# 8. Resumen por agente
if selected_base != "TODAS" and not filtered_df.empty:
    st.header("Desempeño por Agente")

    agente_stats = (
        filtered_df.groupby("Agente")
                   .agg(
                       Total=("Cuenta", "count"),
                       Aceptas=("Gestion", lambda x: (x == "Acepta").sum()),
                       Tasa=("Gestion", lambda x: (x == "Acepta").mean())
                   )
                   .sort_values("Tasa", ascending=False)
    )

    st.dataframe(agente_stats.style.format({"Tasa": "{:.1%}"}))
