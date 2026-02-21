# Tarificador Auto Online (ADK Multi-Agent PoC)

PoC "production-grade" local para tarificacion Auto online con arquitectura multi-agente usando Google Agent Development Kit (ADK) real (`google-adk`). Sin fallback para dependencias criticas.

## Arquitectura

```mermaid
flowchart LR
  subgraph UI
    W["Web Chat UI (Vite/React)"] -->|HTTP Commands| CGW
    W <-->|SSE/WebSocket Live Events| EGW
    W -->|Query Views| QAPI
  end

  subgraph CommandPlane["Command Plane (FastAPI)"]
    CGW["Command API Gateway\nPOST /sessions/{id}/messages\nPOST /quotes"] --> ADK["ADK Runtime (FastAPI)"]
    ADK --> LP["Planner LoopAgent\n(State machine driven)"]
  end

  subgraph ADKAgents["ADK Agents (roles de la slide)"]
    LP --> INTAKE["Comercial.Intake LLM\n(entity extraction + clarifying questions)\n(RAG)"]
    LP --> DC["Actuario.DataCheck\n(required fields + schema)"]
    LP --> PIPE["PricingPipeline SequentialAgent\n(determinista)"]

    PIPE --> PAR["ParallelAgent EnrichmentParallel\n(criticals gated)"]
    PAR --> DGT["IT: Info Externa (DGT Tool)\nplate->make/model"]
    PAR --> MCP["Actuario MCP Fanout\nrisk/fraud/propensity"]

    PIPE --> UW["Actuario.Underwriting\n(rule engine)"]
    PIPE --> PR["Actuario.PricingModel\n(actuarial scorer)"]
    PIPE --> DS["Actuario.Discounts\n(deterministic policy)"]
    PIPE --> OF["Actuario.Offers\n(product catalog constraints)"]

    PIPE --> GATE["Calidad.Policy Gate\n(guardrails + consistency)\nBLOCK/ALLOW"]
    PIPE --> COMMIT["Analítica.EventCommit\n(append-only + outbox)"]
  end

  subgraph Eventing["Eventing + Storage"]
    COMMIT -->|Outbox| K["Redpanda/Kafka Topics\nsession.events\nquote.events\nops.metrics"]
    COMMIT --> ES[("Event Store (Postgres)\nappend-only events")]
    COMMIT --> OTEL[("OpenTelemetry Traces")]
    COMMIT --> PMX[("Prometheus Metrics")]
    COMMIT --> RD[("Redis\nidempotency + small session cache")]
  end

  subgraph QueryPlane["Query Plane (Read Models)"]
    K --> PROJ["Projectors\n(CQRS projections)"]
    PROJ --> QDB[("Read DB\nquote_view/session_view/ui_view")]
    QAPI["Query API\nGET /sessions/{id}\nGET /quotes/{id}"] --> QDB
    EGW["Event Gateway\nSSE/WSS"] -->|subscribe| K
  end

  subgraph AsyncWorkers["Async Workers (post-quote)"]
    K --> WORK["Quote Workers"]
    WORK --> COPY["Comercial Copy (RAG + templates)\n+ Explainability"]
    WORK --> LEGAL["Legal Review\n(disclaimer enforcement)"]
    WORK --> QA["Calidad Guardrails\nPII + claims + injection)"]
    WORK --> UX["UX Formatter\n(cards/comparison)"]
    WORK --> NBA["Analítica Avanzada NBA\n(RL policy inference)"]
    WORK -->|publish| K
    WORK --> QDB
  end

  DGT --> DGTFake["Fake DGT svc"]
  MCP --> MCPFake["Fake MCP svc"]
```

## Estructura

- `apps/api/` FastAPI + SSE + run_live
- `apps/agents/` agentes ADK (9 roles obligatorios)
- `apps/workers/` consumidores de Kafka/Redpanda
- `apps/shared/` schemas, tools, scoring, RAG (event store en `business_events`)
- `web/` UI chat + timeline (Vite + React)
- `config/rules/` reglas underwriting/rating/discount/offers
- `data/synth/` data y artefactos actuariales
- `data/rag/` corpus local RAG
- `infra/` docker-compose + k8s

## Requisitos

- Python 3.13
- Postgres, Redis, Kafka/Redpanda
- Node 18+ (UI)
- OpenAI API key (LLM, requerido para agentes LLM via LiteLLM)

## Setup rapido (local)

1) Crear venv e instalar deps

```bash
uv pip install -e .
```

2) Entrenar modelo actuarial (sintetico)

```bash
python scripts/train_actuarial_model.py
```

3) Construir RAG index

```bash
python scripts/build_rag_index.py
```

4) Levantar API

```bash
export OPENAI_API_KEY=tu_api_key
export LLM_MODEL=openai/gpt-4o-mini
uvicorn apps.api.main:app --reload
```

5) UI

```bash
cd web
npm install
npm run dev
```

UI: `http://localhost:5173`

## Docker Compose

```bash
cd infra
export OPENAI_API_KEY=tu_api_key
export LLM_MODEL=openai/gpt-4o-mini
docker compose up --build
```

Servicios:
- API: `http://localhost:8000`
- Grafana: `http://localhost:3000`
- Prometheus: `http://localhost:9090`

## Eventos en vivo (SSE)

- Endpoint: `GET /v1/sessions/{id}/events`
- La UI se conecta a SSE y muestra el timeline de eventos.

Mapeo de eventos:
- `UserMessageReceived` -> entrada usuario
- `MissingFieldsRequested` -> pregunta de datos faltantes
- `ToolCallRequested/Completed` -> DGT/MCP calls
- `LatencyMeasured` -> latencias por etapa
- `DependencyFailed` -> dependencia critica KO
- `QuoteComputed` -> cotizacion calculada
- `AsyncTaskCompleted` -> tareas post-quote

## Politica NO FALLBACK

Dependencias criticas: DGT + MCPs.

- Cache valido (TTL) -> OK
- Cache miss -> llamada a dependencia
- Si falla (timeout/error) -> `DEPENDENCY_UNAVAILABLE` y sin cotizacion

No se usan valores por defecto ni aproximados.

## Endpoints

- `POST /v1/sessions`
- `POST /v1/sessions/{id}/messages`
- `GET  /v1/sessions/{id}/events` (SSE)
- `GET  /v1/quotes/{quote_id}/ui_payload`
- `GET  /v1/quotes/{quote_id}/commercial_copy`

## Entrenamiento actuarial

Script `scripts/train_actuarial_model.py`:
- Genera dataset sintetico reproducible
- Entrena frecuencia (Poisson) y severidad (Gamma)
- Guarda artefactos en `data/synth/model/`

## RAG comercial

- Corpus local en `data/rag/*.txt`
- Indexacion: `scripts/build_rag_index.py`
- Tool ADK: `retrieve_snippets(query, top_k)`

## Observabilidad

- Metrics Prometheus: `GET /metrics`
- Grafana: dashboards manuales (Prometheus data source)
- OpenTelemetry: `apps/api/telemetry.py`

## Load test (k6)

```bash
k6 run scripts/load_test_normal.js
k6 run scripts/load_test_dgt_slow.js
k6 run scripts/load_test_mcp_slow.js
```

Escenarios:
- Normal: fast-path
- DGT lento: debe fallar con `DEPENDENCY_UNAVAILABLE`
- MCP lento: idem

## Kubernetes (minikube/kind)

```bash
kubectl apply -f infra/k8s/api.yaml
kubectl apply -f infra/k8s/hpa.yaml
```

## Troubleshooting

- Si faltan modelos: correr `python scripts/train_actuarial_model.py`
- Si falta RAG index: `python scripts/build_rag_index.py`
- Postgres no disponible: revisar `infra/docker-compose.yaml`
