<![CDATA[<div align="center">

# ⚡ TensorCrew

**Self-Healing Urban Digital Twin**

[![CI Tests](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml/badge.svg)](https://github.com/Nara-BIT/tensor_crew/actions/workflows/test.yml)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11+-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14+-000000?logo=nextdotjs&logoColor=white)](https://nextjs.org)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

An event-driven ML platform that predicts cascading infrastructure failures, reroutes traffic in real-time, and automates repair workflows using a powerful city knowledge graph.

</div>

---

## 📑 Table of Contents

- [About the Project](#-about-the-project)
- [Architecture](#-architecture)
- [Getting Started](#-getting-started)
- [Usage \& Demo](#-usage--demo)
- [Development](#-development)
  - [Project Structure](#-project-structure)
  - [Environment Variables](#-environment-variables)
  - [Testing](#-testing)
- [License](#-license)

---

## 🌟 About the Project

**TensorCrew** is a cutting-edge Urban Digital Twin designed to enhance city resilience. By utilizing a continuous stream of IoT sensor data, weather feeds, and a Neo4j city graph, the platform models urban infrastructure to instantly detect anomalies, predict failure cascades, and orchestrate automated, intelligent responses.

---

## 🏗 Architecture

The platform is designed around an event-driven architecture to ensure real-time responsiveness.

- **Frontend:** Next.js authority dashboard + MapLibre/Mapbox GL + Citizen reporting PWA
- **API Engine:** FastAPI with async SQLAlchemy, JWT auth, and NDJSON streaming
- **Data Layer:** PostgreSQL (Relational), Neo4j (Graph), Redis (Cache), Kafka (Event Streaming)
- **ML Engine:** NetworkX BFS cascade propagation + PyTorch LSTM forecasting + Scikit-Learn severity classification

---

## 🚀 Getting Started

Follow these steps to launch the entire stack locally with a single command.

### Prerequisites

Ensure you have the following installed:
- **Docker & Docker Compose** (v24+)
- **Node.js** (v18+)
- **Python** (v3.11+)

### Quick Start (Windows)

1. **Clone the repository**
   ```powershell
   git clone https://github.com/Nara-BIT/tensor_crew.git
   cd tensor_crew
   ```

2. **Run the installation script**
   ```powershell
   .\setup.ps1
   ```

3. **Start the local environment**
   ```powershell
   .\start.ps1
   ```

### Quick Access Links

Once the setup is complete, all services will be available locally:
- 🗺️ **Dashboard:** [http://localhost:3000](http://localhost:3000)
- 🎛️ **API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- 📊 **Neo4j Browser:** [http://localhost:7474](http://localhost:7474)

---

## 💡 Usage & Demo

### Cascade Simulation

Experience the core functionality of the TensorCrew engine by simulating a major urban event:

1. Open the **Dashboard** and navigate to **Simulate**.
2. Select an **Event Type** (e.g., *Heavy Rainfall*).
3. Choose the **Affected Zone** and adjust the **Intensity**.
4. Click **Launch Simulation**.
5. Observe the cascade propagating across zones in real-time.
6. Switch to the **Map** tab to view the system's dynamic traffic rerouting.

---

## 💻 Development

<details>
<summary><b>📂 View Project Structure</b></summary>

```text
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

tests/                 # Unit & integration tests
```

</details>

<br>

<details>
<summary><b>🔐 Environment Variables</b></summary>

The `.env` file requires the following configurations:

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

</details>

<br>

<details>
<summary><b>🧪 Testing Commands</b></summary>

```bash
# Run all tests (16 total)
PYTHONPATH=. python -m pytest tests/ -v

# Run only cascade model tests
PYTHONPATH=. python -m pytest tests/ml/ -v

# Run only API integration tests
PYTHONPATH=. python -m pytest tests/api/ -v
```

</details>

<br>

<details>
<summary><b>🔄 Common Commands</b></summary>

| Command | Purpose |
|---|---|
| `npm run generate:types` | Regenerate frontend TypeScript types from OpenAPI spec |
| `alembic upgrade head` | Run database migrations |
| `alembic downgrade -1` | Rollback last migration |

</details>

---

## 📜 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
]]>
