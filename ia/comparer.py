#!/usr/bin/env python3
"""Compare quatre méthodes de détection sur la campagne de test.

Usage : comparer.py DEBUT_APPRENTISSAGE FIN_APPRENTISSAGE DEBUT_TEST FIN_TEST

Méthodes, toutes apprises sur la seule activité normale de la phase 1 :
  1. Isolation Forest + garde-fou (la méthode déployée)
  2. Isolation Forest seul (score sous le seuil)
  3. Règle simple : une variable dépasse son maximum normal
  4. Local Outlier Factor (novelty=True)
  5. One-Class SVM
Sorties : resume.txt (tableaux) et resultats.csv (une ligne par minute de test).
"""
import os
import sys
import warnings

import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score
from sklearn.neighbors import LocalOutlierFactor
from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

sys.path.insert(0, "/opt/ia")
import detection as d  # noqa: E402

DOSSIER = "/opt/ia/campagne"
warnings.filterwarnings("ignore")


def etiquettes(x):
    x["attaque"], x["episode"] = "", -1
    if not os.path.exists(d.ATTAQUES):
        return x
    for i, ligne in enumerate(open(d.ATTAQUES)):
        nom, debut, fin = ligne.strip().split(",")
        debut = pd.Timestamp(d.date_iso(debut)).floor("min")
        fin = pd.Timestamp(d.date_iso(fin))
        if debut < x.index[0] or debut > x.index[-1]:
            continue
        choix = (x.index >= debut) & (x.index < fin)
        x.loc[choix, "attaque"], x.loc[choix, "episode"] = nom, i
    return x


def mesures(x, decision, score):
    reel = x["attaque"] != ""
    vp = int((reel & decision).sum()); fp = int((~reel & decision).sum())
    fn = int((reel & ~decision).sum()); vn = int((~reel & ~decision).sum())
    precision = vp / (vp + fp) if vp + fp else 0.0
    rappel = vp / (vp + fn) if vp + fn else 0.0
    f1 = 2 * precision * rappel / (precision + rappel) if precision + rappel else 0.0
    ligne = {"VP": vp, "FP": fp, "FN": fn, "VN": vn, "précision": precision, "rappel": rappel,
             "F1": f1, "taux FP": fp / (fp + vn) if fp + vn else 0.0,
             "AP": average_precision_score(reel, score) if reel.any() else float("nan")}
    # Par épisode : une attaque est détectée si au moins une de ses minutes l'est
    par_type, delais = {}, []
    for ep, groupe in x[reel].groupby("episode"):
        dec = decision[groupe.index]
        nom = groupe["attaque"].iloc[0]
        par_type.setdefault(nom, []).append(bool(dec.any()))
        if dec.any():
            delais.append((dec[dec].index[0] - groupe.index[0]).total_seconds() / 60)
    for nom, liste in par_type.items():
        ligne[f"épisodes {nom}"] = f"{sum(liste)}/{len(liste)}"
    ligne["délai moyen (min)"] = float(np.mean(delais)) if delais else float("nan")
    return ligne


def main(a0, a1, t0, t1):
    os.makedirs(DOSSIER, exist_ok=True)
    m = d.charger()
    V = d.VARIABLES
    appr = d.variables(d.date_iso(a0), d.date_iso(a1))
    contexte = d.variables(d.date_iso(a0), d.date_iso(t1))
    x = etiquettes(d.predire(m, contexte, d.date_iso(t0)))
    X = x[V]

    echelle = StandardScaler().fit(appr[V])
    A, T = echelle.transform(appr[V]), echelle.transform(X)
    lof = LocalOutlierFactor(n_neighbors=35, novelty=True).fit(A)
    svm = OneClassSVM(nu=0.05, gamma="scale").fit(A)
    depasse = ((X - m["maximum"][V]) / m["ecart"][V]).max(axis=1)

    methodes = {
        "Isolation Forest + garde-fou (déployé)": (x["anomalie"], -x["score"]),
        "Isolation Forest seul": (x["score"] < m["seuil"], -x["score"]),
        "Règle : dépassement du maximum": ((X > m["maximum"][V]).any(axis=1), depasse),
        "Local Outlier Factor": (pd.Series(lof.predict(T) == -1, index=x.index),
                                 pd.Series(-lof.score_samples(T), index=x.index)),
        "One-Class SVM": (pd.Series(svm.predict(T) == -1, index=x.index),
                          pd.Series(-svm.decision_function(T), index=x.index)),
    }
    tableau = {}
    for nom, (decision, score) in methodes.items():
        tableau[nom] = mesures(x, decision.astype(bool), score)
        cle = nom.split(" (")[0].replace(" ", "_").replace(":", "").lower()
        x[f"decision_{cle}"], x[f"score_{cle}"] = decision.astype(bool), score.round(4)
    res = pd.DataFrame(tableau).T

    reel = x["attaque"] != ""
    entete = (f"Apprentissage : {len(appr)} minutes ({a0} -> {a1})\n"
              f"Test : {len(x)} minutes, dont {int(reel.sum())} minutes d'attaque "
              f"({x.loc[reel, 'episode'].nunique()} attaques) et {int((~reel).sum())} minutes normales\n"
              f"Seuil Isolation Forest : {m['seuil']}\n")
    colonnes = ["précision", "rappel", "F1", "taux FP", "AP", "délai moyen (min)"]
    texte = (entete + "\nMinutes\n" + res[["VP", "FP", "FN", "VN"] + colonnes].to_string(float_format=lambda v: f"{v:.2f}")
             + "\n\nAttaques détectées (au moins une minute en alerte)\n"
             + res[[c for c in res.columns if c.startswith("épisodes")]].to_string() + "\n")
    open(os.path.join(DOSSIER, "resume.txt"), "w").write(texte)
    x.to_csv(os.path.join(DOSSIER, "resultats.csv"), index_label="minute")
    print(texte)


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit(__doc__)
    main(*sys.argv[1:])
