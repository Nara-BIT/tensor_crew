# ─────────────────────────────────────────────────────────────────────────────
# TensorCrew — Development Makefile
# ─────────────────────────────────────────────────────────────────────────────

.PHONY: setup infra backend frontend citizen seed all stop test types health

COMPOSE = docker compose -f infra/docker-compose.yml

# ── Setup ────────────────────────────────────────────────────────────────────
setup:
	@echo "📦 Setting up TensorCrew development environment..."
	@test -f .env || cp .env.example .env && echo "  ✅ .env created"
	@cd apps/dashboard && npm install && echo "  ✅ Dashboard deps installed"
	@cd apps/citizen-app && npm install && echo "  ✅ Citizen app deps installed"
	@pip install -r services/api/requirements.txt && echo "  ✅ Python deps installed"
	@echo "🎉 Setup complete! Run 'make all' to start everything."

# ── Infrastructure (Docker containers only) ──────────────────────────────────
infra:
	@echo "🐳 Starting infrastructure containers..."
	$(COMPOSE) up -d postgres redis zookeeper kafka neo4j kafka-ui redis-commander
	@echo ""
	@echo "  PostgreSQL  → localhost:5432"
	@echo "  Redis       → localhost:6379"
	@echo "  Kafka       → localhost:9092"
	@echo "  Neo4j       → localhost:7474"
	@echo "  Kafka UI    → localhost:8080"
	@echo "  Redis Cmdr  → localhost:8081"

# ── Backend (FastAPI with hot-reload) ────────────────────────────────────────
backend:
	@echo "🚀 Starting FastAPI backend on http://localhost:8000..."
	cd services/api && PYTHONPATH=../.. uvicorn main:app --reload --host 0.0.0.0 --port 8000

# ── Frontend (Next.js dashboard) ─────────────────────────────────────────────
frontend:
	@echo "🖥️  Starting dashboard on http://localhost:3000..."
	cd apps/dashboard && npm run dev

# ── Citizen PWA ──────────────────────────────────────────────────────────────
citizen:
	@echo "📱 Starting citizen app on http://localhost:3001..."
	cd apps/citizen-app && npm run dev

# ── Seed data ────────────────────────────────────────────────────────────────
seed:
	@echo "🌱 Seeding databases..."
	PYTHONPATH=. python data/seed/seed_city_graph.py

# ── Run all services ─────────────────────────────────────────────────────────
all: infra
	@echo ""
	@echo "⏳ Waiting for infrastructure to become healthy..."
	@sleep 10
	@echo "🚀 Starting all application services in parallel..."
	@$(MAKE) -j3 backend frontend citizen

# ── Stop everything ──────────────────────────────────────────────────────────
stop:
	@echo "🛑 Stopping all containers..."
	$(COMPOSE) down
	@echo "✅ All containers stopped."

# ── Run tests ────────────────────────────────────────────────────────────────
test:
	PYTHONPATH=. python -m pytest tests/ -v --tb=short

# ── Regenerate TypeScript types ──────────────────────────────────────────────
types:
	npm run generate:types

# ── Quick health check ──────────────────────────────────────────────────────
health:
	@curl -s http://localhost:8000/health | python -m json.tool
