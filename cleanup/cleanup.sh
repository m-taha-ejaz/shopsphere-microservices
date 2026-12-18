#!/usr/bin/env bash
# Cleanup stage (Jenkins stage 8) - removes everything the pipeline created.
#   bash cleanup/cleanup.sh
# 1. Docker   : ShopSphere containers + locally built ShopSphere images
# 2. App      : HPAs, Deployments, Services, ConfigMap/Secret, PVC, namespace
# 3. Storage  : PersistentVolume + the PostgreSQL data it left on the node
# 4. Monitoring: kube-prometheus-stack release, namespace and its CRDs
# Ends with a verification that nothing is left. Safe to run twice.
# CSC418 DevOps lab project - Muhammad Taha Ejaz (FA23-BCT-028)
set -uo pipefail

APP_NS=shopsphere
MON_NS=monitoring
IMAGE_RE='/shopsphere-(frontend|user-service|product-service|order-service)$'
step() { echo; echo "================ $* ================"; }

app_containers() {
  # containers started from ShopSphere images, plus any CI compose project left behind
  { docker ps -a --format '{{.ID}} {{.Image}}' | awk -v re="$IMAGE_RE" '{split($2,a,":"); if (a[1] ~ re) print $1}'
    docker ps -a --filter 'label=com.docker.compose.project' --format '{{.ID}} {{.Label "com.docker.compose.project"}}' \
      | awk '$2 ~ /^shopsphere/ {print $1}'
  } | sort -u
}
app_images() {
  docker images --format '{{.Repository}}:{{.Tag}} {{.ID}}' | awk -v re="$IMAGE_RE" '{split($1,a,":"); if (a[1] ~ re) print $1}'
}

# ---------------------------------------------------------------- 1. Docker
step "1. Docker containers and images (before)"
echo "ShopSphere containers: $(app_containers | wc -l)"
echo "ShopSphere images:"; app_images | sed 's/^/  /'
echo "Images on host: $(docker images -q | wc -l), disk: $(docker system df --format '{{.Type}} {{.Size}}' | head -1)"

CONTAINERS=$(app_containers)
if [ -n "$CONTAINERS" ]; then docker rm -f $CONTAINERS; else echo "no ShopSphere containers running"; fi
IMAGES=$(app_images)
if [ -n "$IMAGES" ]; then docker rmi -f $IMAGES | tail -5; echo "... removed $(echo "$IMAGES" | wc -l) image tags"; fi
docker image prune -f > /dev/null      # dangling layers left by old builds

# ---------------------------------------------------------------- 2. Application
step "2. Kubernetes application resources (before)"
kubectl -n "$APP_NS" get hpa,deploy,svc,pvc,cm,secret 2>/dev/null || echo "namespace $APP_NS not found"

kubectl -n "$APP_NS" delete hpa --all --ignore-not-found
kubectl -n "$APP_NS" delete deployment --all --ignore-not-found --wait=true --timeout=120s
kubectl -n "$APP_NS" delete service --all --ignore-not-found
kubectl -n "$APP_NS" delete pvc --all --ignore-not-found --wait=true --timeout=60s
kubectl -n "$APP_NS" delete configmap,secret -l app.kubernetes.io/part-of=shopsphere --ignore-not-found
kubectl delete namespace "$APP_NS" --ignore-not-found --wait=true --timeout=180s

# ---------------------------------------------------------------- 3. Storage
step "3. Persistent storage"
kubectl get pv shopsphere-postgres-pv 2>/dev/null || true
kubectl delete pv shopsphere-postgres-pv --ignore-not-found --wait=true --timeout=60s
# The PV used reclaimPolicy Retain, so the database files are still on the node: remove them too.
kubectl delete -f cleanup/wipe-postgres-data.yaml --ignore-not-found > /dev/null
kubectl apply -f cleanup/wipe-postgres-data.yaml
kubectl wait --for=jsonpath='{.status.phase}'=Succeeded pod/shopsphere-storage-wipe -n default --timeout=120s \
  && kubectl logs -n default shopsphere-storage-wipe
kubectl delete -f cleanup/wipe-postgres-data.yaml --ignore-not-found

# ---------------------------------------------------------------- 4. Monitoring
step "4. Prometheus and Grafana (kube-prometheus-stack)"
helm -n "$MON_NS" list 2>/dev/null || true
# Order matters: the operator puts finalizers on its custom resources (Prometheus, ...).
# Delete those resources FIRST, while the operator is still running to release them;
# uninstalling the operator first leaves them stuck and the namespace never terminates.
kubectl delete -f monitoring/k8s/ --ignore-not-found --timeout=60s
for kind in prometheuses alertmanagers thanosrulers prometheusagents; do
  kubectl get crd "$kind.monitoring.coreos.com" >/dev/null 2>&1 &&
    kubectl -n "$MON_NS" delete "$kind.monitoring.coreos.com" --all --ignore-not-found --timeout=120s
done
if helm -n "$MON_NS" status monitoring >/dev/null 2>&1; then
  helm -n "$MON_NS" uninstall monitoring --wait --timeout 5m
else
  echo "release 'monitoring' not installed"
fi
# Safety net: if anything still carries a finalizer (operator already gone), release it
for crd in $(kubectl get crd -o name | grep 'monitoring.coreos.com' | cut -d/ -f2); do
  kubectl get "$crd" -A -o jsonpath='{range .items[*]}{.metadata.namespace}{" "}{.metadata.name}{"\n"}{end}' 2>/dev/null |
  while read -r ns name; do
    [ -n "$name" ] && kubectl -n "$ns" patch "$crd" "$name" --type merge -p '{"metadata":{"finalizers":null}}'
  done
done
kubectl delete namespace "$MON_NS" --ignore-not-found --wait=true --timeout=180s
# Helm never deletes CRDs; remove the Prometheus Operator CRDs so nothing of the stack remains
CRDS=$(kubectl get crd -o name | grep 'monitoring.coreos.com' || true)
if [ -n "$CRDS" ]; then kubectl delete $CRDS --timeout=120s; else echo "no monitoring CRDs left"; fi

# ---------------------------------------------------------------- verify
step "5. Verification - nothing of ShopSphere should be left"
FAIL=0
check() {  # check <description> <command producing leftovers>
  local left; left=$(eval "$2" 2>/dev/null | sed '/^$/d')
  if [ -z "$left" ]; then echo "[OK]   $1: none"; else echo "[LEFT] $1:"; echo "$left" | sed 's/^/         /'; FAIL=1; fi
}
check "ShopSphere containers"          "app_containers"
check "ShopSphere images"              "app_images"
check "namespace $APP_NS"              "kubectl get ns $APP_NS -o name"
check "namespace $MON_NS"              "kubectl get ns $MON_NS -o name"
check "PersistentVolume"               "kubectl get pv shopsphere-postgres-pv -o name"
check "Helm releases"                  "helm list -A -q"
check "Prometheus Operator CRDs"       "kubectl get crd -o name | grep monitoring.coreos.com"
check "ShopSphere pods (all namespaces)" "kubectl get pods -A -l app.kubernetes.io/part-of=shopsphere -o name"
echo
kubectl get ns
docker images | head -15
[ "$FAIL" -eq 0 ] && echo "CLEANUP COMPLETE - environment is back to a clean Minikube." || { echo "Some resources were not removed"; exit 1; }
