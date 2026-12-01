# NAS-200 – Motore MRP e dashboard (Project Work PW 27)

Pianificazione dei fabbisogni di materiali (MRP) di un NAS desktop a 4 baie: distinta base a 4 livelli (15 articoli),
motore di calcolo in Python (regole FOQ, POQ, L4L) e dashboard interattiva Streamlit.

## Struttura
- `data/` – `articoli.json` (archivio articoli) e `distinta_base.json` (distinta base)
- `src/mrp_engine.py` – motore MRP
- `src/dashboard.py` – dashboard Streamlit (file principale)
- `src/confronto_scenari.py`, `src/genera_tabelle.py` – confronto scenari ed esportazione
- `src/test_mrp.py` – test automatici

## Avvio in locale
```
pip install -r requirements.txt
cd src
python -m streamlit run dashboard.py
```

## Pubblicazione online (Streamlit Community Cloud, gratuito)
`https://nas200mrp.streamlit.app/`
