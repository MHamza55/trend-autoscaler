#!/usr/bin/env python3

#GET /work?ms=50   does ~ms of CPU work, so load testing raises CPU aswell as latency
#GET /healthz   livenesss probe
#GET /metrics        Prometheus metrics (http_requests_total, latency histogram)

import time
from flask import Flask, request
from prometheus_client import Counter, Histogram, make_wsgi_app
from werkzeug.middleware.dispatcher import DispatcherMiddleware

app = Flask(__name__)
REQS = Counter("http_requests_total", "Total HTTP requests", ["endpoint"])
LAT = Histogram("http_request_latency_seconds", "Request latency", ["endpoint"])

@app.get("/work")
def work():
    ms = int(request.args.get("ms", 50))
    with LAT.labels("/work").time():
        REQS.labels("/work").inc()
        # busy-wait to simulate CPU worki (so the pod's CPU actually rises)
        end = time.time() + ms / 1000.0
        x = 0
        while time.time() < end:
            x += 1
    return {"did_work_ms": ms, "iterations": x}
@app.get("/healthz")
def healthz():
    return {"status": "ok"}
# expose /metrics for Prometheus to scrape
app.wsgi_app = DispatcherMiddleware(app.wsgi_app, {"/metrics": make_wsgi_app()})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
