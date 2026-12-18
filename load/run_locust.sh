#!/usr/bin/env bash
# Runs one Locust experiment against ShopSphere on Minikube (CSC418, FA23-BCT-028).
#   bash load/run_locust.sh run1-hpa-off
#   bash load/run_locust.sh run2-hpa-on
# The Locust web UI is live on http://<EC2-IP>:8089 while it runs; the test starts
# by itself, follows the StepLoad shape in load/locustfile.py (5 -> 10 -> 20 -> 30
# users, ~5.5 min) and quits. Reports land in load/results/<label>.*
set -euo pipefail

LABEL=${1:?usage: run_locust.sh <label>}
cd "$(dirname "$0")/.."
NODE_IP=$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
mkdir -p load/results && chmod 777 load/results

echo "== Test data: reset stock so every run starts from the same state (no out-of-stock rejections) =="
kubectl -n shopsphere exec deploy/postgres -- psql -U shop -d shopdb -c "UPDATE products SET stock = 1000;"

echo "== Cluster state before '$LABEL' =="
kubectl -n shopsphere get hpa
kubectl -n shopsphere get deploy

echo "== Starting Locust '$LABEL' (web UI: http://<EC2-IP>:8089) =="
docker run --rm --name "locust-$LABEL" --network host \
  -v "$PWD/load:/mnt/locust" \
  locustio/locust \
  -f /mnt/locust/locustfile.py --host "http://$NODE_IP:30080" \
  --autostart --autoquit 10 \
  --html "/mnt/locust/results/$LABEL.html" \
  --csv "/mnt/locust/results/$LABEL" --csv-full-history

echo "== Finished. Reports: =="
ls -la load/results/ | grep "$LABEL"
echo "== Cluster state after '$LABEL' =="
kubectl -n shopsphere get hpa
kubectl -n shopsphere get deploy
