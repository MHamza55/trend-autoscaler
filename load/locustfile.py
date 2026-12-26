"""
Load generator. Creates the spiky high-concurrency traffic our project
is about, so we are ablei to watch either scaler react.

Run a steady load:
    locust -f locustfile.py --host http://localhost:8080 \
           --users 200 --spawn-rate 50 --headless -t 3m
Or use the web UI (no flags) and ramp users up/down by hand to make a spike:
    locust -f locustfile.py --host http://localhost:8080
"""
from locust import HttpUser, task, between


class WorkUser(HttpUser):
    wait_time = between(0.1, 0.5)

    @task
    def do_work(self):
        # each request costs ~50ms of CPU on the server
        self.client.get("/work?ms=50")
