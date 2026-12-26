#!/bin/bash
# Métriques propres au projet, pour Prometheus (collecteur « textfile » de node_exporter).
# Lancé chaque minute par /etc/cron.d/supervision-hopital (root).
DIR=/var/lib/prometheus/node-exporter
REPLOG=/home/maam/replication.log
ALERTES=/var/log/ia-alertes.log
mkdir -p "$DIR"
TMP=$(mktemp "$DIR/.hopital.XXXXXX")

POOLS=$(zpool list -Hp -o name,health,size,allocated,capacity 2>/dev/null)
{
  # État et remplissage des pools ZFS (une famille de métriques à la fois)
  echo "$POOLS" | while read -r nom etat taille alloue cap; do
    [ -n "$nom" ] && echo "zfs_pool_sain{pool=\"$nom\",etat=\"$etat\"} $([ "$etat" = ONLINE ] && echo 1 || echo 0)"
  done
  echo "$POOLS" | while read -r nom etat taille alloue cap; do
    [ -n "$nom" ] && echo "zfs_pool_taille_octets{pool=\"$nom\"} $taille"
  done
  echo "$POOLS" | while read -r nom etat taille alloue cap; do
    [ -n "$nom" ] && echo "zfs_pool_alloue_octets{pool=\"$nom\"} $alloue"
  done
  echo "$POOLS" | while read -r nom etat taille alloue cap; do
    [ -n "$nom" ] && echo "zfs_pool_capacite_pct{pool=\"$nom\"} ${cap%\%}"
  done

  # Clé de chiffrement chargée ? (après un redémarrage, elle doit être saisie à la main)
  CLE=$(zfs get -H -o value keystatus tank/hospital 2>/dev/null)
  echo "zfs_cle_chargee{dataset=\"tank/hospital\"} $([ "$CLE" = available ] && echo 1 || echo 0)"

  # Nombre de snapshots de tank/hospital
  echo "zfs_snapshots{dataset=\"tank/hospital\"} $(zfs list -H -t snapshot -o name -d 1 tank/hospital 2>/dev/null | wc -l)"

  # Services
  for s in smbd cron; do
    echo "service_actif{service=\"$s\"} $(systemctl is-active --quiet "$s" && echo 1 || echo 0)"
  done

  # Réplication vers srv-backup : dernière réussite, durée, échecs
  if [ -r "$REPLOG" ]; then
    DER=$(grep " OK " "$REPLOG" | tail -n 1)
    if [ -n "$DER" ]; then
      echo "replication_derniere_reussite_timestamp $(date -d "${DER%% *}" +%s)"
      echo "replication_duree_secondes $(echo "$DER" | sed -n 's/.* en \([0-9.]*\)s.*/\1/p')"
    fi
    echo "replication_echecs_total $(grep -c " ECHEC " "$REPLOG")"
  fi

  # Alertes de l'IA
  if [ -r "$ALERTES" ]; then
    echo "ia_alertes_total $(grep -c "ALERTE IA" "$ALERTES")"
    DER=$(grep "ALERTE IA" "$ALERTES" | tail -n 1)
    [ -n "$DER" ] && echo "ia_derniere_alerte_timestamp $(date -d "${DER%% *}" +%s)"
  else
    echo "ia_alertes_total 0"
  fi
} > "$TMP"

chmod 644 "$TMP"
mv "$TMP" "$DIR/hopital.prom"
