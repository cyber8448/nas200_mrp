"""
Confronto tra scenari di lottizzazione
========================================
Riesegue l'esplosione MRP con:
  1) le regole originali di ciascun articolo (baseline),
  2) la regola L4L forzata su tutti gli articoli,
  3) la regola POQ forzata su tutti gli articoli,
confrontando l'effetto sulla scorta media prevista e sul numero di
ordini pianificati emessi.
"""

from mrp_engine import carica_dati, esegui_mrp, estrai_piano_ordini, ORIZZONTE, DATA_DIR


def calcola_kpi(risultati, piano):
    scorte_medie = {}
    for codice, record in risultati.items():
        valori = list(record["scorta_disponibile_prevista"].values())
        scorte_medie[codice] = sum(valori) / len(valori)
    scorta_media_globale = sum(scorte_medie.values()) / len(scorte_medie)
    numero_ordini = len(piano)
    quantita_totale = sum(o["quantita"] for o in piano)
    return {
        "numero_ordini": numero_ordini,
        "quantita_totale_ordinata": quantita_totale,
        "scorta_media_globale": scorta_media_globale,
        "scorte_medie_per_articolo": scorte_medie,
    }


def esegui_confronto():
    articoli, bom_list = carica_dati(DATA_DIR / "articoli.json", DATA_DIR / "distinta_base.json")

    scenari = {
        "Baseline (regole originali per articolo)": None,
        "Tutto L4L": "L4L",
        "Tutto POQ": "POQ",
    }

    riepilogo = {}
    for nome_scenario, override in scenari.items():
        risultati, _ = esegui_mrp(articoli, bom_list, override_regola=override)
        piano = estrai_piano_ordini(risultati, articoli, bom_list)
        kpi = calcola_kpi(risultati, piano)
        riepilogo[nome_scenario] = kpi

    print(f"{'Scenario':45s} {'N. ordini':>10s} {'Qta totale':>12s} {'Scorta media':>14s}")
    print("-" * 83)
    for nome, kpi in riepilogo.items():
        print(f"{nome:45s} {kpi['numero_ordini']:>10d} {kpi['quantita_totale_ordinata']:>12.1f} "
              f"{kpi['scorta_media_globale']:>14.1f}")

    return riepilogo


if __name__ == "__main__":
    esegui_confronto()
