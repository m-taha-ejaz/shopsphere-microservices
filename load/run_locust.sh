#!/usr/bin/env bash
# Runs one Locust experiment against ShopSphere on Minikube (CSC418, FA23-BCT-028).
#   bash load/run_locust.sh <label> [light|heavy]
#     light : /insights work 40 000,  steps 5/10/20/30 users      (experiment A)
#     heavy : /insights work 120 000, steps 5/15/30/45 users      (experiment B, CPU-bound)
# The Locust web UI is live on http://<EC2-IP>:8089 while it runs; the test starts
# by itself, follows the step shape in load/locustfile.py (~5.5 min) and quits.
# Reports land in load/results/<label>.*
set -euo pipefail

LABEL=${1:?usage: run_locust.sh <label> [light|heavy]}
PROFILE=${2:-light}
case "$PROFILE" in
  light) INSIGHT_WORK=40000;  STEPS="5:60,10:60,20:90,30:120" ;;
  heavy) INSIGHT_WORK=120000; STEPS="5:60,15:60,30:90,45:120" ;;
  *) echo "profile must be light or heavy"; exit 1 ;;
esac
cd "$(dirname "$0")/.."
NODE_IP=$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
mkdir -p load/results && chmod 777 load/results

echo "== Test data: identical starting state for every run =="
# remove what earlier Locust runs created (pages listing users/orders grow with it),
# and give every product plenty of stock so no order is rejected
kubectl -n shopsphere exec deploy/postgres -- psql -U shop -d shopdb -c "
  DELETE FROM orders WHERE user_name LIKE 'Locust %';
  DELETE FROM users  WHERE email LIKE 'locust-%@test.local';
  UPDATE products SET stock = 1000;
  SELECT (SELECT count(*) FROM users) AS users, (SELECT count(*) FROM orders) AS orders,
         (SELECT min(stock) FROM products) AS min_stock;"

echo "== Cluster state before '$LABEL' (profile: $PROFILE, insight work $INSIGHT_WORK, steps $STEPS) =="
kubectl -n shopsphere get hpa
kubectl -n shopsphere get deploy

echo "== Starting Locust '$LABEL' (web UI: http://<EC2-IP>:8089) =="
docker run --rm --name "locust-$LABEL" --network host \
  -e INSIGHT_WORK="$INSIGHT_WORK" -e STEPS="$STEPS" \
  -v "$PWD/load:/mnt/locust" \
  locustio/locust \
  -f /mnt/locust/locustfile.py --host "http://$NODE_IP:30080" \
  --autostart --autoquit 10 \
  --html "/mnt/locust/results/$LABEL.html" \
  --csv "/mnt/locust/results/$LABEL" --csv-full-history || true   # exit code 1 = some requests failed

echo "== Finished. Reports: =="
ls -la load/results/ | grep "$LABEL"
echo "== Cluster state after '$LABEL' =="
kubectl -n shopsphere get hpa
kubectl -n shopsphere get deploy
