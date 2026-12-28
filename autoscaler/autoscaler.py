#!/usr/bin/env python3

import argparse
import collections
import csv
import datetime
import math
import time
class TrendAutoscaler:
    def __init__(
            self,
            target_rps_per_pod=50.0,
            min_replicas=1,
            max_replicas=10,  #safetyceiling
            window=6,
            forecast_horizon=2,
            cost_aware=True,
    ):
        self.target_rps_per_pod = target_rps_per_pod
        self.min_replicas = min_replicas
        self.max_replicas = max_replicas
        self.window = window
        self.forecast_horizon = forecast_horizon
        self.cost_aware = cost_aware
        self.history = collections.deque(maxlen=window)
        self.current_replicas = min_replicas
    #predictng the short term load
    def _linear_forecast(self):
        n = len(self.history)
        if n < 2:
            #dont have enough info yet hence using latest value
            return (self.history[-1] if self.history else 0.0), 0.0
        xs = list(range(n))
        ys = list(self.history)
        mean_x = sum(xs) / n
        mean_y = sum(ys) / n
        denom = sum((x - mean_x) ** 2 for x in xs)
        slope = 0.0 if denom == 0 else sum(
            (xs[i] - mean_x) * (ys[i] - mean_y) for i in range(n)
        ) / denom
        intercept = mean_y - slope * mean_x


        predicted = intercept + slope * (n - 1 + self.forecast_horizon)
        return max(0.0, predicted), slope

    def _apply_trend_detection(self, current_rps, predicted_rps, slope):
        predicted_change = predicted_rps - current_rps
        if predicted_change * slope < 0 and abs(slope) > 1.0:
            corrected = current_rps + slope * self.forecast_horizon
            return max(0.0, corrected), True
        return predicted_rps, False
    # load to replica count, with the costaware policy
    def _plan_replicas(self, predicted_rps):
        desired = math.ceil(predicted_rps / self.target_rps_per_pod)
        desired = max(self.min_replicas, min(self.max_replicas, desired))
        if not self.cost_aware and desired < self.current_replicas:
            desired = self.current_replicas - 1
        return desired

    #one full MAPE cycle (pure function of the input RPS)
    def decide(self, current_rps):
        self.history.append(current_rps)                      # Monitor
        predicted, slope = self._linear_forecast()            # Analyse (1)
        predicted, corrected = self._apply_trend_detection(   # Analyse (2)
            current_rps, predicted, slope
        )
        desired = self._plan_replicas(predicted)              # Plan
        info = {
            "rps": round(current_rps, 1),
            "predicted": round(predicted, 1),
            "slope": round(slope, 1),
            "trend_corrected": corrected,
            "replicas": desired,
        }
        self.current_replicas = desired
        return desired, info
class StubWorld:
    """Fake traffic + fake cluster, so the loop runs with no dependencies."""
    def __init__(self):
        self.t = 0
    def get_rps(self):
        # calm baseline, then a sharp spike around t=8..14, then calm again
        import math as _m
        base = 30 + 10 * _m.sin(self.t / 3)
        spike = 320 if 8 <= self.t <= 14 else 0
        self.t += 1
        return max(0.0, base + spike)
    def set_replicas(self, n):
        pass  # nothing real to scale


class ClusterWorld:
    """Real mode: RPS from Prometheus, replicas via the Kubernetes API."""
    def __init__(self, prometheus_url, deployment, namespace, promql):
        import urllib.parse
        import urllib.request
        from kubernetes import client, config
        self._parse = urllib.parse
        self._request = urllib.request
        self.prometheus_url = prometheus_url.rstrip("/")
        self.deployment = deployment
        self.namespace = namespace
        self.promql = promql
        try:
            config.load_incluster_config()
        except Exception:
            config.load_kube_config()
        self.apps = client.AppsV1Api()
    def get_rps(self):
        q = self._parse.urlencode({"query": self.promql})
        url = f"{self.prometheus_url}/api/v1/query?{q}"
        with self._request.urlopen(url, timeout=5) as r:
            import json
            data = json.load(r)
        results = data.get("data", {}).get("result", [])
        return float(results[0]["value"][1]) if results else 0.0

    def set_replicas(self, n):
        self.apps.patch_namespaced_deployment_scale(
            name=self.deployment,
            namespace=self.namespace,
            body={"spec": {"replicas": n}},
        )

#writes each decision to a csv so the dashboard and evaluation can read it
class DecisionLog:
    FIELDS = ["timestamp", "rps", "predicted", "slope",
              "trend_corrected", "replicas"]
    def __init__(self, path):
        self.path = path
        self._file = None
        self._writer = None
        if path:
            self._file = open(path, "w", newline="")
            self._writer = csv.DictWriter(self._file, fieldnames=self.FIELDS)
            self._writer.writeheader()
            self._file.flush()
    #one row per decision
    def record(self, info):
        if not self._writer:
            return
        row = {
            "timestamp": datetime.datetime.now().isoformat(timespec="seconds"),
            "rps": info["rps"],
            "predicted": info["predicted"],
            "slope": info["slope"],
            "trend_corrected": info["trend_corrected"],
            "replicas": info["replicas"],
        }
        self._writer.writerow(row)
        self._file.flush()
    def close(self):
        if self._file:
            self._file.close()


def main():
    p = argparse.ArgumentParser(description="Trend-detection auto-scaler")
    p.add_argument("--stub", action="store_true",
                   help="run with synthetic traffic, no cluster needed")
    p.add_argument("--interval", type=float, default=15.0)
    p.add_argument("--target-rps-per-pod", type=float, default=50.0)
    p.add_argument("--min-replicas", type=int, default=1)
    p.add_argument("--max-replicas", type=int, default=10)
    p.add_argument("--no-cost-aware", action="store_true",
                   help="disable fast scale-down (acts more like default HPA)")
    #csv of decisions for the dashboard and evaluation, use '' to turn off
    p.add_argument("--log-file", default="scaler_decisions.csv")
    # real-mode options:
    p.add_argument("--prometheus-url", default="http://localhost:9090")
    p.add_argument("--deployment", default="demo-app")
    p.add_argument("--namespace", default="default")
    p.add_argument("--promql",
                   default='sum(rate(http_requests_total[1m]))')
    args = p.parse_args()

    scaler = TrendAutoscaler(
        target_rps_per_pod=args.target_rps_per_pod,
        min_replicas=args.min_replicas,
        max_replicas=args.max_replicas,
        cost_aware=not args.no_cost_aware,
    )
    world = (StubWorld() if args.stub else
             ClusterWorld(args.prometheus_url, args.deployment,
                          args.namespace, args.promql))
    #opens the csv, None turns logging off
    log = DecisionLog(args.log_file or None)

    interval = 0.3 if args.stub else args.interval
    print(f"{'STUB' if args.stub else 'LIVE'} mode | "
          f"target {args.target_rps_per_pod} rps/pod | "
          f"replicas {args.min_replicas}-{args.max_replicas} | "
          f"cost-aware={not args.no_cost_aware}\n")
    print(f"{'rps':>7} {'pred':>7} {'slope':>7} {'corr':>5} {'pods':>5}")
    try:
        for _ in range(40) if args.stub else iter(int, 1):
            rps = world.get_rps()
            replicas, info = scaler.decide(rps)
            world.set_replicas(replicas)
            print(f"{info['rps']:>7} {info['predicted']:>7} "
                  f"{info['slope']:>7} {str(info['trend_corrected']):>5} "
                  f"{info['replicas']:>5}")
            #save this decision to the csv
            log.record(info)
            time.sleep(interval)
    except KeyboardInterrupt:
        print("\nstopped.")
    finally:
        log.close()

if __name__ == "__main__":
    main()