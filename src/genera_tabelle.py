"""Genera le tabelle MRP complete (baseline) e il confronto scenari,
esportandole in CSV/Excel per l'inclusione nel rapporto."""

import pandas as pd
from mrp_engine import carica_dati, esegui_mrp, estrai_piano_ordini, ORIZZONTE, DATA_DIR, OUTPUT_DIR
from confronto_scenari import calcola_kpi

OUTPUT_DIR.mkdir(exist_ok=True)
articoli, bom_list = carica_dati(DATA_DIR / "articoli.json", DATA_DIR / "distinta_base.json")

# --- Baseline: tabelle MRP complete per ogni articolo ---
risultati, llc = esegui_mrp(articoli, bom_list)
settimane = list(range(1, ORIZZONTE + 1))

with pd.ExcelWriter(OUTPUT_DIR / "tabelle_mrp_baseline.xlsx", engine="openpyxl") as writer:
    for cod, record in risultati.items():
        df = pd.DataFrame({
            "Fabbisogno lordo": record["fabbisogno_lordo"],
            "Arrivi programmati": record["arrivi_programmati"],
            "Fabbisogno netto": record["fabbisogno_netto"],
            "Arrivi pianificati": record["arrivi_pianificati"],
            "Scorta disp. prevista": record["scorta_disponibile_prevista"],
        }).T
        df.columns = [f"Sett.{t}" for t in settimane]
        df.to_excel(writer, sheet_name=cod)

piano = estrai_piano_ordini(risultati, articoli, bom_list)
df_piano = pd.DataFrame(piano)
df_piano.to_csv(OUTPUT_DIR / "piano_ordini_baseline.csv", index=False)
df_piano.to_excel(OUTPUT_DIR / "piano_ordini_baseline.xlsx", index=False)

print(f"Tabelle MRP salvate: {len(risultati)} articoli")
print(f"Piano ordini: {len(piano)} ordini pianificati")
print(df_piano.to_string(index=False))
