"""
Motore MRP (Material Requirements Planning)
=============================================
Modulo che esegue l'esplosione della distinta base su un orizzonte di
N settimane, calcolando per ogni articolo: fabbisogni lordi, arrivi
programmati, scorta disponibile prevista, arrivi pianificati e
ordini pianificati (emissione), applicando le regole di lottizzazione
FOQ, POQ e L4L e la scorta di sicurezza.

Il motore è indipendente dal prodotto: articoli e distinta base sono
caricati da file JSON (separazione dati/algoritmo).
"""

import json
import copy
from collections import defaultdict
from pathlib import Path

ORIZZONTE = 8  # settimane

# Cartelle del progetto calcolate rispetto a QUESTO file, cosi' gli script
# funzionano da qualunque cartella vengano lanciati (anche da IDLE o VS Code).
BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
OUTPUT_DIR = BASE_DIR / "output"


def _leggi_json(sorgente):
    """Legge un JSON da un percorso oppure da un file gia' aperto
    (ad esempio il file caricato dal file_uploader di Streamlit)."""
    if hasattr(sorgente, "read"):
        contenuto = sorgente.read()
        if isinstance(contenuto, bytes):
            contenuto = contenuto.decode("utf-8")
        return json.loads(contenuto)
    with open(sorgente, "r", encoding="utf-8") as f:
        return json.load(f)


def carica_dati(path_articoli, path_bom):
    """Carica l'archivio articoli e la distinta base da file JSON."""
    articoli = _leggi_json(path_articoli)
    bom_list = _leggi_json(path_bom)
    return articoli, bom_list


def calcola_llc(articoli, bom_list):
    """
    Calcola il Low-Level Code (LLC) di ogni articolo: il livello più
    basso a cui l'articolo compare in qualunque ramo della distinta
    base. Necessario per elaborare gli articoli nell'ordine corretto
    (un componente va elaborato solo dopo che TUTTI i suoi padri sono
    stati elaborati), indispensabile quando un articolo è comune a
    più padri posti a livelli diversi.
    """
    llc = {cod: 0 for cod in articoli}
    figli_di = defaultdict(list)
    for riga in bom_list:
        figli_di[riga["padre"]].append(riga["figlio"])

    # attraversamento BFS a partire dalla radice (livello 0)
    radice = [c for c, a in articoli.items() if a["livello"] == 0][0]
    frontiera = [(radice, 0)]
    while frontiera:
        nuova_frontiera = []
        for cod, liv in frontiera:
            for figlio in figli_di.get(cod, []):
                nuovo_liv = liv + 1
                if nuovo_liv > llc[figlio]:
                    llc[figlio] = nuovo_liv
                nuova_frontiera.append((figlio, llc[figlio]))
        frontiera = nuova_frontiera
    return llc


def genitori_di(bom_list, codice_figlio):
    """Ritorna la lista di (codice_padre, coefficiente) per un dato figlio."""
    return [(r["padre"], r["coefficiente"]) for r in bom_list if r["figlio"] == codice_figlio]


def applica_regola_lotto(fabbisogno_netto, settimana, articolo, stato_poq):
    """
    Determina la quantità dell'ordine pianificato in base alla regola
    di lottizzazione dell'articolo.

    - L4L (Lot for Lot): ordina esattamente il fabbisogno netto.
    - FOQ (Fixed Order Quantity): ordina multipli del lotto fisso,
      quanti bastano a coprire il fabbisogno netto.
    - POQ (Periodic Order Quantity): copre il fabbisogno netto di un
      numero fisso di settimane (periodo P) a partire dalla settimana
      corrente, così da ordinare una sola volta per coprire più periodi
      di fabbisogno.
    """
    if fabbisogno_netto <= 0:
        return 0

    regola = articolo["regola_lotto"]

    if regola == "L4L":
        return fabbisogno_netto

    if regola == "FOQ":
        lotto = articolo["lotto_foq"]
        n_lotti = -(-fabbisogno_netto // lotto)  # ceiling division
        return n_lotti * lotto

    if regola == "POQ":
        # La copertura POQ (quante settimane di fabbisogno netto futuro
        # cumulato aggregare in questo ordine) viene decisa a monte,
        # nella funzione esplodi_articolo, che passa già il fabbisogno
        # netto cumulato per il periodo P. Qui si ordina esattamente
        # quel cumulato.
        return fabbisogno_netto

    raise ValueError(f"Regola di lottizzazione non riconosciuta: {regola}")


def esplodi_articolo(codice, articolo, fabbisogno_lordo_per_settimana, orizzonte=ORIZZONTE):
    """
    Calcola il record MRP completo di UN articolo per tutte le
    settimane dell'orizzonte (+ eventuali ordini da sollecitare prima
    dell'inizio orizzonte).

    fabbisogno_lordo_per_settimana: dict {settimana(int): quantità}
    Ritorna: dict con le righe del record MRP e la lista di ordini
    pianificati (con settimana di emissione e di arrivo).
    """
    lt = articolo["lead_time"]
    ss = articolo["scorta_sicurezza"]
    arrivi_prog = {int(k): v for k, v in articolo.get("arrivi_programmati", {}).items()}
    giacenza = articolo["giacenza_iniziale"]

    fabbisogno_lordo = {t: fabbisogno_lordo_per_settimana.get(t, 0) for t in range(1, orizzonte + 1)}

    record = {
        "fabbisogno_lordo": {},
        "arrivi_programmati": {},
        "scorta_disponibile_prevista": {},
        "fabbisogno_netto": {},
        "arrivi_pianificati": {},
        "ordini_pianificati_emissione": {},  # settimana di emissione -> qty
    }

    # --- Fase 1: pass "grezza" (stile L4L) per individuare la tempistica
    # del fabbisogno netto sottostante ---
    # Questa passata simula un ordine esattamente pari al fabbisogno
    # netto ogni volta che la scorta scenderebbe sotto la scorta di
    # sicurezza (comportamento L4L). Serve: (a) direttamente per la
    # regola L4L; (b) come base per raggruppare il fabbisogno netto in
    # periodi P per la regola POQ. NON viene usata per la regola FOQ,
    # che richiede una simulazione indipendente (fase 2) perché
    # l'eccedenza di un lotto fisso si riporta nelle settimane
    # successive, cambiando la tempistica dei fabbisogni netti.

    scorta_proiettata = giacenza
    settimane_con_necessita = []
    fabbisogno_netto_grezzo = {}

    for t in range(1, orizzonte + 1):
        scorta_proiettata = scorta_proiettata + arrivi_prog.get(t, 0) - fabbisogno_lordo[t]
        if scorta_proiettata < ss:
            necessita = ss - scorta_proiettata
            fabbisogno_netto_grezzo[t] = necessita
            settimane_con_necessita.append(t)
            scorta_proiettata += necessita  # riporta la scorta simulata al livello SS
        else:
            fabbisogno_netto_grezzo[t] = 0

    # --- Fase 2: determina gli arrivi pianificati in base alla regola ---
    arrivi_pianificati = {t: 0 for t in range(1, orizzonte + 1)}

    if articolo["regola_lotto"] == "POQ":
        # Raggruppa il fabbisogno netto grezzo in finestre di P
        # settimane, emettendo un solo arrivo pianificato (pari al
        # cumulato della finestra) alla prima settimana di necessità
        # di ciascuna finestra.
        P = articolo["periodo_poq"]
        settimane_gia_coperte = set()
        for t in settimane_con_necessita:
            if t in settimane_gia_coperte:
                continue
            fine_periodo = min(t + P - 1, orizzonte)
            cumulato = sum(fabbisogno_netto_grezzo.get(s, 0) for s in range(t, fine_periodo + 1)
                            if s in settimane_con_necessita and s not in settimane_gia_coperte)
            arrivi_pianificati[t] = cumulato
            for s in range(t, fine_periodo + 1):
                settimane_gia_coperte.add(s)

    elif articolo["regola_lotto"] == "L4L":
        # Coincide esattamente con la passata grezza.
        for t in settimane_con_necessita:
            arrivi_pianificati[t] = fabbisogno_netto_grezzo[t]

    elif articolo["regola_lotto"] == "FOQ":
        # Simulazione indipendente, sequenziale settimana per settimana:
        # l'eccedenza rispetto al fabbisogno netto (lotto fisso >
        # necessità) rimane a scorta e riduce/elimina i fabbisogni
        # netti delle settimane successive.
        lotto = articolo["lotto_foq"]
        scorta_sim = giacenza
        fabbisogno_netto_grezzo = {}  # per FOQ il netto tiene conto dell'eccedenza dei lotti
        for t in range(1, orizzonte + 1):
            proiettata = scorta_sim + arrivi_prog.get(t, 0) - fabbisogno_lordo[t]
            if proiettata < ss:
                necessita = ss - proiettata
                n_lotti = -(-necessita // lotto)  # ceiling division
                qty = n_lotti * lotto
                arrivi_pianificati[t] = qty
                fabbisogno_netto_grezzo[t] = necessita
            else:
                qty = 0
                fabbisogno_netto_grezzo[t] = 0
            scorta_sim = proiettata + qty
    else:
        raise ValueError(f"Regola di lottizzazione non riconosciuta: {articolo['regola_lotto']}")

    # --- Fase 3: ricalcolo scorta disponibile prevista con gli arrivi pianificati veri ---
    scorta = giacenza
    ordini_da_sollecitare = []
    for t in range(1, orizzonte + 1):
        scorta = scorta + arrivi_prog.get(t, 0) + arrivi_pianificati[t] - fabbisogno_lordo[t]

        record["fabbisogno_lordo"][t] = fabbisogno_lordo[t]
        record["arrivi_programmati"][t] = arrivi_prog.get(t, 0)
        record["arrivi_pianificati"][t] = arrivi_pianificati[t]
        record["scorta_disponibile_prevista"][t] = scorta
        record["fabbisogno_netto"][t] = fabbisogno_netto_grezzo.get(t, 0)

        if arrivi_pianificati[t] > 0:
            settimana_emissione = t - lt
            record["ordini_pianificati_emissione"][settimana_emissione] = \
                record["ordini_pianificati_emissione"].get(settimana_emissione, 0) + arrivi_pianificati[t]
            if settimana_emissione < 1:
                ordini_da_sollecitare.append({
                    "articolo": codice,
                    "settimana_emissione_teorica": settimana_emissione,
                    "settimana_arrivo": t,
                    "quantita": arrivi_pianificati[t],
                })

    record["ordini_da_sollecitare"] = ordini_da_sollecitare
    return record


def esegui_mrp(articoli, bom_list, orizzonte=ORIZZONTE, override_regola=None):
    """
    Esegue l'esplosione MRP completa su tutti gli articoli, livello per
    livello (secondo il Low-Level Code), propagando i fabbisogni lordi
    dei componenti dagli ordini pianificati (emissione) dei padri,
    moltiplicati per il coefficiente di impiego della distinta base.

    override_regola: se specificato (es. "L4L" o "POQ"), forza quella
    regola di lottizzazione su TUTTI gli articoli, ignorando quella
    originale — usato per lo scenario di confronto richiesto dalla
    traccia. Per la regola POQ forzata si usa il periodo P già definito
    nell'articolo (o 3 settimane se l'articolo non ne ha uno proprio).
    """
    articoli = copy.deepcopy(articoli)
    if override_regola is not None:
        for cod, art in articoli.items():
            art["regola_lotto"] = override_regola
            if override_regola == "POQ" and not art.get("periodo_poq"):
                art["periodo_poq"] = 3
            if override_regola == "FOQ" and not art.get("lotto_foq"):
                # se non ha un lotto FOQ originale, ne stimiamo uno
                # ragionevole in base al fabbisogno medio (scelta del
                # progettista, documentata nel report)
                art["lotto_foq"] = 100

    llc = calcola_llc(articoli, bom_list)
    ordine_elaborazione = sorted(articoli.keys(), key=lambda c: llc[c])

    fabbisogni_lordi = defaultdict(lambda: defaultdict(int))
    # fabbisogno lordo del prodotto finito viene dai dati anagrafici
    radice = [c for c, a in articoli.items() if a["livello"] == 0][0]
    for t_str, qty in articoli[radice]["fabbisogno_lordo"].items():
        fabbisogni_lordi[radice][int(t_str)] = qty

    risultati = {}
    for codice in ordine_elaborazione:
        articolo = articoli[codice]
        fl = fabbisogni_lordi[codice]
        record = esplodi_articolo(codice, articolo, fl, orizzonte)
        risultati[codice] = record

        # propaga gli ordini pianificati (emissione) di questo articolo
        # come fabbisogno lordo dei suoi componenti, moltiplicato per
        # il coefficiente di impiego
        for riga in bom_list:
            if riga["padre"] == codice:
                figlio = riga["figlio"]
                coeff = riga["coefficiente"]
                for settimana_emissione, qty_ordine in record["ordini_pianificati_emissione"].items():
                    if settimana_emissione >= 1:
                        fabbisogni_lordi[figlio][settimana_emissione] += qty_ordine * coeff
                    else:
                        # ordine da sollecitare: il fabbisogno del
                        # componente si considera comunque nella prima
                        # settimana dell'orizzonte
                        fabbisogni_lordi[figlio][1] += qty_ordine * coeff

    # Ri-esplosione: perché i fabbisogni lordi dei componenti dipendono
    # dagli ordini dei padri, che vengono scoperti solo elaborando il
    # padre. Con il ciclo sopra, quando eleboriamo un figlio i
    # fabbisogni lordi provenienti dal padre sono già stati accumulati
    # (il padre ha LLC minore ed è elaborato prima). Non serve una
    # doppia passata perché l'ordine è già topologico (LLC crescente).

    return risultati, llc


def estrai_piano_ordini(risultati, articoli, bom_list):
    """
    Costruisce l'elenco di tutti gli ordini pianificati (articolo,
    quantità, settimana di emissione, settimana di arrivo, provenienza)
    a partire dai risultati dell'esplosione MRP.
    """
    piano = []
    for codice, record in risultati.items():
        provenienza = articoli[codice]["tipo"]
        for t in range(1, ORIZZONTE + 1):
            qty_arrivo = record["arrivi_pianificati"].get(t, 0)
            if qty_arrivo > 0:
                lt = articoli[codice]["lead_time"]
                piano.append({
                    "articolo": codice,
                    "nome": articoli[codice]["nome"],
                    "quantita": qty_arrivo,
                    "settimana_emissione": t - lt,
                    "settimana_arrivo": t,
                    "provenienza": provenienza,
                })
    piano.sort(key=lambda r: (r["settimana_emissione"], r["articolo"]))
    return piano


if __name__ == "__main__":
    articoli, bom_list = carica_dati(DATA_DIR / "articoli.json", DATA_DIR / "distinta_base.json")
    risultati, llc = esegui_mrp(articoli, bom_list)
    piano = estrai_piano_ordini(risultati, articoli, bom_list)

    print("Low-Level Code:", llc)
    print(f"\nTotale ordini pianificati: {len(piano)}")
    for ordine in piano:
        print(f"  {ordine['articolo']:5s} {ordine['nome']:35s} qty={ordine['quantita']:8.1f}  "
              f"emissione=sett.{ordine['settimana_emissione']:3d}  arrivo=sett.{ordine['settimana_arrivo']}  "
              f"[{ordine['provenienza']}]")

    print("\n--- Ordini da sollecitare (emissione prima dell'orizzonte) ---")
    for codice, record in risultati.items():
        for o in record["ordini_da_sollecitare"]:
            print(f"  ATTENZIONE: {codice} - emissione teorica sett.{o['settimana_emissione_teorica']}, "
                  f"arrivo sett.{o['settimana_arrivo']}, qty={o['quantita']}")
