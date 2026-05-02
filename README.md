<![CDATA[<div align="center">

# ⚡ TensorCrew

## Self-Healing Urban Digital Twin

[![CI Tests](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml/badge.svg)](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14+-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

Event-driven ML platform predicting cascading infrastructure failures, rerouting traffic in real-time, and automating repair workflows through a city knowledge graph.

</div>

---

## 🏗 Architecture

**Frontend** → **FastAPI** → **PostgreSQL + Neo4j + Redis + Kafka** → **ML Engine**

- **API**: FastAPI with async SQLAlchemy, JWT auth, NDJSON streaming
- **Data**: PostgreSQL (relational), Neo4j (graph), Redis (cache), Kafka (events)
- **ML**: NetworkX BFS cascade propagation + PyTorch LSTM forecasting + scikit-learn severity classification
- **UI**: Next.js dashboard + Mapbox GL + citizen reporting PWA

---

## � Prerequisites

| Tool | Version |
|---|---|
| Docker & Docker Compose | 24+ |
| Node.js | 18+ |
| Python | 3.11+ |

---

## 🚀 Quick Start

```powershell
# 1. Clone
git clone https://github.com/Nara-BIT/tensor_crew.git
cd tensor_crew

# 2. Install
.\setup.ps1

# 3. Start (Windows)
.\start.ps1
```

**Then open:**
- 🎛️ [API Docs](http://localhost:8000/docs)
- 🗺️ [Dashboard](http://localhost:3000)
- 📊 [Neo4j Browser](http://localhost:7474)

---

## 💡 Demo: Cascade Simulation

1. Go to **Dashboard → Simulate**
2. Select event type (e.g., Heavy Rainfall)
3. Pick affected zone and intensity
4. Click **Launch Simulation**
5. Watch cascade propagate across zones in real-time
6. Switch to **Map** tab to see alternate routes

---

## 📂 Project Structure

```
apps/
├── dashboard/         # Next.js authority dashboard (map, incidents, simulate)
└── citizen-app/       # PWA for incident reporting

services/
├── api/               # FastAPI backend (incidents, predict, reroute, repairs)
├── ml/                # Cascade propagation, LSTM forecasting, severity classification
└── ingest/            # IoT sensors & weather feeds → Kafka

data/
├── seed/              # Neo4j city graph initialization
└── models/            # Pre-trained LSTM weights

infra/
└── docker-compose.yml # Full local stack (8 services)

tests/                 # Unit & integration tests (16 total)
```

---

## 🧪 Testing

```bash
# All tests (16 total)
PYTHONPATH=. python -m pytest tests/ -v

# Cascade model tests
PYTHONPATH=. python -m pytest tests/ml/ -v

# API integration tests
PYTHONPATH=. python -m pytest tests/api/ -v
```

---

## 🔐 Environment Variables

| Variable | Purpose |
|---|---|
| `JWT_SECRET` | JWT token signing |
| `DATABASE_URL` | PostgreSQL connection |
| `REDIS_URL` | Redis connection |
| `KAFKA_BROKER` | Kafka bootstrap server |
| `NEO4J_URI` | Neo4j Bolt URI |
| `NEO4J_PASSWORD` | Neo4j password |
| `MAPBOX_TOKEN` | Mapbox GL JS access token (optional) |
| `OPENWEATHER_API_KEY` | Weather API key (optional) |

---

## 🔄 Common Commands

| Command | Purpose |
|---|---|
| `npm run generate:types` | Regenerate frontend TypeScript types from OpenAPI spec |
| `alembic upgrade head` | Run database migrations |
| `alembic downgrade -1` | Rollback last migration |

---

## 📜 License

MIT


]]>
