#!/bin/bash
# Snapshot récursif de tank/hospital et réplication incrémentale chiffrée vers srv-backup.
# Lancé toutes les 15 minutes par la crontab de maam.
SRC=tank/hospital
DST=backup/hospital
CIBLE=maam@192.168.56.20
LOG=$HOME/replication.log
PREV=$(ssh "$CIBLE" zfs list -H -t snapshot -o name -s creation "$DST" | tail -n1 | cut -d@ -f2)
NOW=auto-$(date +%Y%m%d-%H%M%S)
zfs snapshot -r "$SRC@$NOW"
DEBUT=$(date +%s.%N)
zfs send -w -R -I "@$PREV" "$SRC@$NOW" 2>>"$LOG" | ssh "$CIBLE" zfs receive -u -F "$DST" 2>>"$LOG"
CODES="${PIPESTATUS[*]}"
DUREE=$(echo "$(date +%s.%N) - $DEBUT" | bc)
if ssh "$CIBLE" zfs list -H "$DST@$NOW" > /dev/null 2>&1; then
  echo "$(date -Is) OK $PREV -> $NOW en ${DUREE}s (codes: $CODES)" >> "$LOG"
else
  echo "$(date -Is) ECHEC $PREV -> $NOW (codes: $CODES)" >> "$LOG"
  exit 1
fi
