"""Test di correttezza del motore MRP (eseguire con: python test_mrp.py)."""
from mrp_engine import carica_dati, esegui_mrp, estrai_piano_ordini, calcola_llc, DATA_DIR, ORIZZONTE

articoli, bom = carica_dati(DATA_DIR / "articoli.json", DATA_DIR / "distinta_base.json")


def test_llc():
    llc = calcola_llc(articoli, bom)
    assert llc["NAS-200"] == 0
    assert llc["CAVI-SATA"] == 2          # comune a MOD-LOGICO e GRP-CHASSIS (livello 1)
    assert llc["CPU-ARM"] == 3


def test_bilancio_e_scorta_sicurezza():
    for override in (None, "L4L", "POQ"):
        risultati, _ = esegui_mrp(articoli, bom, override_regola=override)
        for cod, r in risultati.items():
            scorta = articoli[cod]["giacenza_iniziale"]
            for t in range(1, ORIZZONTE + 1):
                scorta += r["arrivi_programmati"][t] + r["arrivi_pianificati"][t] - r["fabbisogno_lordo"][t]
                assert abs(scorta - r["scorta_disponibile_prevista"][t]) < 1e-9
                assert scorta >= articoli[cod]["scorta_sicurezza"] - 1e-9


def test_foq_multipli_del_lotto():
    risultati, _ = esegui_mrp(articoli, bom)
    for cod, a in articoli.items():
        if a["regola_lotto"] == "FOQ":
            for q in risultati[cod]["arrivi_pianificati"].values():
                assert q % a["lotto_foq"] == 0


def test_calcolo_manuale_nas200():
    risultati, _ = esegui_mrp(articoli, bom)
    assert [risultati["NAS-200"]["arrivi_pianificati"][t] for t in range(1, 9)] == [0, 180, 0, 0, 180, 0, 0, 180]
    # il fabbisogno lordo di CAVI-SATA = 4 x MOD-LOGICO + 2 x GRP-CHASSIS (ordini in sett. 3 e 6)
    assert risultati["CAVI-SATA"]["fabbisogno_lordo"][3] == 4 * 170 + 2 * 160


def test_coerenza_scenari():
    qta = {}
    for ov in ("L4L", "POQ"):
        r, _ = esegui_mrp(articoli, bom, override_regola=ov)
        qta[ov] = sum(o["quantita"] for o in estrai_piano_ordini(r, articoli, bom))
    assert qta["L4L"] == qta["POQ"]       # entrambe coprono esattamente il fabbisogno netto


if __name__ == "__main__":
    for nome, f in list(globals().items()):
        if nome.startswith("test_"):
            f(); print("OK", nome)
