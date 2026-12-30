#!/usr/bin/env python3
import argparse
import csv
import math
import random
from autoscaler import TrendAutoscaler
def make_trace(n=120, seed=1):
    random.seed(seed)
    trace = []
    for t in range(n):
        base = 40 + 10 * math.sin(t / 5)
        spike = 300 if (20 <= t <= 35 or 70 <= t <= 80) else 0
        noise = random.uniform(-5, 5)
        trace.append(round(max(0.0, base + spike + noise), 1))
    return trace
def load_trace(path):
    with open(path, newline="") as f:
        return [float(r["rps"]) for r in csv.DictReader(f)]
def prediction_error(trace, horizon=2):
    s = TrendAutoscaler(forecast_horizon=horizon)
    errors = []
    for i, rps in enumerate(trace):
        _, info = s.decide(rps)
        if i + horizon < len(trace):
            errors.append(abs(info["predicted"] - trace[i + horizon]))
    return sum(errors) / len(errors) if errors else 0.0
#runs the scaler over the trace, returns corrections as well as the total podseconds
def replay(trace, cost_aware):
    s = TrendAutoscaler(cost_aware=cost_aware)
    corrections = 0
    pod_seconds = 0
    for rps in trace:
        replicas, info = s.decide(rps)
        if info["trend_corrected"]:
            corrections += 1
        pod_seconds += replicas
    return corrections, pod_seconds
def main():
    p = argparse.ArgumentParser(description="offline validation of the scaler")
    p.add_argument("--trace", help="csv with an 'rps' column (default: synthetic)")
    args = p.parse_args()

    trace = load_trace(args.trace) if args.trace else make_trace()
    mae = prediction_error(trace)
    corr, pods_ca = replay(trace, cost_aware=True)
    _, pods_no = replay(trace, cost_aware=False)
    saving = 100 * (pods_no - pods_ca) / pods_no if pods_no else 0.0

    print(f"samples:                 {len(trace)}")
    print(f"prediction MAE:          {mae:.1f} rps")
    print(f"trend corrections:       {corr}")


    print(f"pod-seconds cost-aware:  {pods_ca}")
    print(f"pod-seconds plain:       {pods_no}")
    print(f"cost-aware saves:        {saving:.1f}% pod-seconds")

if __name__ == "__main__":
    main()
