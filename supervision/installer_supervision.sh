#!/bin/bash
# Supervision de srv-stockage : Prometheus + node_exporter + Grafana.
# Les trois services n'écoutent que sur 127.0.0.1 : on y accède par un tunnel SSH.
# Usage : sudo bash installer_supervision.sh   (depuis le dossier décompressé)
set -euo pipefail
ICI=$(cd "$(dirname "$0")" && pwd)
[ "$(id -u)" -eq 0 ] || { echo "Lancez ce script avec sudo."; exit 1; }

echo "== 1/6 Prometheus et node_exporter"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q prometheus prometheus-node-exporter wget gpg curl

echo "== 2/6 Grafana (dépôt officiel apt.grafana.com)"
install -d -m 755 /etc/apt/keyrings
wget -q -O - https://apt.grafana.com/gpg.key | gpg --dearmor --yes -o /etc/apt/keyrings/grafana.gpg
echo "deb [signed-by=/etc/apt/keyrings/grafana.gpg] https://apt.grafana.com stable main" > /etc/apt/sources.list.d/grafana.list
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q grafana

echo "== 3/6 Écoute locale uniquement (127.0.0.1)"
echo 'ARGS="--web.listen-address=127.0.0.1:9090 --storage.tsdb.retention.time=15d"' > /etc/default/prometheus
echo 'ARGS="--web.listen-address=127.0.0.1:9100 --collector.textfile.directory=/var/lib/prometheus/node-exporter"' > /etc/default/prometheus-node-exporter
install -m 644 "$ICI/prometheus.yml" /etc/prometheus/prometheus.yml
install -d /etc/systemd/system/grafana-server.service.d
cat > /etc/systemd/system/grafana-server.service.d/local.conf <<'EOF'
[Service]
Environment=GF_SERVER_HTTP_ADDR=127.0.0.1
Environment=GF_USERS_ALLOW_SIGN_UP=false
Environment=GF_ANALYTICS_REPORTING_ENABLED=false
Environment=GF_ANALYTICS_CHECK_FOR_UPDATES=false
EOF

echo "== 4/6 Métriques du projet (pool, clé, réplication, IA)"
install -d -m 755 /var/lib/prometheus/node-exporter
install -m 755 "$ICI/metriques-hopital.sh" /usr/local/bin/metriques-hopital.sh
echo '* * * * * root /usr/local/bin/metriques-hopital.sh' > /etc/cron.d/supervision-hopital
chmod 644 /etc/cron.d/supervision-hopital
/usr/local/bin/metriques-hopital.sh
if [ -f /opt/ia/detection.py ]; then
  [ -f /opt/ia/detection_avant_supervision.py ] || cp /opt/ia/detection.py /opt/ia/detection_avant_supervision.py
  install -m 755 "$ICI/detection.py" /opt/ia/detection.py     # ajoute l'export du score pour Prometheus
fi

echo "== 5/6 Grafana : source Prometheus et tableau de bord"
install -m 644 "$ICI/grafana-datasource.yaml" /etc/grafana/provisioning/datasources/prometheus.yaml
install -m 644 "$ICI/grafana-dashboards.yaml" /etc/grafana/provisioning/dashboards/hopital.yaml
install -d -o grafana -g grafana /var/lib/grafana/dashboards
install -m 644 -o grafana -g grafana "$ICI/stockage-hopital.json" /var/lib/grafana/dashboards/stockage-hopital.json

echo "== 6/6 Démarrage"
systemctl daemon-reload
systemctl enable prometheus prometheus-node-exporter grafana-server
systemctl restart prometheus-node-exporter prometheus grafana-server
sleep 8

echo
echo "Vérifications :"
curl -fs http://127.0.0.1:9090/-/ready > /dev/null && echo "  Prometheus     : OK" || echo "  Prometheus     : NON (journalctl -u prometheus)"
curl -fs http://127.0.0.1:9100/metrics | grep -q zfs_pool_sain && echo "  node_exporter  : OK (métriques du projet lues)" || echo "  node_exporter  : NON (journalctl -u prometheus-node-exporter)"
curl -fs http://127.0.0.1:3000/api/health > /dev/null && echo "  Grafana        : OK" || echo "  Grafana        : NON (journalctl -u grafana-server)"
echo
echo "Accès depuis Windows (PowerShell) :"
echo "  ssh -p 2222 -L 3000:127.0.0.1:3000 maam@127.0.0.1"
echo "puis http://localhost:3000 (admin / admin, nouveau mot de passe demandé)."
