<![CDATA[<div align="center">

# ⚡ TensorCrew — Self-Healing Urban Digital Twin

[![CI Tests](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml/badge.svg)](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14+-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![Neo4j](https://img.shields.io/badge/Neo4j-5-4581C3?logo=neo4j&logoColor=white)](https://neo4j.com)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-15-4169E1?logo=postgresql&logoColor=white)](https://postgresql.org)
[![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](https://docker.com)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

**An event-driven, ML-powered platform that models a city's infrastructure as a living knowledge graph — predicting cascading failures before they happen, rerouting traffic in real time, and enabling citizens to report incidents that autonomously trigger repair workflows.**

</div>

---

## 📐 Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────────┐
│                          FRONTEND LAYER                                 │
│  ┌──────────────────────┐  ┌──────────────────────────────────────────┐ │
│  │  Citizen App (React)  │  │  Authority Dashboard (Next.js + Mapbox) │ │
│  │  • Report Incidents   │  │  • Live Map   • Cascade Simulator       │ │
│  │  • Offline-first PWA  │  │  • Incidents  • Repair Queue            │ │
│  └──────────┬───────────┘  └──────────────────┬─────────────────────┘ │
│             │          OpenAPI Types            │                       │
└─────────────┼──────────────────────────────────┼───────────────────────┘
              │                                  │
              ▼                                  ▼
┌─────────────────────────────────────────────────────────────────────────┐
│                        API GATEWAY (FastAPI)                            │
│  /incidents  /predict/cascade  /reroute/live  /repairs/queue  /health   │
│  JWT Auth (CITIZEN / AUTHORITY)  •  structlog  •  NDJSON streaming     │
└────────┬──────────┬──────────┬──────────┬──────────┬───────────────────┘
         │          │          │          │          │
    ┌────▼────┐ ┌───▼────┐ ┌──▼───┐ ┌───▼────┐ ┌───▼───┐
    │Postgres │ │ Neo4j  │ │Redis │ │ Kafka  │ │  ML   │
    │  (OLTP) │ │(Graph) │ │(Cache│ │(Events)│ │Engine │
    │incidents│ │city    │ │state)│ │sensors │ │LSTM + │
    │users    │ │topology│ │      │ │weather │ │RandomF│
    │sensors  │ │drains  │ │      │ │        │ │cascade│
    └─────────┘ └────────┘ └──────┘ └────────┘ └───────┘
```

| Layer | Technology | Role |
|---|---|---|
| **API** | FastAPI + SQLAlchemy 2.0 async | REST + WebSocket + NDJSON streaming |
| **Relational DB** | PostgreSQL 15 | Incidents, users, sensors, weather events |
| **Graph DB** | Neo4j 5 | City knowledge graph — roads, drains, zones, topology |
| **Cache** | Redis 7 | Real-time sensor state per node |
| **Event Bus** | Apache Kafka | IoT sensor + weather telemetry ingestion |
| **ML: Cascade** | NetworkX BFS + PyTorch LSTM | Risk propagation + temporal disruption forecasting |
| **ML: Severity** | scikit-learn RandomForest | Incident severity classification from features + CLIP |
| **Frontend** | Next.js 14 + Mapbox GL JS | 3D city map, live heatmap, cascade simulator |

---

## 🛠 Prerequisites

| Tool | Version | Check |
|---|---|---|
| **Docker** & Docker Compose | 24+ | `docker compose version` |
| **Node.js** | 18+ | `node --version` |
| **Python** | 3.11+ | `python --version` |
| **Git** | any | `git --version` |

---

## 🚀 Quick Start (Windows PowerShell)

```powershell
# 1. Clone the repository
git clone https://github.com/Nara-BIT/tensor_crew.git
cd tensor_crew

# 2. Install dependencies (Node.js & Python)
.\setup.ps1

# 3. Launch the entire full-stack environment
.\start.ps1
```
Once healthy, open:

| Service | URL |
|---|---|
| 🔗 **API Docs** | [http://localhost:8000/docs](http://localhost:8000/docs) |
| 🔗 **Health Check** | [http://localhost:8000/health](http://localhost:8000/health) |
| 🔗 **Neo4j Browser** | [http://localhost:7474](http://localhost:7474) |
| 🔗 **Dashboard** | [http://localhost:3000](http://localhost:3000) |

---

## 🎬 Demo Walkthrough — Cascade Simulation in 5 Steps

This is the **signature feature** of TensorCrew. Follow these steps to trigger a live cascade failure simulation across the city:

### Step 1 — Open the Cascade Simulator

Navigate to **Dashboard → Simulate** (`/simulate`). You'll see the control panel on the left with event type cards, a zone selector, and an intensity slider.

### Step 2 — Configure the Disaster Scenario

1. **Select Event Type** → Click **"Heavy Rainfall"** (🌧️ card lights up blue)
2. **Select Affected Zone** → Choose **TZ-003** from the dropdown
3. **Set Intensity** → Drag the slider to **8/10** (turns orange — "High")

### Step 3 — Launch the Simulation

Click the **🚀 Launch Simulation** button. The system:
- POSTs to `/api/v1/predict/cascade` with the configured trigger
- The backend runs **BFS propagation** on the Neo4j city graph
- Then feeds each affected zone into the **LSTM temporal forecaster**
- Streams results back as **NDJSON** (newline-delimited JSON)

### Step 4 — Watch the Cascade Propagate

As results stream in, observe:
- **Zone Heatmap Grid** → Zones light up from transparent → yellow → red as risk scores rise
- **Propagation Feed** → Each BFS hop appears with severity badges (`LOW` → `MEDIUM` → `HIGH` → `CRITICAL`)
- **Summary Stats** update in real time — affected node count, peak risk score, total steps

### Step 5 — Observe Rerouting on the Map

Switch to **Dashboard → Map** (`/map`). The cascade results automatically:
- Render as a **choropleth heatmap overlay** on the Mapbox 3D city map
- Trigger the **WebSocket reroute endpoint** (`/reroute/live`)
- Draw **animated purple dashed lines** showing Dijkstra shortest-path alternatives around flagged high-risk road segments

---

## 📂 Project Structure

```
tensor_crew/
├── apps/
│   ├── dashboard/          # Next.js authority dashboard
│   │   ├── app/
│   │   │   ├── map/        # Mapbox GL city map with live layers
│   │   │   ├── incidents/  # Sortable, filterable incident table
│   │   │   ├── simulate/   # 🔥 Cascade simulation control panel
│   │   │   └── login/      # JWT authentication page
│   │   ├── store/          # Zustand shared state
│   │   └── types/          # Auto-generated OpenAPI TypeScript types
│   └── citizen-app/
│       ├── screens/        # ReportIncident (offline-first PWA)
│       └── types/          # Auto-generated OpenAPI TypeScript types
├── services/
│   ├── api/                # FastAPI backend
│   │   ├── routers/        # incidents, predict, reroute, repairs
│   │   ├── schemas/        # Pydantic v2 request/response models
│   │   ├── models.py       # SQLAlchemy 2.0 ORM models
│   │   ├── auth.py         # JWT + RBAC (CITIZEN / AUTHORITY)
│   │   ├── errors.py       # Global consistent JSON error shapes
│   │   ├── logging_config.py  # structlog JSON logging
│   │   └── migrations/     # Alembic auto-migrations
│   ├── ml/
│   │   ├── cascade_model/  # NetworkX BFS cascade propagation engine
│   │   ├── lstm_forecast/  # PyTorch LSTM disruption severity forecaster
│   │   └── severity_clf/   # scikit-learn incident severity classifier
│   └── ingest/
│       ├── iot_sensor.py   # Kafka producer/consumer for 20 IoT nodes
│       └── weather_feed.py # OpenWeatherMap → Kafka → PostgreSQL
├── data/
│   └── seed/               # Neo4j Cypher seed scripts + city_graph.json
├── infra/
│   └── docker-compose.yml  # Full local stack (8 services)
├── tests/
│   ├── ml/                 # Cascade propagation unit tests (11 tests)
│   └── api/                # Incidents API integration tests (5 tests)
├── .github/
│   └── workflows/test.yml  # CI: runs all tests on every push
├── docs/
│   └── api-spec.yaml       # Auto-generated OpenAPI 3.0 specification
├── package.json            # generate:types script (openapi-typescript)
└── .env.example            # All required environment variable keys
```

---

## 🧪 Running Tests

```bash
# All tests (16 total)
PYTHONPATH=. python -m pytest tests/ -v

# Cascade model unit tests only (11 tests)
PYTHONPATH=. python -m pytest tests/ml/test_cascade_propagation.py -v

# Incidents API integration tests only (5 tests)
PYTHONPATH=. python -m pytest tests/api/test_incidents.py -v
```

---

## 🔑 Environment Variables

| Variable | Required | Description |
|---|---|---|
| `JWT_SECRET` | ✅ | Secret key for JWT token signing |
| `DATABASE_URL` | ✅ | PostgreSQL async connection string |
| `REDIS_URL` | ✅ | Redis connection URL |
| `KAFKA_BROKER` | ✅ | Kafka bootstrap server address |
| `NEO4J_URI` | ✅ | Neo4j Bolt protocol URI |
| `NEO4J_PASSWORD` | ✅ | Neo4j authentication password |
| `MAPBOX_TOKEN` | ⬜ | Mapbox GL JS access token (for map rendering) |
| `OPENWEATHER_API_KEY` | ⬜ | OpenWeatherMap API key (falls back to mock data) |

---

## 📜 Rollback Migrations

```bash
docker compose -f infra/docker-compose.yml run --rm api \
  alembic -c services/api/alembic.ini downgrade -1
```

---

## 🔄 Regenerate Frontend Types

```bash
npm run generate:types
```

This reads `docs/api-spec.yaml` and outputs synchronized TypeScript interfaces to both `apps/dashboard/types/api.ts` and `apps/citizen-app/types/api.ts`.

---

## 👥 Team

**TensorCrew** — Built for hackathon demonstration of event-driven urban digital twin infrastructure.

---

<div align="center">
<sub>Built with FastAPI · Neo4j · PyTorch · Mapbox · Kafka · ❤️</sub>
</div>
]]>
