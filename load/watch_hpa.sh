#!/usr/bin/env bash
# Records HPA CPU utilisation and replica counts every 10 seconds.
# ShopSphere - CSC418 Lab Project - Muhammad Taha Ejaz (FA23-BCT-028)
#
#   bash load/watch_hpa.sh                 # prints and appends to hpa-watch.log
#   bash load/watch_hpa.sh my-run.log      # custom log file
# Stop with Ctrl+C.
NS=shopsphere
OUT="${1:-hpa-watch.log}"
INTERVAL=10

printf "%-8s | %-16s | %-13s | %-9s | %-12s\n" "TIME" "DEPLOYMENT" "CPU now/target" "REPLICAS" "PODS READY" | tee -a "$OUT"
printf -- "---------+------------------+---------------+-----------+-------------\n" | tee -a "$OUT"

while true; do
  NOW=$(date +%H:%M:%S)
  for D in product-service frontend; do
    CPU=$(kubectl -n "$NS" get hpa "$D" -o jsonpath='{.status.currentMetrics[0].resource.current.averageUtilization}' 2>/dev/null)
    TARGET=$(kubectl -n "$NS" get hpa "$D" -o jsonpath='{.spec.metrics[0].resource.target.averageUtilization}' 2>/dev/null)
    CUR=$(kubectl -n "$NS" get hpa "$D" -o jsonpath='{.status.currentReplicas}' 2>/dev/null)
    DES=$(kubectl -n "$NS" get hpa "$D" -o jsonpath='{.status.desiredReplicas}' 2>/dev/null)
    READY=$(kubectl -n "$NS" get deploy "$D" -o jsonpath='{.status.readyReplicas}' 2>/dev/null)
    printf "%-8s | %-16s | %13s | %-9s | %-12s\n" "$NOW" "$D" "${CPU:-?}% / ${TARGET}%" "${CUR}->${DES}" "${READY:-0}" | tee -a "$OUT"
  done
  sleep "$INTERVAL"
done
