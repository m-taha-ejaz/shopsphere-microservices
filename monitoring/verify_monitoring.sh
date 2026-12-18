#!/usr/bin/env bash
# Verifies the monitoring stack end to end (used by Jenkins stage 7, can be run by hand).
#   GF_USER=... GF_PASS=... bash monitoring/verify_monitoring.sh
# CSC418 DevOps lab project - Muhammad Taha Ejaz (FA23-BCT-028)
set -euo pipefail

NODE_IP=$(kubectl get nodes -o jsonpath='{.items[0].status.addresses[?(@.type=="InternalIP")].address}')
PROM="http://$NODE_IP:30090"
GRAFANA="http://$NODE_IP:30030"

# run a PromQL query and print "label=value ... -> number" lines
promql() {
  curl -sf --max-time 10 "$PROM/api/v1/query" --data-urlencode "query=$1" | python3 -c '
import json, sys
try:
    res = json.load(sys.stdin)["data"]["result"]
except Exception:
    res = []
for r in res:
    labels = " ".join("%s=%s" % kv for kv in sorted(r["metric"].items()) if kv[0] != "__name__")
    print("%s -> %s" % (labels or "value", r["value"][1]))
' || true
}

echo "================ Prometheus: waiting for the ShopSphere targets ================"
APPS_UP=0
for i in $(seq 1 30); do
  APPS_UP=$(promql 'count(sum by (app) (up{namespace="shopsphere"}) > 0)' | awk '{print $NF}')
  APPS_UP=${APPS_UP:-0}
  echo "attempt $i: services with a healthy scrape target: $APPS_UP/4"
  [ "$APPS_UP" -ge 4 ] && break
  sleep 10
done
echo "--- scrape targets per service (pods UP) ---"
promql 'sum by (app) (up{namespace="shopsphere"})'
echo "--- Kubernetes metrics are flowing too ---"
promql 'count(kube_deployment_status_replicas_available{namespace="shopsphere"})' | sed 's/^/deployments tracked by kube-state-metrics: /'
promql 'count(container_cpu_usage_seconds_total{namespace="shopsphere", container!="", container!="POD"})' | sed 's/^/containers with cAdvisor CPU metrics: /'
promql 'count(node_memory_MemAvailable_bytes)' | sed 's/^/nodes reported by node-exporter: /'
echo "--- ShopSphere alert rules loaded ---"
curl -sf --max-time 10 "$PROM/api/v1/rules" | python3 -c '
import json, sys
groups = json.load(sys.stdin)["data"]["groups"]
mine = [g for g in groups if g["name"].startswith("shopsphere")]
for g in mine:
    print(g["name"] + ": " + ", ".join(r["name"] for r in g["rules"]))
print("total rule groups in Prometheus: %d" % len(groups))
' || true
[ "$APPS_UP" -ge 4 ] || { echo "Prometheus is not scraping all 4 services"; exit 1; }

echo "================ Grafana ================"
for i in $(seq 1 20); do
  curl -sf --max-time 5 "$GRAFANA/api/health" && echo && break
  echo "waiting for Grafana ($i)..."; sleep 6
done
echo "--- data sources ---"
curl -sf -u "$GF_USER:$GF_PASS" "$GRAFANA/api/datasources" | python3 -c '
import json, sys
for d in json.load(sys.stdin):
    print("%-15s type=%-12s url=%s default=%s" % (d["name"], d["type"], d["url"], d.get("isDefault")))
' || true
echo "--- ShopSphere dashboard (provisioned from monitoring/k8s/30-grafana-dashboard-shopsphere.yaml) ---"
FOUND=""
for i in $(seq 1 20); do
  FOUND=$(curl -sf -u "$GF_USER:$GF_PASS" "$GRAFANA/api/search?query=ShopSphere" | python3 -c '
import json, sys
for d in json.load(sys.stdin):
    print("%s  (folder: %s, url: %s)" % (d["title"], d.get("folderTitle", "General"), d["url"]))
' || true)
  [ -n "$FOUND" ] && break
  echo "waiting for the dashboard sidecar ($i)..."; sleep 6
done
echo "$FOUND"
[ -n "$FOUND" ] || { echo "ShopSphere dashboard not found in Grafana"; exit 1; }

echo "================ Node capacity after adding monitoring ================"
kubectl describe node | sed -n '/Allocated resources/,/Events/p' | head -8

echo
echo "Prometheus : http://<EC2-public-IP>:9090   (nginx -> $PROM)"
echo "Grafana    : http://<EC2-public-IP>:3000   (nginx -> $GRAFANA)"
