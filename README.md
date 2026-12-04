# Multimodal RAG Platform — DevSecOps & CI/CD

A containerized multimodal Retrieval-Augmented Generation (RAG) application with an integrated DevSecOps toolchain. This project combines automated CI/CD, containerization, Kubernetes orchestration, Terraform-based AWS infrastructure, security scanning, and application monitoring.

> **Deployment status:** The CD workflow builds and publishes frontend and backend images to GitHub Container Registry (GHCR). The production deployment step currently provides deployment instructions; it does not yet perform an automated ECS or Kubernetes rollout.

## Architecture & Key Capabilities

- **CI/CD:** GitHub Actions workflows for automated testing, security checks, builds, and image publishing.
- **Containers:** Docker, Docker Compose, and Nginx.
- **Orchestration:** Kubernetes Deployments, Services, ConfigMaps, PVCs, HPA, and NetworkPolicies.
- **Infrastructure as Code:** Terraform configuration for AWS ECS Fargate, ECR, ALB, IAM, and CloudWatch.
- **Security:** Trivy, Bandit, pip-audit, Gitleaks, and Checkov.
- **Monitoring:** Prometheus metrics and Grafana dashboards.

## Technology Stack

| Category | Tools |
|---|---|
| Backend | Python, FastAPI |
| CI/CD | GitHub Actions, GHCR |
| Containerization | Docker, Docker Compose, Nginx |
| Orchestration | Kubernetes |
| Cloud | AWS ECS Fargate, ECR, ALB, IAM, CloudWatch |
| Infrastructure as Code | Terraform |
| Monitoring | Prometheus, Grafana |
| Security | Trivy, Bandit, pip-audit, Gitleaks, Checkov |
| Testing | pytest |
| Code Quality | Ruff |

## CI/CD Pipeline

The CI workflow performs:

1. Static analysis and code-quality checks using Ruff.
2. Python security analysis using Bandit.
3. Secret detection using Gitleaks.
4. Dependency vulnerability checks using pip-audit.
5. Integration and end-to-end testing using pytest.
6. Terraform formatting and validation.
7. Infrastructure security scanning using Checkov.
8. Docker image builds and vulnerability scanning using Trivy.

The CD workflow runs after successful CI on the main branch and publishes frontend and backend container images to GHCR using commit-based tags.

### Pipeline Flow

\`\`\`text
Code Push / Pull Request
         |
         v
   GitHub Actions CI
         |
         +-- Static Analysis
         +-- Secret Detection
         +-- Dependency Scanning
         +-- Integration / E2E Tests
         +-- Terraform Validation
         +-- Infrastructure Scanning
         +-- Docker Build & Image Scanning
         |
         v
   Successful CI on Main
         |
         v
   GitHub Actions CD
         |
         v
   Publish Images to GHCR
         |
         v
   Deployment (manual / separately configured)
\`\`\`

## Repository Structure

The repository contains the following major areas:

- \`.github/workflows/\` — CI and CD workflow definitions.
- \`devops/\` — DevOps and infrastructure configuration.
- Dockerfiles and Compose configuration — container builds and local orchestration.
- Kubernetes manifests — workload, networking, storage, and autoscaling configuration.
- Terraform files — AWS infrastructure definitions.
- Prometheus and Grafana configuration — metrics collection and dashboard provisioning.
- Application and test directories — application implementation and automated tests.

Refer to the repository tree for exact filenames and locations.

## Getting Started

### Prerequisites

- Git
- Docker and Docker Compose
- Python
- Terraform
- kubectl
- AWS CLI (for AWS operations)

### 1. Clone the repository

\`\`\`bash
git clone https://github.com/AshishS1709/-RAG-CICD.git
cd -RAG-CICD
\`\`\`

### 2. Configure environment variables

Start with the example environment file:

\`\`\`bash
cp .env.example .env
\`\`\`

For Windows PowerShell:

\`\`\`powershell
Copy-Item .env.example .env
\`\`\`

Update `.env` with the values required by the application. Never commit API keys, passwords, tokens, or other secrets.

### 3. Run with Docker Compose

\`\`\`bash
docker compose up --build
\`\`\`

Stop the services:

\`\`\`bash
docker compose down
\`\`\`

Check the Compose configuration for service ports and any additional startup requirements.

## AWS Infrastructure with Terraform

The Terraform configuration covers AWS resources such as ECS Fargate, ECR, Application Load Balancer, IAM, and CloudWatch.

From the relevant Terraform directory:

\`\`\`bash
terraform init
terraform fmt -check
terraform validate
terraform plan
\`\`\`

Review the plan, AWS account, region, variables, and estimated costs before applying infrastructure.

Only run `terraform apply` when you intentionally want to create or modify cloud resources. Use `terraform destroy` only when you understand which resources will be removed.

Do not commit Terraform state files or credentials.

## Kubernetes

The repository includes configuration for:

- Deployments and Services
- ConfigMaps
- PersistentVolumeClaims
- Horizontal Pod Autoscaling
- NetworkPolicies

Review namespaces, image references, resource settings, and environment-specific values before applying manifests.

Example command pattern:

\`\`\`bash
kubectl apply -f <path-to-manifests>
kubectl get deployments,services,pods
\`\`\`

Use the correct manifest directory and Kubernetes context for your environment.

## Security Implementation

| Tool | Purpose |
|---|---|
| Gitleaks | Secret detection |
| Bandit | Python security analysis |
| pip-audit | Dependency vulnerability auditing |
| Trivy | Container and filesystem vulnerability scanning |
| Checkov | Infrastructure-as-code security scanning |
| Ruff | Python linting and code quality |

These checks help identify security risks but do not guarantee that an application or infrastructure is secure. Review findings and keep dependencies and scanning tools updated.

## Monitoring & Observability

Prometheus is configured to scrape application metrics, including:

- HTTP request measurements
- RAG query measurements
- Retrieval latency
- LLM operation latency

Grafana is provisioned with a Prometheus datasource and dashboards for visualizing application performance.

CloudWatch resources are also represented in the Terraform infrastructure configuration.

**Security reminder:** Replace default Grafana credentials before exposing the monitoring service beyond a local development environment. Restrict access and store credentials securely.

## Production Readiness Improvements

Before treating this setup as a production deployment, consider:

1. Automating deployment from GHCR to the selected ECS or Kubernetes environment.
2. Adding deployment health checks, rollout verification, and rollback.
3. Choosing and documenting one primary deployment target.
4. Configuring HTTPS using a valid TLS certificate.
5. Managing secrets through protected CI/CD variables or a secrets manager.
6. Reviewing resource limits, logging, backups, and alerting.

## Project Scope

This project demonstrates a DevSecOps delivery setup covering automated CI checks, security scanning, containerization, Kubernetes configuration, Terraform-based AWS infrastructure, and application observability.

Infrastructure definitions and Kubernetes manifests demonstrate configuration and implementation; they should not be interpreted as proof of a live production deployment unless that deployment has been performed and verified.


If you find this project useful, consider giving the repository a star.
