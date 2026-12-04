# DevOps, DevSecOps CI/CD, IaC & Monitoring Guide

All DevOps assets live inside `devops/`, while the separated GitHub Actions CI & CD pipelines live in `.github/workflows/`:
- **CI Pipeline ([`ci.yml`](../.github/workflows/ci.yml))**: Runs on pushes/PRs (`SAST & Secret Scan`, `Dependency Vulnerability Scan`, `Integration & E2E Tests`, `IaC Validation & Security Scan`, and `Docker Build & Trivy Scan` for both frontend & backend).
- **CD Pipeline ([`cd.yml`](../.github/workflows/cd.yml))**: Triggers automatically via `workflow_run` **only after `DevSecOps CI Pipeline` succeeds on `main`**, publishing both verified images to GHCR (`multimodel-backend`, `multimodel-frontend`) and running the `production` rollout stage.

## Directory Structure
- `devops/docker/`
  - `Dockerfile.backend` -> image `multimodel-backend:latest` / container `multimodel-backend` (port `8000`)
  - `Dockerfile.frontend` + `nginx.conf` -> image `multimodel-frontend:latest` / container `multimodel-frontend` (port `8080`)
  - `docker-compose.yml` -> runs `multimodel-frontend`, `multimodel-backend`, `multimodel-prometheus`, `multimodel-grafana`
- `devops/k8s/` — Separate Kubernetes Deployments & Services for `multimodel-backend` and `multimodel-frontend`, plus ConfigMap, Secret template, PVC, and HPA
- `devops/terraform/` — AWS ECS Fargate + ECR + ALB + IAM + CloudWatch Terraform IaC
- `devops/monitoring/` — Prometheus scrape config and auto-provisioned Grafana dashboard

## 1. Run Locally with Docker Compose + Grafana
From the repository root:
```bash
docker compose -f devops/docker/docker-compose.yml up --build -d
```
- **Frontend (`multimodel-frontend`)**: `http://localhost:8080`
- **Backend API (`multimodel-backend`)**: `http://localhost:8000` (Swagger docs at `/docs`)
- **Prometheus (`multimodel-prometheus`)**: `http://localhost:9090`
- **Grafana (`multimodel-grafana`)**: `http://localhost:3000` (default `admin` / `admin`; dashboard **Multimodal RAG System Performance** is auto-provisioned)

## 2. Run Tests & Security Checks Locally
```powershell
.\venv\Scripts\python.exe -m unittest discover -s tests -v
```
With dev tools installed (`pip install -r requirements-dev.txt`):
```bash
pytest -v
ruff check app/ tests/
bandit -r app/ -ll
pip-audit -r requirements.txt
```

## 3. Deploy Infrastructure with Terraform
```bash
cd devops/terraform
terraform init
terraform plan \
  -var="vpc_id=vpc-xxx" \
  -var='public_subnet_ids=["subnet-a","subnet-b"]' \
  -var='private_subnet_ids=["subnet-c","subnet-d"]' \
  -var="groq_api_key_secret_arn=arn:aws:secretsmanager:..."
terraform apply
```

## 4. Deploy to Kubernetes
```bash
kubectl apply -f devops/k8s/namespace.yaml
kubectl apply -f devops/k8s/configmap.yaml
# Create secret from devops/k8s/secret.yaml.example with your GROQ_API_KEY
kubectl apply -f devops/k8s/pvc.yaml -f devops/k8s/deployment-backend.yaml -f devops/k8s/service-backend.yaml -f devops/k8s/deployment-frontend.yaml -f devops/k8s/service-frontend.yaml -f devops/k8s/hpa.yaml
```
