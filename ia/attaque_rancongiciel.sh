#!/bin/bash
# Scénario 2 : rançongiciel simulé sur une COPIE de test (dossier "simulation").
# Chaque fichier est lu, renommé en .locked puis écrasé par des octets aléatoires.
DOSSIER=/tank/hospital/dossiers-medicaux/simulation
echo "Préparation de 150 fichiers de test dans $DOSSIER"
sudo bash -c "mkdir -p $DOSSIER && rm -f $DOSSIER/* && for i in \$(seq 1 150); do head -c 20K /dev/urandom | base64 > $DOSSIER/doc_\$i.txt; done && chown -R root:medecins $DOSSIER && chmod 2770 $DOSSIER && chmod 660 $DOSSIER/*"
head -c 20K /dev/urandom > /tmp/chiffre.bin
CMDS=""
for i in $(seq 1 150); do
  CMDS+="get doc_$i.txt /dev/null; rename doc_$i.txt doc_$i.txt.locked; put /tmp/chiffre.bin doc_$i.txt.locked; "
done
zfs snapshot tank/hospital/dossiers-medicaux@avant-rancongiciel && echo "Snapshot avant-rancongiciel créé"; sleep 5
DEBUT=$(date -Is)
echo "Rançongiciel lancé à $DEBUT"
smbclient //localhost/dossiers-medicaux -A ~/.smb_diop -D simulation -c "$CMDS" > /dev/null 2>&1
FIN=$(date -Is)
echo "rancongiciel,$DEBUT,$FIN" >> /opt/ia/attaques.csv
echo "Rançongiciel terminé à $FIN"
