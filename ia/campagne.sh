#!/bin/bash
# Campagne automatique d'évaluation de l'IA (à lancer en root, voir README).
#   Phase 1 : APPR minutes d'activité normale, puis apprentissage du modèle.
#   Phase 2 : TEST minutes d'activité normale avec 20 attaques à heures aléatoires :
#             6 forces brutes, 4 forces brutes lentes, 6 rançongiciels (150 fichiers),
#             4 rançongiciels partiels (20 fichiers).
#   Phase 3 : comparaison de quatre méthodes de détection (comparer.py).
set -u
M=/home/maam
D=/opt/ia/campagne
APPR=${APPR:-120}
TEST=${TEST:-180}
SIM=/tank/hospital/dossiers-medicaux/simulation
mkdir -p "$D"
LOG=$D/campagne.log
log() { echo "$(date -Is) $*" | tee -a "$LOG"; }
noter() { echo "$1,$2,$(date -Is)" >> /opt/ia/attaques.csv; log "attaque $1 terminée"; }

force_brute() {          # 60 mots de passe, 6 connexions en parallèle
  # On attend uniquement nos propres connexions (un « wait » nu attendrait aussi
  # la simulation d'activité normale, lancée en arrière-plan pour 3 heures).
  local debut pids=(); debut=$(date -Is)
  for i in $(seq 1 60); do
    timeout 20 sshpass -p "mdp$RANDOM" ssh -o StrictHostKeyChecking=no -o PubkeyAuthentication=no \
      -o NumberOfPasswordPrompts=1 -o ConnectTimeout=5 "admin$((i % 5))@127.0.0.1" true > /dev/null 2>&1 &
    pids+=($!)
    if [ $((i % 6)) -eq 0 ]; then wait "${pids[@]}"; pids=(); fi
  done
  [ ${#pids[@]} -gt 0 ] && wait "${pids[@]}"
  noter force_brute "$debut"
}

force_brute_lente() {    # 1 essai toutes les 20 secondes pendant 3 minutes
  local debut; debut=$(date -Is)
  for i in $(seq 1 9); do
    timeout 20 sshpass -p "mdp$RANDOM" ssh -o StrictHostKeyChecking=no -o PubkeyAuthentication=no \
      -o NumberOfPasswordPrompts=1 -o ConnectTimeout=5 "user$i@127.0.0.1" true > /dev/null 2>&1
    sleep 20
  done
  noter force_brute_lente "$debut"
}

rancongiciel() {         # $1 = nombre de fichiers, $2 = nom de l'attaque
  local n=$1 nom=$2 cmds="" debut
  mkdir -p "$SIM" && rm -f "$SIM"/*
  for i in $(seq 1 "$n"); do head -c 20K /dev/urandom | base64 > "$SIM/doc_$i.txt"; done
  chown -R root:medecins "$SIM" && chmod 2770 "$SIM" && chmod 660 "$SIM"/*
  head -c 20K /dev/urandom > /tmp/chiffre.bin
  for i in $(seq 1 "$n"); do
    cmds+="get doc_$i.txt /dev/null; rename doc_$i.txt doc_$i.txt.locked; put /tmp/chiffre.bin doc_$i.txt.locked; "
  done
  sleep 2
  debut=$(date -Is)
  timeout 600 smbclient //localhost/dossiers-medicaux -A $M/.smb_diop -D simulation -c "$cmds" > /dev/null 2>&1
  noter "$nom" "$debut"
}

log "Phase 1 : apprentissage pendant $APPR minutes"
A0=$(date -Is)
HOME=$M $M/activite_normale.sh "$APPR" > /dev/null 2>&1
A1=$(date -Is)
echo "$A0 $A1" > "$D/periode_apprentissage.txt"
python3 /opt/ia/detection.py entrainer "$A0" "$A1" >> "$LOG" 2>&1

log "Phase 2 : test pendant $TEST minutes"
T0=$(date -Is)
HOME=$M $M/activite_normale.sh "$TEST" > /dev/null 2>&1 &
ACTIVITE=$!
FIN=$(( $(date +%s) + TEST * 60 ))
LISTE="force_brute force_brute force_brute force_brute force_brute force_brute
force_brute_lente force_brute_lente force_brute_lente force_brute_lente
rancongiciel rancongiciel rancongiciel rancongiciel rancongiciel rancongiciel
partiel partiel partiel partiel"
sleep 300
for a in $(echo $LISTE | tr ' ' '\n' | shuf); do
  if [ $(( $(date +%s) + 300 )) -gt "$FIN" ]; then log "plus le temps pour $a"; continue; fi
  log "attaque $a lancée"
  case $a in
    force_brute) force_brute ;;
    force_brute_lente) force_brute_lente ;;
    rancongiciel) rancongiciel 150 rancongiciel ;;
    partiel) rancongiciel 20 rancongiciel_partiel ;;
  esac
  sleep $(( RANDOM % 180 + 300 ))
done
wait "$ACTIVITE"
T1=$(date -Is)
echo "$T0 $T1" > "$D/periode_test.txt"
rm -f "$SIM"/*

log "Phase 3 : comparaison des méthodes"
python3 /opt/ia/comparer.py "$A0" "$A1" "$T0" "$T1" >> "$LOG" 2>&1
log "Campagne terminée. Résultats : $D/resume.txt et $D/resultats.csv"
