# Architecture de stockage intelligente et sécurisée pour un hôpital

Projet de fin de module « Systèmes et Technologies de Stockage », Master Informatique SRIV, UNCHK, 2025–2026 (Dre Maty SENE).

Auteurs : Mame Diarra Laye Djite, Sokhna Fallou Fall

Deux serveurs Ubuntu Server 26.04.1 virtualisés sous VirtualBox stockent les données d'un hôpital fictif. Les dossiers sont chiffrés, sauvegardés sur un second serveur et surveillés par un modèle d'intelligence artificielle (Isolation Forest). Tous les outils sont open source.

## Architecture

| Serveur      | Rôle                                            | Réseau privé  | Stockage                                        |
| ------------ | ----------------------------------------------- | ------------- | ----------------------------------------------- |
| srv-stockage | Partages SMB3, chiffrement, audit, détection IA | 192.168.56.10 | Pool ZFS `tank`, RAID-Z1 sur 3 disques de 10 Go |
| srv-backup   | Réception des réplications chiffrées            | 192.168.56.20 | Pool ZFS `backup`, 1 disque de 25 Go            |

- **Chiffrement au repos** : ZFS natif AES-256-GCM sur `tank/hospital` (dossiers médicaux, imagerie, administration).
- **Chiffrement en transit** : SMB3 avec `smb encrypt = required` ; réplication dans un tunnel SSH.
- **Contrôle d'accès** : groupes `medecins` et `secretariat`, dossiers en `2770`, comptes métier sans shell.
- **Sauvegarde** : snapshot toutes les 15 minutes et réplication incrémentale `zfs send -w` vers srv-backup, qui ne détient pas la clé.
- **Détection** : Isolation Forest sur des fenêtres d'une minute (échecs SSH, écritures, renommages et suppressions SMB), alerte dans `/var/log/ia-alertes.log`.

## Contenu du dépôt

```
config/srv-stockage/   smb.conf, réseau (netplan), cloud-init, rsyslog, script de réplication, crontab
config/srv-backup/     réseau (netplan), cloud-init
ia/detection.py        modèle : entrainer, surveiller, evaluer
ia/activite_normale.sh simulation d'activité normale sur les partages
ia/attaque_force_brute.sh   scénario 1 : force brute SSH
ia/attaque_rancongiciel.sh  scénario 2 : rançongiciel sur une copie de test
journaux/              journaux réels des tests
```

Aucun mot de passe, aucune clé ni phrase secrète ne figure dans ce dépôt.

## Installation (résumé)

Sur srv-stockage :

```bash
sudo apt install -y zfsutils-linux samba smbclient python3-sklearn python3-pandas python3-joblib sshpass bc
sudo zpool create -o ashift=12 -O compression=lz4 -O atime=off tank raidz1 /dev/sdb /dev/sdc /dev/sdd
sudo zfs create -o encryption=aes-256-gcm -o keyformat=passphrase tank/hospital
sudo zfs create tank/hospital/dossiers-medicaux
sudo zfs create tank/hospital/imagerie
sudo zfs create tank/hospital/administration
sudo groupadd medecins && sudo groupadd secretariat
sudo cp config/srv-stockage/smb.conf /etc/samba/smb.conf && sudo systemctl restart smbd
sudo cp config/srv-stockage/50-samba-audit.conf /etc/rsyslog.d/ && sudo systemctl restart rsyslog
sudo cp config/srv-stockage/snap-replic.sh /usr/local/bin/
sudo mkdir -p /opt/ia && sudo cp ia/detection.py /opt/ia/
```

Sur srv-backup :

```bash
sudo apt install -y zfsutils-linux
sudo zpool create -o ashift=12 -O compression=lz4 backup /dev/sdb
sudo zfs allow maam create,mount,receive,rollback,destroy,send backup
```

Délégation ZFS sur srv-stockage : `sudo zfs allow maam send,snapshot,hold tank/hospital`.

Après chaque redémarrage, déverrouiller les données :

```bash
sudo zfs load-key tank/hospital && sudo zfs mount -a && sudo systemctl restart smbd
```

## Reproduire les tests de l'IA

```bash
# 1. Apprentissage : 30 minutes d'activité normale
DEBUT=$(date -Is); ./ia/activite_normale.sh 30; FIN=$(date -Is)
sudo python3 /opt/ia/detection.py entrainer $DEBUT $FIN
# 2. Surveillance automatique (crontab de root, voir config/srv-stockage/crontab.txt)
# 3. Période de test avec les deux attaques
./ia/attaque_force_brute.sh
./ia/attaque_rancongiciel.sh
# 4. Évaluation (les attaques sont listées dans /opt/ia/attaques.csv)
sudo python3 /opt/ia/detection.py evaluer DEBUT_TEST FIN_TEST
```

## Résultats principaux

| Test                                | Résultat                                                                          |
| ----------------------------------- | --------------------------------------------------------------------------------- |
| Panne d'un disque                   | Pool DEGRADED, données accessibles, retour ONLINE sans erreur                     |
| Restauration locale de 111 fichiers | 0,077 s, 200/200 empreintes SHA-256 valides                                       |
| Restauration depuis srv-backup      | 1,45 s, 200/200 empreintes SHA-256 valides                                        |
| Coût du chiffrement (fio, 3 essais) | −11,9 % en écriture, −0,5 % en lecture, dans la variabilité des mesures           |
| Détection IA, test final            | 2 attaques sur 2 détectées en 41 et 42 s, 1 fausse alerte sur 11 minutes normales |
| Campagne automatique (20 attaques, 3 h) | 18 attaques sur 20 détectées, précision 0,95, 1 fausse alerte en 143 minutes ; les 2 manquées sont des forces brutes lentes |
| Supervision Grafana                 | Score de l'IA, pool, clé, réplications et système en direct ; force brute visible en moins d'une minute |

Le rapport détaille le protocole, les limites du modèle et l'alignement sur les référentiels de la DCSSI.

## Journaux de test

Le dossier `journaux/` contient les journaux réels : audit Samba, messages SSH, alertes de l'IA, évaluation minute par minute, journal de réplication et mesures fio. Les utilisateurs et les dossiers patients sont fictifs.

## Supervision (Prometheus, node_exporter, Grafana)

Dossier `supervision/` : `sudo bash supervision/installer_supervision.sh` sur srv-stockage.

- Prometheus (127.0.0.1:9090), node_exporter (127.0.0.1:9100) et Grafana (127.0.0.1:3000) n'écoutent qu'en local.
- `metriques-hopital.sh` (cron, chaque minute) publie l'état du pool, la clé de chiffrement, les snapshots, Samba, les réplications et les alertes de l'IA.
- `detection.py` publie en plus le score de l'IA et ses six variables à chaque minute analysée.
- Tableau de bord fourni : `stockage-hopital.json` (dossier « Hôpital » dans Grafana).
- Accès depuis le poste : `ssh -p 2222 -L 3000:127.0.0.1:3000 maam@127.0.0.1`, puis http://localhost:3000.

## Campagne d'évaluation (20 attaques)

`ia/campagne.sh` (apprentissage puis test), `ia/campagne_test.sh` (test seul, apprentissage réutilisé), `ia/comparer.py` (5 méthodes), `ia/figures.py` (graphiques). Résultats : `resultats/`.

## Captures et schémas

- `captures/` : les 20 captures d'écran des essais (réseau, pool, chiffrement, accès, audit, réplication, panne, restaurations, IA, fio, Grafana), numérotées dans l'ordre du rapport.
- `schemas/` : architecture logique, schéma réseau et schéma de sécurité.
