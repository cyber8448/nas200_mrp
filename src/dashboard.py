"""
Dashboard interattiva MRP — NAS desktop SOHO a 4 baie NAS-200
================================================================
Avvio: streamlit run dashboard.py
Sezioni: distinta base e archivio articoli, record MRP per articolo,
piano ordini pianificati, grafico scorta disponibile prevista,
indicatori di sintesi, esportazione CSV/Excel.
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
from io import BytesIO

from mrp_engine import carica_dati, esegui_mrp, estrai_piano_ordini, ORIZZONTE, DATA_DIR

st.set_page_config(page_title="Dashboard MRP - NAS-200", layout="wide")

st.title("📋 Dashboard MRP — NAS desktop SOHO a 4 baie NAS-200")
st.caption("Pianificazione dei fabbisogni di materiali su un orizzonte di 8 settimane")

# --- Caricamento dati (con possibilità di caricare file alternativi) ---
with st.sidebar:
    st.header("⚙️ Dati di input")
    file_articoli = st.file_uploader("Archivio articoli (JSON)", type="json", key="articoli")
    file_bom = st.file_uploader("Distinta base (JSON)", type="json", key="bom")
    st.divider()
    regola_forzata = st.selectbox(
        "Regola di lottizzazione da applicare",
        ["Regole originali (baseline)", "Forza L4L su tutti", "Forza FOQ su tutti", "Forza POQ su tutti"],
    )

percorso_articoli = file_articoli if file_articoli is not None else DATA_DIR / "articoli.json"
percorso_bom = file_bom if file_bom is not None else DATA_DIR / "distinta_base.json"

articoli, bom_list = carica_dati(percorso_articoli, percorso_bom)

override_map = {
    "Regole originali (baseline)": None,
    "Forza L4L su tutti": "L4L",
    "Forza FOQ su tutti": "FOQ",
    "Forza POQ su tutti": "POQ",
}
override = override_map[regola_forzata]

risultati, llc = esegui_mrp(articoli, bom_list, override_regola=override)
piano = estrai_piano_ordini(risultati, articoli, bom_list)

# ---------------------------------------------------------------
# Sezione 1: Distinta base e archivio articoli
# ---------------------------------------------------------------
st.header("1️⃣ Distinta base e archivio articoli")

col1, col2 = st.columns([1, 1])

with col1:
    st.subheader("Archivio articoli")
    righe_articoli = []
    for cod, art in articoli.items():
        righe_articoli.append({
            "Codice": cod,
            "Nome": art["nome"],
            "Livello": art["livello"],
            "Tipo": art["tipo"],
            "Lead time (sett.)": art["lead_time"],
            "Regola lotto": art["regola_lotto"],
            "Lotto FOQ / P (POQ)": str(art.get("lotto_foq") or art.get("periodo_poq") or "-"),
            "Giacenza iniziale": art["giacenza_iniziale"],
            "Scorta sicurezza": art["scorta_sicurezza"],
        })
    df_articoli = pd.DataFrame(righe_articoli)
    st.dataframe(df_articoli, width="stretch", hide_index=True)

with col2:
    st.subheader("Distinta base (padre → figlio, coefficiente)")
    df_bom = pd.DataFrame(bom_list).rename(
        columns={"padre": "Padre", "figlio": "Figlio", "coefficiente": "Coefficiente"}
    )
    st.dataframe(df_bom, width="stretch", hide_index=True)

# ---------------------------------------------------------------
# Sezione 2: Record MRP per articolo
# ---------------------------------------------------------------
st.header("2️⃣ Record MRP per articolo")

articolo_selezionato = st.selectbox(
    "Seleziona un articolo",
    options=list(articoli.keys()),
    format_func=lambda c: f"{c} — {articoli[c]['nome']}",
)

record = risultati[articolo_selezionato]
settimane = list(range(1, ORIZZONTE + 1))

df_record = pd.DataFrame({
    "Settimana": settimane,
    "Fabbisogno lordo": [record["fabbisogno_lordo"][t] for t in settimane],
    "Arrivi programmati": [record["arrivi_programmati"][t] for t in settimane],
    "Fabbisogno netto": [record["fabbisogno_netto"][t] for t in settimane],
    "Arrivi pianificati": [record["arrivi_pianificati"][t] for t in settimane],
    "Scorta disponibile prevista": [record["scorta_disponibile_prevista"][t] for t in settimane],
}).set_index("Settimana")

st.dataframe(df_record.T, width="stretch")

if record["ordini_da_sollecitare"]:
    st.warning(
        f"⚠️ {len(record['ordini_da_sollecitare'])} ordine/i per questo articolo dovrebbero "
        f"essere già emessi (settimana di emissione teorica precedente all'inizio dell'orizzonte)."
    )

# ---------------------------------------------------------------
# Sezione 3: Piano degli ordini pianificati
# ---------------------------------------------------------------
st.header("3️⃣ Piano degli ordini pianificati")

df_piano = pd.DataFrame(piano)
if not df_piano.empty:
    df_piano_vis = df_piano.rename(columns={
        "articolo": "Codice", "nome": "Nome", "quantita": "Quantità",
        "settimana_emissione": "Sett. emissione", "settimana_arrivo": "Sett. arrivo",
        "provenienza": "Provenienza",
    })
    st.dataframe(df_piano_vis, width="stretch", hide_index=True)
else:
    st.info("Nessun ordine pianificato nell'orizzonte.")

# ---------------------------------------------------------------
# Sezione 4: Grafico scorta disponibile prevista
# ---------------------------------------------------------------
st.header("4️⃣ Scorta disponibile prevista per articolo")

articoli_multi = st.multiselect(
    "Confronta articoli",
    options=list(articoli.keys()),
    default=[articolo_selezionato],
    format_func=lambda c: f"{c} — {articoli[c]['nome']}",
)

fig = go.Figure()
for cod in articoli_multi:
    rec = risultati[cod]
    fig.add_trace(go.Scatter(
        x=settimane,
        y=[rec["scorta_disponibile_prevista"][t] for t in settimane],
        mode="lines+markers",
        name=f"{cod} — {articoli[cod]['nome']}",
    ))
    fig.add_hline(y=articoli[cod]["scorta_sicurezza"], line_dash="dot",
                  annotation_text=f"SS {cod}", opacity=0.3)

fig.update_layout(xaxis_title="Settimana", yaxis_title="Scorta disponibile prevista",
                   legend=dict(orientation="h", yanchor="bottom", y=1.02))
st.plotly_chart(fig, width="stretch")

# ---------------------------------------------------------------
# Sezione 5: Indicatori di sintesi
# ---------------------------------------------------------------
st.header("5️⃣ Indicatori di sintesi")

numero_ordini = len(piano)
quantita_totale = sum(o["quantita"] for o in piano) if piano else 0
scorte_medie = [sum(r["scorta_disponibile_prevista"].values()) / ORIZZONTE for r in risultati.values()]
scorta_media = sum(scorte_medie) / len(scorte_medie)
n_sollecitare = sum(len(r["ordini_da_sollecitare"]) for r in risultati.values())

c1, c2, c3, c4 = st.columns(4)
c1.metric("Numero ordini pianificati", numero_ordini)
c2.metric("Quantità totale ordinata", f"{quantita_totale:,.0f}")
c3.metric("Scorta media prevista (tutti gli articoli)", f"{scorta_media:,.1f}")
c4.metric("Ordini da sollecitare", n_sollecitare, delta_color="inverse")

# ---------------------------------------------------------------
# Sezione 6: Esportazione
# ---------------------------------------------------------------
st.header("6️⃣ Esportazione piano ordini")

col_a, col_b = st.columns(2)
with col_a:
    csv_bytes = df_piano.to_csv(index=False).encode("utf-8")
    st.download_button("⬇️ Scarica piano ordini (CSV)", csv_bytes,
                        file_name="piano_ordini.csv", mime="text/csv")
with col_b:
    buffer = BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        df_piano.to_excel(writer, index=False, sheet_name="Piano ordini")
        df_articoli.to_excel(writer, index=False, sheet_name="Archivio articoli")
    st.download_button("⬇️ Scarica piano ordini (Excel)", buffer.getvalue(),
                        file_name="piano_ordini.xlsx",
                        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
