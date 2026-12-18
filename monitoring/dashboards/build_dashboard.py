#!/usr/bin/env python3
"""Generates the ShopSphere Grafana dashboard as code (CSC418, FA23-BCT-028).

    python monitoring/dashboards/build_dashboard.py

Writes monitoring/k8s/30-grafana-dashboard-shopsphere.yaml: a ConfigMap labelled
grafana_dashboard=1, which Grafana's sidecar loads automatically. Edit the panels
here, re-run, commit - the pipeline applies it. Standard library only.
"""
import json
from pathlib import Path

NS = 'namespace="shopsphere"'
APP_PODS = f'{NS}, container!="", container!="POD"'
REAL = 'url_rule!~"/health|/ready|/metrics"'
# derive the app name from a pod name such as product-service-76cf9599ff-s6d5l
APP_FROM_POD = '"app", "$1", "pod", "(.+)-[a-z0-9]{8,10}-[a-z0-9]{5}"'
DS = {"type": "prometheus", "uid": "${datasource}"}

panels = []
_next_id = [1]


def _id():
    _next_id[0] += 1
    return _next_id[0]


def row(title, y):
    panels.append({"type": "row", "title": title, "id": _id(), "collapsed": False,
                   "gridPos": {"h": 1, "w": 24, "x": 0, "y": y}, "panels": []})


def stat(title, expr, x, y, unit="none", decimals=None, thresholds=None, desc="", no_value="0"):
    steps = thresholds or [{"color": "green", "value": None}]
    p = {"type": "stat", "title": title, "id": _id(), "datasource": DS, "description": desc,
         "gridPos": {"h": 4, "w": 4, "x": x, "y": y},
         "targets": [{"refId": "A", "expr": expr, "instant": True, "datasource": DS}],
         "options": {"reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
                     "colorMode": "background", "graphMode": "none", "textMode": "value",
                     "justifyMode": "center"},
         "fieldConfig": {"defaults": {"unit": unit, "noValue": no_value,
                                      "thresholds": {"mode": "absolute", "steps": steps}},
                         "overrides": []}}
    if decimals is not None:
        p["fieldConfig"]["defaults"]["decimals"] = decimals
    panels.append(p)


def series(title, targets, x, y, w=8, h=8, unit="none", desc="", stack=False, minimum=0,
           thresholds_line=None, draw="line"):
    custom = {"drawStyle": draw, "lineWidth": 2, "fillOpacity": 10 if not stack else 35,
              "showPoints": "never", "spanNulls": True,
              "stacking": {"mode": "normal" if stack else "none", "group": "A"}}
    defaults = {"unit": unit, "min": minimum, "custom": custom,
                "thresholds": {"mode": "absolute", "steps": [{"color": "green", "value": None}]}}
    if thresholds_line is not None:
        defaults["custom"]["thresholdsStyle"] = {"mode": "dashed"}
        defaults["thresholds"]["steps"].append({"color": "red", "value": thresholds_line})
    panels.append({
        "type": "timeseries", "title": title, "id": _id(), "datasource": DS, "description": desc,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [{"refId": chr(65 + i), "expr": e, "legendFormat": lf, "datasource": DS}
                    for i, (e, lf) in enumerate(targets)],
        "options": {"legend": {"displayMode": "table", "placement": "bottom",
                               "calcs": ["lastNotNull", "max"]},
                    "tooltip": {"mode": "multi", "sort": "desc"}},
        "fieldConfig": {"defaults": defaults, "overrides": []}})


def table(title, expr, x, y, w=8, h=8, desc=""):
    panels.append({
        "type": "table", "title": title, "id": _id(), "datasource": DS, "description": desc,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "targets": [{"refId": "A", "expr": expr, "instant": True, "format": "table", "datasource": DS}],
        "transformations": [{"id": "organize", "options": {
            "excludeByName": {"Time": True},
            "renameByName": {"app": "Service", "version": "Version", "Value": "Pods"}}}],
        "fieldConfig": {"defaults": {}, "overrides": []}, "options": {"showHeader": True}})


# ---------------------------------------------------------------- overview
row("Overview - is the application healthy?", 0)
stat("Services up (of 4)", f'count(sum by (app) (up{{{NS}}}) > 0) or vector(0)', 0, 1,
     thresholds=[{"color": "red", "value": None}, {"color": "orange", "value": 3},
                 {"color": "green", "value": 4}],
     desc="Services with at least one pod answering Prometheus scrapes")
stat("Ready application pods", f'sum(kube_pod_status_ready{{{NS}, condition="true"}})', 4, 1,
     desc="Pods passing their readiness probe (includes postgres)")
stat("Frontend requests / s", f'sum(shopsphere:http_requests:rate1m{{app="frontend"}}) or vector(0)',
     8, 1, unit="reqps", decimals=1, desc="User-facing throughput (probe traffic excluded)")
stat("Frontend p95 response time", 'shopsphere:http_latency_p95:2m{app="frontend"}', 12, 1, unit="s",
     decimals=3, thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 0.5},
                             {"color": "red", "value": 1}],
     no_value="idle", desc="No value means no user traffic in the last 2 minutes")
stat("Frontend 5xx error rate",
     f'100 * (sum(rate(flask_http_request_duration_seconds_count{{{NS}, app="frontend", status=~"5.."}}[5m])) or vector(0))'
     f' / sum(rate(flask_http_request_duration_seconds_count{{{NS}, app="frontend"}}[5m]))',
     16, 1, unit="percent", decimals=2,
     thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 1},
                 {"color": "red", "value": 5}])
stat("Container restarts (last 1 h)",
     f'sum(round(increase(kube_pod_container_status_restarts_total{{{NS}}}[1h])))', 20, 1,
     thresholds=[{"color": "green", "value": None}, {"color": "orange", "value": 1}],
     desc="Crashes or liveness-probe failures in the shopsphere namespace")

# ---------------------------------------------------------------- traffic
row("Application performance (Flask metrics)", 5)
series("Request throughput by service",
       [(f'sum by (app) (rate(flask_http_request_duration_seconds_count{{{NS}, {REAL}}}[1m]))', "{{app}}")],
       0, 6, unit="reqps", desc="Requests per second, health/readiness probes excluded")
series("Response time p95 by service",
       [(f'histogram_quantile(0.95, sum by (le, app) (rate(flask_http_request_duration_seconds_bucket{{{NS}, {REAL}}}[2m])))',
         "{{app}} p95")],
       8, 6, unit="s", thresholds_line=1)
series("HTTP 5xx errors by service",
       [(f'sum by (app) (rate(flask_http_request_duration_seconds_count{{{NS}, status=~"5.."}}[1m]))', "{{app}}")],
       16, 6, unit="reqps")

# ---------------------------------------------------------------- resources
row("Resource utilisation (cAdvisor via kubelet)", 14)
series("CPU usage by pod",
       [(f'sum by (pod) (rate(container_cpu_usage_seconds_total{{{APP_PODS}}}[1m]))', "{{pod}}")],
       0, 15, unit="cores")
series("CPU usage as % of request (what the HPA sees)",
       [(f'100 * sum by (app) (label_replace(rate(container_cpu_usage_seconds_total{{{APP_PODS}}}[1m]), {APP_FROM_POD}))'
         f' / sum by (app) (label_replace(kube_pod_container_resource_requests{{{NS}, resource="cpu"}}, {APP_FROM_POD}))',
         "{{app}}")],
       8, 15, unit="percent", thresholds_line=60,
       desc="Average over all pods of the app. Dashed line: product-service HPA target (60 %)")
series("Memory working set by pod",
       [(f'sum by (pod) (container_memory_working_set_bytes{{{APP_PODS}}})', "{{pod}}")],
       16, 15, unit="bytes")

# ---------------------------------------------------------------- scaling
row("Replicas and autoscaling", 23)
series("HPA replicas: current / desired / max",
       [(f'kube_horizontalpodautoscaler_status_current_replicas{{{NS}}}', "{{horizontalpodautoscaler}} current"),
        (f'kube_horizontalpodautoscaler_status_desired_replicas{{{NS}}}', "{{horizontalpodautoscaler}} desired"),
        (f'kube_horizontalpodautoscaler_spec_max_replicas{{{NS}}}', "{{horizontalpodautoscaler}} max")],
       0, 24, w=12)
series("Available replicas per deployment",
       [(f'kube_deployment_status_replicas_available{{{NS}}}', "{{deployment}}")],
       12, 24, w=12, stack=True, draw="line")

# ---------------------------------------------------------------- availability
row("Availability, restarts and versions", 32)
series("Container restarts (cumulative)",
       [(f'sum by (pod) (kube_pod_container_status_restarts_total{{{NS}}})', "{{pod}}")], 0, 33)
series("Pods not ready",
       [(f'sum by (pod) (kube_pod_status_ready{{{NS}, condition!="true"}}) > 0', "{{pod}}"),
        (f'count(kube_pod_status_phase{{{NS}, phase=~"Pending|Failed|Unknown"}} == 1) or vector(0)',
         "pods Pending/Failed")],
       8, 33, desc="0 means every pod is serving traffic")
table("Deployed versions", f'count by (app, version) (app_info{{{NS}}})', 16, 33,
      desc="Version reported by each service's /metrics (app_info)")

# ---------------------------------------------------------------- business
row("Business metrics (custom application metrics)", 41)
series("Orders created per minute by outcome",
       [(f'sum by (outcome) (rate(orders_created_total{{{NS}}}[5m])) * 60', "{{outcome}}")], 0, 42)
series("Users registered per minute",
       [(f'sum(rate(users_created_total{{{NS}}}[5m])) * 60', "users")], 8, 42)
series("Insight computation time p95 (product-service)",
       [(f'histogram_quantile(0.95, sum by (le) (rate(insight_computation_seconds_bucket{{{NS}}}[2m])))',
         "p95")], 16, 42, unit="s")

dashboard = {
    "uid": "shopsphere-overview",
    "title": "ShopSphere - Application & Kubernetes Monitoring (Muhammad Taha Ejaz, FA23-BCT-028)",
    "description": "CSC418 DevOps lab project. Prometheus metrics from the 4 ShopSphere services, "
                   "kube-state-metrics and cAdvisor.",
    "tags": ["shopsphere", "csc418", "FA23-BCT-028"],
    "timezone": "browser", "editable": True, "graphTooltip": 1,
    "time": {"from": "now-30m", "to": "now"}, "refresh": "10s",
    "schemaVersion": 39, "version": 1,
    "templating": {"list": [{"name": "datasource", "label": "Data source", "type": "datasource",
                             "query": "prometheus", "current": {}, "hide": 0}]},
    "annotations": {"list": []},
    "panels": panels,
}

root = Path(__file__).resolve().parents[1]
out = root / "k8s" / "30-grafana-dashboard-shopsphere.yaml"
body = json.dumps(dashboard, indent=2)
yaml = (
    "# GENERATED by monitoring/dashboards/build_dashboard.py - edit that file, not this one.\n"
    "# Grafana's sidecar loads ConfigMaps labelled grafana_dashboard=1 as dashboards.\n"
    "apiVersion: v1\nkind: ConfigMap\nmetadata:\n  name: grafana-dashboard-shopsphere\n"
    "  namespace: monitoring\n  labels:\n    grafana_dashboard: \"1\"\n"
    "    app.kubernetes.io/part-of: shopsphere\n  annotations:\n    grafana_folder: ShopSphere\n"
    "data:\n  shopsphere-overview.json: |\n" + "\n".join("    " + line for line in body.splitlines()) + "\n"
)
out.write_text(yaml, encoding="utf-8", newline="\n")
print(f"{len([p for p in panels if p['type'] != 'row'])} panels -> {out}")
