<div align="center">

# ⚡ TensorCrew

### Self-Healing Urban Digital Twin

[![CI Tests](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml/badge.svg)](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14+-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

An event-driven ML platform that predicts cascading infrastructure failures, reroutes traffic in real-time, and automates repair workflows using a powerful city knowledge graph.

</div>

---

## Table of Contents

- [About](#about)
- [Architecture](#architecture)
- [Getting Started](#getting-started)
- [Usage](#usage)
- [Project Structure](#project-structure)
- [Environment Variables](#environment-variables)
- [Testing](#testing)
- [License](#license)

---

## About

TensorCrew is an Urban Digital Twin platform built for city resilience. It ingests a continuous stream of IoT sensor data, weather feeds, and a Neo4j city graph to model urban infrastructure — detecting anomalies, predicting failure cascades, and orchestrating automated responses in real-time.

---

## Architecture

TensorCrew is built around an event-driven architecture for real-time responsiveness.

| Layer | Technologies |
|---|---|
| **Frontend** | Next.js dashboard, MapLibre / Mapbox GL, Citizen PWA |
| **API** | FastAPI, async SQLAlchemy, JWT auth, NDJSON streaming |
| **Data** | PostgreSQL, Neo4j, Redis, Kafka |
| **ML Engine** | NetworkX BFS cascade propagation, PyTorch LSTM forecasting, Scikit-Learn severity classification |

---

## Getting Started

### Prerequisites

- **Docker & Docker Compose** v24+
- **Node.js** v18+
- **Python** v3.11+

### Quick Start (Windows)

```powershell
# 1. Clone the repository
git clone https://github.com/Nara-BIT/tensor_crew.git
cd tensor_crew

# 2. Run the installation script
.\setup.ps1

# 3. Start the local environment
.\start.ps1
```

### Local Service URLs

| Service | URL |
|---|---|
| 🗺️ Dashboard | http://localhost:3000 |
| 🎛️ API Docs | http://localhost:8000/docs |
| 📊 Neo4j Browser | http://localhost:7474 |

---

## Usage

### Running a Cascade Simulation

1. Open the **Dashboard** and go to **Simulate**
2. Select an **Event Type** (e.g. *Heavy Rainfall*)
3. Choose the **Affected Zone** and set the **Intensity**
4. Click **Launch Simulation**
5. Watch the cascade propagate across zones in real-time
6. Switch to the **Map** tab to see dynamic traffic rerouting

---

## Project Structure

```text
apps/
├── dashboard/          # Next.js authority dashboard (map, incidents, simulate)
└── citizen-app/        # PWA for citizen incident reporting

services/
├── api/                # FastAPI backend (incidents, predict, reroute, repairs)
├── ml/                 # Cascade propagation, LSTM forecasting, severity classification
└── ingest/             # IoT sensors & weather feeds → Kafka

data/
├── seed/               # Neo4j city graph initialization
└── models/             # Pre-trained LSTM weights

infra/
└── docker-compose.yml  # Full local stack (8 services)

tests/                  # Unit & integration tests
```

---

## Environment Variables

Create a `.env` file in the project root with the following variables:

| Variable | Purpose |
|---|---|
| `JWT_SECRET` | JWT token signing |
| `DATABASE_URL` | PostgreSQL connection string |
| `REDIS_URL` | Redis connection string |
| `KAFKA_BROKER` | Kafka bootstrap server |
| `NEO4J_URI` | Neo4j Bolt URI |
| `NEO4J_PASSWORD` | Neo4j password |
| `MAPBOX_TOKEN` | Mapbox GL JS access token *(optional)* |
| `OPENWEATHER_API_KEY` | OpenWeather API key *(optional)* |

---

## Testing

```bash
# Run all tests (16 total)
PYTHONPATH=. python -m pytest tests/ -v

# Run only cascade model tests
PYTHONPATH=. python -m pytest tests/ml/ -v

# Run only API integration tests
PYTHONPATH=. python -m pytest tests/api/ -v
```

### Common Commands

| Command | Purpose |
|---|---|
| `npm run generate:types` | Regenerate frontend TypeScript types from OpenAPI spec |
| `alembic upgrade head` | Run database migrations |
| `alembic downgrade -1` | Rollback last migration |

---

## License

This project is licensed under the **MIT License** — see the [LICENSE](LICENSE) file for details.
