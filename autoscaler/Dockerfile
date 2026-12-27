# Containerises the auto-scaler so it can run as a podinside the cluster
# Deployment in k8s/autoscaler-deployment.yaml willrun it.

FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY autoscaler.py .

ENTRYPOINT ["python", "autoscaler.py"]
