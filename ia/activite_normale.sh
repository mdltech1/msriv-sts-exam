#!/bin/bash
# Activité normale simulée sur les partages de l'hôpital pendant N minutes (défaut 30).
# Usage : ./activite_normale.sh 30
DUREE=${1:-30}
FIN=$(( $(date +%s) + DUREE * 60 ))
TMP=$(mktemp -d)
echo "Activité normale jusqu'à $(date -d @$FIN '+%H:%M:%S')"
while [ "$(date +%s)" -lt "$FIN" ]; do
  N=$RANDOM
  case $((RANDOM % 7)) in
    0|1) head -c $((RANDOM % 20000 + 2000)) /dev/urandom | base64 > "$TMP/cr.txt"
         smbclient //localhost/dossiers-medicaux -A ~/.smb_diop -c "put $TMP/cr.txt compte-rendu_$N.txt" ;;
    2)   smbclient //localhost/dossiers-medicaux -A ~/.smb_diop -c "get patient_$((RANDOM % 200 + 1)).txt $TMP/lu.txt" ;;
    3)   smbclient //localhost/imagerie -A ~/.smb_diop -c "ls" ;;
    4)   head -c $((RANDOM % 8000 + 1000)) /dev/urandom | base64 > "$TMP/fac.txt"
         smbclient //localhost/administration -A ~/.smb_fall -c "put $TMP/fac.txt facture_$N.txt" ;;
    5)   smbclient //localhost/administration -A ~/.smb_fall -c "ls" ;;
    6)   echo "brouillon" > "$TMP/b.txt"
         smbclient //localhost/administration -A ~/.smb_fall -c "put $TMP/b.txt brouillon_$N.txt; rename brouillon_$N.txt courrier_$N.txt" ;;
  esac > /dev/null 2>&1
  # Erreur de mot de passe SSH occasionnelle, comme en vrai (environ 1 fois sur 40)
  if [ $((RANDOM % 40)) -eq 0 ]; then
    sshpass -p 'faute-de-frappe' ssh -o StrictHostKeyChecking=no -o PubkeyAuthentication=no \
      -o NumberOfPasswordPrompts=1 -o ConnectTimeout=5 maam@127.0.0.1 true > /dev/null 2>&1
  fi
  sleep $((RANDOM % 15 + 3))
done
rm -rf "$TMP"
echo "Activité normale terminée à $(date '+%H:%M:%S')"
