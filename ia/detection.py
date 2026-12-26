#!/usr/bin/env python3
"""Détection d'anomalies sur les journaux de srv-stockage (Isolation Forest).

Usage :
  detection.py entrainer DEBUT FIN    apprend l'activité normale entre deux dates ISO
  detection.py surveiller             analyse les minutes écoulées et écrit les alertes
  detection.py evaluer DEBUT FIN      mesure la détection sur une période de test
"""
import os
import re
import subprocess
import sys
import syslog
from datetime import datetime, timedelta, timezone

import joblib
import pandas as pd
from sklearn.ensemble import IsolationForest

AUDIT = "/var/log/samba-audit.log"
AUTH = "/var/log/auth.log"
DOSSIER = "/opt/ia"
MODELE = os.path.join(DOSSIER, "modele.joblib")
ETAT = os.path.join(DOSSIER, "derniere_minute.txt")
ATTAQUES = os.path.join(DOSSIER, "attaques.csv")
EVALUATION = os.path.join(DOSSIER, "evaluation.csv")
TEXTFILE = "/var/lib/prometheus/node-exporter/ia.prom"   # lu par node_exporter
ALERTES = "/var/log/ia-alertes.log"

VARIABLES = ["ssh_echecs", "ssh_ips", "smb_ecritures",
             "smb_renommages", "smb_suppressions", "smb_fichiers"]

RE_REPETE = re.compile(r"message repeated (\d+) times: \[\s*(.*?)\s*\]\s*$")
RE_SSH_PID = re.compile(r"sshd(?:-session)?\[(\d+)\]:")
RE_SSH_ECHEC = re.compile(r"Failed password|Invalid user|authentication failure|"
                          r"Connection closed by (?:invalid|authenticating) user")
RE_SSH_IP = re.compile(r"(?:from |rhost=|user \S+ )(\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]*:[0-9a-fA-F:]+)")


def date_iso(texte):
    d = datetime.fromisoformat(texte)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def lignes_ssh(debut):
    """Messages du serveur SSH, lus dans le journal système (journald).
    rsyslog limite le débit des messages et peut en perdre pendant une rafale :
    /var/log/auth.log n'est lu que si journalctl est indisponible."""
    try:
        sortie = subprocess.run(
            ["journalctl", "--no-pager", "-q", "-o", "short-iso-precise",
             "-t", "sshd", "-t", "sshd-session",
             "--since", (debut - timedelta(minutes=1)).strftime("%Y-%m-%d %H:%M:%S UTC")],
            capture_output=True, text=True, check=True).stdout.splitlines()
    except (OSError, subprocess.CalledProcessError):
        return lignes(AUTH)
    return lignes(sortie)


def lignes(source):
    """Renvoie (minute, message, nombre de répétitions) pour chaque ligne
    d'un fichier (chemin) ou d'une liste de lignes déjà lues."""
    if isinstance(source, str):
        if not os.path.exists(source):
            return
        with open(source, errors="replace") as f:
            source = f.readlines()
    for ligne in source:
        morceaux = ligne.rstrip("\n").split(" ", 2)
        if len(morceaux) < 3:
            continue
        try:
            minute = date_iso(morceaux[0]).replace(second=0, microsecond=0)
        except ValueError:
            continue
        message, n = morceaux[2], 1
        repete = RE_REPETE.search(message)
        if repete:
            n, message = int(repete.group(1)), repete.group(2)
        yield minute, message, n


def evenements(debut):
    """Lit les journaux Samba et SSH et renvoie une ligne par événement utile."""
    ev = []
    for minute, msg, n in lignes(AUDIT):
        if "smbd_audit:" in msg:
            msg = msg.split("smbd_audit:", 1)[1].strip()
        champs = msg.split("|")
        if len(champs) < 5:
            continue
        op, statut = champs[3], champs[4]
        if not statut.startswith("ok"):
            continue
        chemin = champs[-1]
        if op == "openat" and len(champs) > 5 and champs[5] == "w":
            ev += [(minute, "ecriture", chemin)] * n
        elif op == "renameat":
            ev += [(minute, "renommage", chemin)] * n
        elif op == "unlinkat":
            ev += [(minute, "suppression", chemin)] * n
    # Une tentative SSH échouée = une session sshd (un numéro de processus) qui écrit
    # au moins une ligne d'échec : refus du mot de passe, utilisateur inconnu, échec PAM
    # ou connexion fermée avant la fin de l'authentification.
    for minute, msg, n in lignes_ssh(debut):
        pid = RE_SSH_PID.search(msg)
        if pid and RE_SSH_ECHEC.search(msg):
            ip = RE_SSH_IP.search(msg)
            ev.append((minute, "ssh_echec", pid.group(1), ip.group(1) if ip else ""))
    ev = [e if len(e) == 4 else e + ("",) for e in ev]
    return pd.DataFrame(ev, columns=["minute", "type", "valeur", "ip"])


def variables(debut, fin):
    """Une ligne par minute de [debut, fin[, avec les variables du modèle."""
    debut = debut.replace(second=0, microsecond=0)
    index = pd.date_range(debut, fin, freq="1min", inclusive="left", tz="UTC")
    table = pd.DataFrame(0, index=index, columns=VARIABLES)
    ev = evenements(debut)
    if ev.empty or len(index) == 0:
        return table
    ev["minute"] = pd.to_datetime(ev["minute"], utc=True)
    ev = ev[(ev["minute"] >= index[0]) & (ev["minute"] <= index[-1])]
    def compte(t):
        return ev[ev["type"] == t].groupby("minute").size()
    ssh = ev[ev["type"] == "ssh_echec"].groupby("minute")
    table["ssh_echecs"] = ssh["valeur"].nunique()
    table["ssh_ips"] = ssh["ip"].nunique()
    table["smb_ecritures"] = compte("ecriture")
    table["smb_renommages"] = compte("renommage")
    table["smb_suppressions"] = compte("suppression")
    modifs = ev[ev["type"].isin(["ecriture", "renommage", "suppression"])]
    table["smb_fichiers"] = modifs.groupby("minute")["valeur"].nunique()
    return table.fillna(0).astype(int)


def foret():
    return IsolationForest(n_estimators=200, contamination="auto", random_state=42)


def entrainer(debut, fin):
    x = variables(date_iso(debut), date_iso(fin))
    scores = foret().fit(x[VARIABLES]).score_samples(x[VARIABLES])
    seuil = round(float(pd.Series(scores).quantile(0.10)), 3)
    joblib.dump({"normal": x, "seuil": seuil, "moyenne": x.mean(),
                 "ecart": x.std().replace(0, 1), "maximum": x.max(),
                 "debut": debut, "fin": fin}, MODELE)
    print(f"Modèle entraîné sur {len(x)} minutes d'activité normale ({debut} -> {fin})")
    print(f"Seuil d'alerte : score < {seuil} (10e centile des scores normaux ; minimum {scores.min():.3f})")
    print("Une alerte exige aussi qu'au moins une variable dépasse son maximum normal.\n")
    print(x.describe().loc[["mean", "std", "max"]].round(2).to_string())


def charger():
    if not os.path.exists(MODELE):
        sys.exit("Aucun modèle : lancez d'abord 'entrainer'.")
    return joblib.load(MODELE)


def predire(m, contexte, debut=None, historique=120):
    """Score de chaque minute de x. Pour la minute t, la forêt est réentraînée sur
    l'activité normale de référence et les `historique` minutes qui précèdent t :
    une minute rare au milieu de cet ensemble est isolée en peu de coupes."""
    x = contexte.loc[debut:].copy() if debut is not None else contexte.copy()
    scores = []
    for t in x.index:
        recent = contexte.loc[t - pd.Timedelta(minutes=historique):t]
        donnees = pd.concat([m["normal"], recent])
        donnees = donnees[~donnees.index.duplicated(keep="last")]
        s = foret().fit(donnees[VARIABLES]).score_samples(x.loc[[t], VARIABLES])[0]
        scores.append(round(float(s), 3))
    x["score"] = scores
    depasse = (x[VARIABLES] > m["maximum"][VARIABLES]).any(axis=1)
    x["anomalie"] = (x["score"] < m["seuil"]) & depasse
    return x


def explication(m, ligne):
    """Variables qui dépassent nettement ce qui a été vu à l'entraînement."""
    morceaux = []
    for v in VARIABLES:
        if ligne[v] > m["maximum"][v]:
            morceaux.append(f"{v}={int(ligne[v])} (max normal {int(m['maximum'][v])})")
    return ", ".join(morceaux) or "combinaison inhabituelle"


def alerter(minute, ligne, cause, seuil):
    message = f"ALERTE IA {minute.isoformat()} score={ligne['score']} (seuil {seuil}) : {cause}"
    with open(ALERTES, "a") as f:
        f.write(f"{datetime.now(timezone.utc).isoformat(timespec='seconds')} {message}\n")
    syslog.openlog("ia-detection")
    syslog.syslog(syslog.LOG_WARNING, message)
    print(message)


def exporter_metriques(m, x):
    """Écrit la dernière minute analysée pour Prometheus (collecteur textfile de node_exporter)."""
    if not os.path.isdir(os.path.dirname(TEXTFILE)) or x.empty:
        return
    t, ligne = x.index[-1], x.iloc[-1]
    lignes = [f"ia_score {ligne['score']}",
              f"ia_seuil {float(m['seuil'])}",
              f"ia_anomalie {int(bool(ligne['anomalie']))}",
              f"ia_derniere_minute_timestamp {int(t.timestamp())}"]
    lignes += [f'ia_variable{{nom="{v}"}} {int(ligne[v])}' for v in VARIABLES]
    tmp = TEXTFILE + ".tmp"
    with open(tmp, "w") as f:
        f.write("\n".join(lignes) + "\n")
    os.chmod(tmp, 0o644)
    os.replace(tmp, TEXTFILE)


def surveiller():
    m = charger()
    maintenant = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    if os.path.exists(ETAT):
        debut = date_iso(open(ETAT).read().strip()) + timedelta(minutes=1)
    else:
        debut = maintenant - timedelta(minutes=5)
    if debut >= maintenant:
        return
    contexte = variables(maintenant - timedelta(minutes=120), maintenant)
    x = predire(m, contexte, debut)
    for minute, ligne in x[x["anomalie"]].iterrows():
        alerter(minute, ligne, explication(m, ligne), m["seuil"])
    try:
        exporter_metriques(m, x)
    except OSError as e:          # la supervision ne doit jamais bloquer les alertes
        print(f"métriques non écrites : {e}")
    with open(ETAT, "w") as f:
        f.write(x.index[-1].isoformat())


def evaluer(debut, fin):
    m = charger()
    x = predire(m, variables(date_iso(debut), date_iso(fin)))
    x["attaque"] = ""
    if os.path.exists(ATTAQUES):
        for ligne in open(ATTAQUES):
            nom, d, f = ligne.strip().split(",")
            d = pd.Timestamp(date_iso(d)).floor("min")
            f = pd.Timestamp(date_iso(f))
            x.loc[(x.index >= d) & (x.index < f), "attaque"] = nom
    reel = x["attaque"] != ""
    vp = int((reel & x["anomalie"]).sum())
    fp = int((~reel & x["anomalie"]).sum())
    fn = int((reel & ~x["anomalie"]).sum())
    vn = int((~reel & ~x["anomalie"]).sum())
    precision = vp / (vp + fp) if vp + fp else 0
    rappel = vp / (vp + fn) if vp + fn else 0
    print(f"Période évaluée : {len(x)} minutes, dont {int(reel.sum())} minutes d'attaque\n")
    print("Matrice de confusion (minutes)")
    print("                    détectée   non détectée")
    print(f"  attaque          {vp:8d}   {fn:12d}")
    print(f"  activité normale {fp:8d}   {vn:12d}\n")
    print(f"Précision : {precision:.2f}   Rappel : {rappel:.2f}   "
          f"Faux positifs : {fp}   Faux négatifs : {fn}\n")
    for nom in [n for n in x["attaque"].unique() if n]:
        minutes = x[x["attaque"] == nom]
        detectees = minutes[minutes["anomalie"]]
        if detectees.empty:
            print(f"{nom} : non détectée")
        else:
            delai = (detectees.index[0] - minutes.index[0]).total_seconds() / 60
            print(f"{nom} : {len(detectees)}/{len(minutes)} minutes détectées, "
                  f"première alerte {delai:.0f} min après le début")
    if fp:
        print("\nFaux positifs :")
        print(x[~reel & x["anomalie"]][VARIABLES + ["score"]].to_string())
    x.to_csv(EVALUATION, index_label="minute")
    print(f"\nDétail par minute : {EVALUATION}")


if __name__ == "__main__":
    action = sys.argv[1] if len(sys.argv) > 1 else ""
    if action == "entrainer" and len(sys.argv) == 4:
        entrainer(sys.argv[2], sys.argv[3])
    elif action == "surveiller":
        surveiller()
    elif action == "evaluer" and len(sys.argv) == 4:
        evaluer(sys.argv[2], sys.argv[3])
    else:
        sys.exit(__doc__)
