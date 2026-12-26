"""Figures de la campagne (20 attaques) : chronologie des scores et courbes précision-rappel."""
import logging
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager as fm
from sklearn.metrics import precision_recall_curve, average_precision_score

logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)
fm.fontManager.addfont("/home/claude/video/fonts/MonaSans-500.ttf")
plt.rcParams.update({"font.family": "Mona Sans ExtraLight", "font.size": 11,
                     "axes.spines.top": False, "axes.spines.right": False,
                     "axes.edgecolor": "#9aa5ad", "axes.labelcolor": "#2b3a42",
                     "xtick.color": "#55636b", "ytick.color": "#55636b", "text.color": "#2b3a42"})

x = pd.read_csv("resultats.csv", parse_dates=["minute"]).set_index("minute")
x["attaque"] = x["attaque"].fillna("")
reel = x.attaque != ""
S = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac"]   # palette catégorielle validée, ordre fixe

# ---- Figure : chronologie des 180 minutes de test
TYPES = [("rancongiciel", "Rançongiciel (150 fichiers)", S[1]), ("rancongiciel_partiel", "Rançongiciel partiel (20)", S[4]),
         ("force_brute", "Force brute SSH", S[2]), ("force_brute_lente", "Force brute lente", S[3])]
fig, ax = plt.subplots(figsize=(11, 3.4), dpi=200)
t = np.arange(len(x)); s = x["score_isolation_forest_seul"].values
for k, lab, c in TYPES:
    for j, i in enumerate(np.where((x.attaque == k).values)[0]):
        ax.axvspan(i - 0.5, i + 0.5, color=c, alpha=0.30, lw=0, label=lab if j == 0 else None)
ax.plot(t, s, color=S[0], lw=1.6, label="Score d'anomalie (Isolation Forest)")
ax.axhline(0.619, color="#55636b", lw=1.2, ls=(0, (5, 4)), label="Seuil (0,619)")
al = x["decision_isolation_forest_+_garde-fou"].values
ax.scatter(t[al], s[al], s=36, color=S[0], edgecolor="white", lw=1.5, zorder=5, label="Alerte levée")
ticks = list(range(0, len(x), 20))
ax.set_xticks(ticks); ax.set_xticklabels([x.index[i].strftime("%H:%M") for i in ticks])
ax.set_xlim(-1, len(x)); ax.set_ylim(0.3, 0.88)
ax.set_ylabel("score d'anomalie"); ax.set_xlabel("heure du serveur (25-26 décembre 2026)")
ax.grid(axis="y", color="#e3e8eb", lw=0.8); ax.set_axisbelow(True)
ax.legend(ncol=4, fontsize=8.6, frameon=False, loc="upper center", bbox_to_anchor=(0.5, 1.27))
fig.tight_layout(); fig.savefig("fig_chronologie.png", facecolor="white"); plt.close()

# ---- Figure : courbes précision-rappel
METH = [("isolation_forest_seul", "Isolation Forest (avec ou sans garde-fou)", S[0]),
        ("règle__dépassement_du_maximum", "Règle : dépassement du maximum", S[1]),
        ("local_outlier_factor", "Local Outlier Factor", S[2]), ("one-class_svm", "One-Class SVM", S[3])]
fig, ax = plt.subplots(figsize=(11, 3.2), dpi=200)
for k, lab, c in METH:
    sc = x["score_" + k]; p, r, _ = precision_recall_curve(reel, sc); ap = average_precision_score(reel, sc)
    ax.step(r, p, where="post", color=c, lw=2, label=f"{lab} (AP {ap:.2f})".replace(".", ","))
    d = x["decision_" + k]; vp = (d & reel).sum()
    ax.scatter([vp / reel.sum()], [vp / d.sum()], s=70, color=c, edgecolor="white", lw=2, zorder=5)
ax.set_xlabel("rappel (minutes d'attaque détectées)"); ax.set_ylabel("précision (alertes justifiées)")
ax.set_xlim(0, 1.02); ax.set_ylim(0, 1.04); ax.grid(color="#e3e8eb", lw=0.8); ax.set_axisbelow(True)
ax.text(1.03, 0.1, "point = seuil utilisé par chaque méthode", fontsize=9, color="#55636b", transform=ax.transAxes)
ax.legend(fontsize=8.8, frameon=False, loc="center left", bbox_to_anchor=(1.01, 0.5))
fig.tight_layout(); fig.savefig("fig_precision_rappel.png", facecolor="white"); plt.close()
print("figures ok")
