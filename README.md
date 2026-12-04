[![GameHub CI](https://github.com/IarI0lch1n/GameHub-Microservices-PAD-Lab2-/actions/workflows/ci.yml/badge.svg?branch=main&event=push)](https://github.com/IarI0lch1n/GameHub-Microservices-PAD-Lab2-/actions/workflows/ci.yml)

# Laboratory Work #3 — Docker and Kubernetes

GameHub is a game distribution backend developed in Laboratory Work #2. This laboratory containerizes the existing application and deploys it to a local Minikube Kubernetes cluster. The objective is to demonstrate reproducible deployment, service discovery, configuration management, health checks, resource allocation, horizontal scaling and automatic recovery.

## Architecture and technologies

- Python 3.10, FastAPI, Uvicorn; seven independent business services and one API Gateway.
- Microsoft SQL Server 2022: one local instance with seven logically separate databases, each owned by its service.
- RabbitMQ: asynchronous integration events and bounded retries with dead-letter queues.
- Docker, Docker Compose, Minikube and Kubernetes.
- Langfuse: distributed tracing; structured JSON logs with request and correlation IDs.

```mermaid
flowchart TD
    Client --> Gateway[Gateway :8000]
    Gateway --> Auth[Auth :8001]
    Gateway --> User[User :8002]
    Gateway --> Catalog[Catalog :8003]
    Gateway --> Order[Order :8004 — 3 replicas]
    Gateway --> Library[Library :8005]
    Gateway --> Review[Review :8006]
    Gateway --> Notification[Notification :8007]
    Order -->|HTTP| Catalog
    Review -->|HTTP| Catalog
    Auth -->|user.registered| MQ[RabbitMQ]
    Order -->|order.completed| MQ
    Review -->|review.created| MQ
    MQ --> User
    MQ --> Library
    MQ --> Notification
    Auth & User & Catalog & Order & Library & Review & Notification --> SQL[MSSQL — separate logical databases]
    SQL --> PVC[PVC 5Gi]
```

Each application has its own Deployment and Service. Internal services use ClusterIP; the Gateway uses NodePort 30080. All resources belong to namespace `gamehub`.

## Repository layout

```text
README.md                 # Laboratory Work #2
 docker-compose.yml
 .env.docker.example
 docker/                  # Eight application Dockerfiles
 k8s/
   README.md              # This document
   namespace.yaml
   configmap.yaml
   secret.example.yaml
   deployments/           # Eight Deployment + Service manifests
   infrastructure/
     mssql.yaml            # PVC, Deployment, Service
     rabbitmq.yaml        # Deployment, Service
 docs/LAB3_DEFENSE.md
 tests/integration/test_purchase_flow.py
```

## Docker containerization

The application Dockerfiles use Python slim images, dependency installation before copying application code (layer caching), and a non-root application user (UID 10001 in the reviewed Auth and Gateway images). Database clients use Microsoft ODBC Driver 18. `.dockerignore` reduces the build context. Secrets are supplied at runtime rather than embedded in images.

### Prerequisites

Windows PowerShell, Docker Desktop, Minikube, kubectl, Git, and Python with the project dependencies for testing. Run the commands below from the repository root. Ensure Docker Desktop/Minikube has sufficient CPU, memory and disk space for MSSQL, RabbitMQ and application containers.

### Docker Compose

```powershell
Copy-Item .env.docker.example .env.docker
```

Edit `.env.docker` locally. Set matching strong values for `MSSQL_PASSWORD` and `MSSQL_SA_PASSWORD`, matching RabbitMQ application/default credentials, and a strong `JWT_SECRET_KEY`. Set valid Langfuse keys if tracing is required; otherwise set `LANGFUSE_ENABLED=false`.

```powershell
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost:8000/services/status
```

UI: `http://localhost:8000/ui/`; Swagger: `http://localhost:8000/docs`; RabbitMQ: `http://localhost:15672`.

Compose provides a bridge network, DNS service names, health checks, dependency startup ordering and named volumes for MSSQL and RabbitMQ. Stop the Compose stack before demonstrating Kubernetes if necessary to avoid confusing the two environments:

```powershell
docker compose down
```

Do not use `down -v` unless deleting the local database and broker data is intentional.

## Kubernetes deployment

### 1. Start Minikube and build images

```powershell
minikube start --driver=docker
kubectl config current-context

$images = @{
    auth = 'gamehub-auth-service:latest'
    user = 'gamehub-user-service:latest'
    catalog = 'gamehub-catalog-service:latest'
    order = 'gamehub-order-service:latest'
    library = 'gamehub-library-service:latest'
    review = 'gamehub-review-service:latest'
    notification = 'gamehub-notification-service:latest'
    gateway = 'gamehub-gateway:latest'
}

foreach ($name in $images.Keys) {
    docker build -f "docker/$name.Dockerfile" -t $images[$name] .
    if ($LASTEXITCODE -ne 0) { throw "Build failed: $name" }
    minikube image load $images[$name]
    if ($LASTEXITCODE -ne 0) { throw "Image load failed: $name" }
}
minikube image ls
```

These names match the Kubernetes manifests. `imagePullPolicy: Never` requires the application images to exist inside Minikube. The infrastructure images use `IfNotPresent`.

### 2. Configure the namespace, ConfigMap and Secret

```powershell
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/configmap.yaml
Copy-Item k8s/secret.example.yaml k8s/secret.yaml
```

On a fresh installation, replace all placeholders in `k8s/secret.yaml`. Do not overwrite an existing secret file or change an existing MSSQL password without coordinating the database credentials. Both SQL password fields must match; RabbitMQ default and application credentials must also match. Supply Langfuse keys or disable tracing in `configmap.yaml` for a deployment without Langfuse.

```powershell
kubectl apply -f k8s/secret.yaml
```

`gamehub-config` contains non-sensitive settings: service URLs and ports, database names, event names, logging and tracing configuration. `gamehub-secrets` contains credentials and JWT signing material. Application containers receive both using `envFrom`; infrastructure containers use selected `secretKeyRef` values. The real Secret and `.env.docker` are gitignored. Kubernetes Secret base64 encoding is not encryption; production deployments require appropriate access control and encryption at rest.

### 3. Deploy infrastructure and applications

```powershell
kubectl apply -f k8s/infrastructure/
kubectl rollout status deployment/mssql -n gamehub --timeout=300s
kubectl rollout status deployment/rabbitmq -n gamehub --timeout=300s
```

For a fresh database, initialize the applications with a single Order replica first to reduce concurrent schema-initialization risk. Set `spec.replicas: 1` temporarily in `k8s/deployments/order.yaml` before applying the application manifests; restore `3` after initialization and apply it again, or use `kubectl scale` for the demonstration.

```powershell
kubectl apply -f k8s/deployments/
kubectl wait --for=condition=Available deployment --all -n gamehub --timeout=300s
kubectl scale deployment/order-service -n gamehub --replicas=3
kubectl rollout status deployment/order-service -n gamehub --timeout=300s
kubectl get pods -n gamehub
kubectl get deployments -n gamehub
kubectl get services -n gamehub
kubectl get pvc -n gamehub
```

Apply only the intended manifests as shown, not the entire `k8s` directory containing the example Secret. The published Order manifest has three replicas by default. A clean-cluster run of this exact documented sequence has not been independently verified; the existing cluster was verified successfully.

### 4. Access the application

On Windows, open a separate PowerShell window and keep it running:

```powershell
kubectl port-forward -n gamehub svc/gateway 30080:8000
```

- UI: `http://localhost:30080/ui/`
- Swagger: `http://localhost:30080/docs`
- Status: `http://localhost:30080/services/status`
- Catalog: `http://localhost:30080/api/games`

Alternatively, use `minikube service gateway -n gamehub` to access the NodePort Service. The port-forward command accesses the Gateway via Kubernetes; it does not test the NodePort network path itself.

For RabbitMQ Management, run in another terminal:

```powershell
kubectl port-forward -n gamehub svc/rabbitmq 15673:15672
```

Open `http://localhost:15673` and use the configured RabbitMQ credentials.

## Kubernetes configuration

| Component | Port | Replicas | CPU request / limit | RAM request / limit |
|---|---:|---:|---|---|
| Gateway | 8000 | 1 | 100m / 500m | 128Mi / 512Mi |
| Auth | 8001 | 1 | 100m / 500m | 128Mi / 512Mi |
| User | 8002 | 1 | 100m / 500m | 128Mi / 512Mi |
| Catalog | 8003 | 1 | 100m / 500m | 128Mi / 512Mi |
| Order | 8004 | 3 | 100m / 500m | 128Mi / 512Mi |
| Library | 8005 | 1 | 100m / 500m | 128Mi / 512Mi |
| Review | 8006 | 1 | 100m / 500m | 128Mi / 512Mi |
| Notification | 8007 | 1 | 100m / 500m | 128Mi / 512Mi |
| MSSQL | 1433 | 1 | 500m / 2 | 2Gi / 3Gi |
| RabbitMQ | 5672, 15672 | 1 | 200m / 1 | 256Mi / 512Mi |

### Probes

Application startup probes use `/health` every 5 seconds, readiness uses `/ready` every 10 seconds and liveness uses `/health` every 20 seconds. Startup probes allow initialization before the other probes run. Readiness controls whether a Pod receives traffic; liveness restarts an unhealthy container. MSSQL startup/readiness execute `SELECT 1`; its liveness checks the SQL TCP port. RabbitMQ probes check the AMQP TCP port.

### Persistent storage

`mssql-data` requests 5Gi with ReadWriteOnce access and is mounted at `/var/opt/mssql`. MSSQL uses a single replica and the Recreate strategy. RabbitMQ does not have a PVC in the Kubernetes manifests; broker state and queued messages are not guaranteed to survive Pod replacement.

## Verification and demonstration

```powershell
kubectl describe deployment order-service -n gamehub
kubectl get configmap -n gamehub
kubectl get secrets -n gamehub
kubectl describe secret gamehub-secrets -n gamehub
kubectl logs -n gamehub deployment/gateway --tail=30
Invoke-RestMethod http://localhost:30080/services/status | ConvertTo-Json -Depth 10
Invoke-RestMethod http://localhost:30080/api/games | ConvertTo-Json -Depth 10
```

Never disclose actual Secret values in logs, screenshots or the repository.

### Horizontal scaling

```powershell
kubectl scale deployment/order-service -n gamehub --replicas=1
kubectl rollout status deployment/order-service -n gamehub
kubectl get pods -n gamehub -l app=order-service
kubectl scale deployment/order-service -n gamehub --replicas=3
kubectl rollout status deployment/order-service -n gamehub
kubectl get pods -n gamehub -l app=order-service
```

The ClusterIP Service selects ready replicas using labels. This is manual horizontal scaling, not autoscaling.

### Self-healing

```powershell
$pod = kubectl get pods -n gamehub -l app=order-service -o jsonpath='{.items[0].metadata.name}'
kubectl delete pod -n gamehub $pod
kubectl get pods -n gamehub -l app=order-service -w
```

Stop watching with Ctrl+C after the replacement Pod becomes Ready. On December 1, 2026, the deleted Pod was replaced automatically and the Deployment returned to 3/3 available replicas. This demonstrates reconciliation, not a guarantee of zero downtime or zero data loss.

### Automated integration test

The catalog must contain at least one published game; otherwise the test skips. Use an administrator to create a game via the UI if necessary, following the Lab 2 documentation. With the Gateway port-forward running and project dependencies installed in `.venv`:

```powershell
$env:RUN_INTEGRATION_TESTS = '1'
$env:INTEGRATION_GATEWAY_URL = 'http://localhost:30080'
.\.venv\Scripts\python.exe -m pytest tests/integration/test_purchase_flow.py -v
Remove-Item Env:RUN_INTEGRATION_TESTS
Remove-Item Env:INTEGRATION_GATEWAY_URL
```

The test creates a unique user, verifies profile creation, purchases a published game, verifies request and correlation IDs, checks the library and notification, and verifies that a duplicate purchase returns HTTP 409. It creates test records in the database.

Observed result on December 1, 2026: `test_complete_purchase_flow PASSED`, `1 passed in 4.44s`.

### Distributed tracing

The Langfuse export from November 27, 2026 contains 375 observations across 71 unique traces: 306 observations in Kubernetes (56 traces) and 69 in Docker. The Kubernetes purchase trace `32fcbb983d46f8cdc03dec7db81b3a94` records:

| Operation | Result | Duration |
|---|---|---:|
| Gateway POST /api/orders | HTTP 201 | 224 ms |
| Order Service POST /api/orders | HTTP 201 | 188 ms |
| Catalog GET /internal/games/1 | HTTP 200 | 33 ms |
| RabbitMQ publish order.completed | Success, attempt 1 | 19 ms |
| RabbitMQ consumers | Both processed, attempt 1 | 374 / 287 ms |

The trace also contains `library_item_created` and `notification_created`. Durations of nested and asynchronous spans must not be summed to obtain total latency. The export is a functional observation, not a load benchmark. Do not publish raw traces containing private metadata or credentials.

## Results and conclusions

The observed cluster contains 10 Deployments and 12 ready Pods; all seven business services return `status: ok`. The Gateway exposes Swagger and returns actual catalog data. The ConfigMap contains 54 entries, the Secret contains 9 entries, and the MSSQL PVC is Bound. All ten Deployments have startup, readiness and liveness probes plus CPU and memory requests and limits. Gateway logs show HTTP 200 health/readiness responses and structured request metadata. Manual scaling, automatic Pod replacement and the full integration test were demonstrated successfully.

Kubernetes enables declarative deployment, stable service discovery, independent scaling and reconciliation of the desired state. The local setup is not a production high-availability cluster: the node, database, broker and most application deployments remain single-replica dependencies. Further improvements could include persistent RabbitMQ storage, transactional outbox, immutable image tags, more granular Secret access and multi-node deployment. These are not required for the laboratory.
