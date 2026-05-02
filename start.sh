#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# start.sh — TensorCrew Full Stack Launcher
# Usage:  bash start.sh
# ─────────────────────────────────────────────────────────────────────────────
set -e

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
PURPLE='\033[0;35m'
CYAN='\033[0;36m'
NC='\033[0m' # No Color
BOLD='\033[1m'

banner() {
  echo ""
  echo -e "${PURPLE}${BOLD}"
  echo "  ╔══════════════════════════════════════════════════════╗"
  echo "  ║        ⚡ TensorCrew — Urban Digital Twin ⚡        ║"
  echo "  ║           Full Stack Development Server              ║"
  echo "  ╚══════════════════════════════════════════════════════╝"
  echo -e "${NC}"
}

banner

# ── 1. Environment ───────────────────────────────────────────────────────────
if [ ! -f .env ]; then
  echo -e "${YELLOW}[setup]${NC} .env not found — copying from .env.example"
  cp .env.example .env
fi
source .env 2>/dev/null || true

# ── 2. Infrastructure ───────────────────────────────────────────────────────
echo -e "${BLUE}[infra]${NC} Starting Docker infrastructure containers..."
docker compose -f infra/docker-compose.yml up -d \
  postgres redis zookeeper kafka neo4j kafka-ui redis-commander 2>&1 | \
  sed "s/^/  ${BLUE}[docker]${NC} /"

echo -e "${BLUE}[infra]${NC} Waiting for services to become healthy..."
sleep 12

# ── 3. Backend ────────────────────────────────────────────────────────────────
echo -e "${GREEN}[api]${NC} Starting FastAPI backend on ${BOLD}http://localhost:8000${NC}"
(
  cd services/api
  PYTHONPATH=../.. uvicorn main:app --reload --host 0.0.0.0 --port 8000 2>&1 | \
    sed "s/^/${GREEN}[api]${NC} /"
) &
API_PID=$!

sleep 3

# ── 4. Dashboard ─────────────────────────────────────────────────────────────
echo -e "${CYAN}[dashboard]${NC} Starting Next.js dashboard on ${BOLD}http://localhost:3000${NC}"
(
  cd apps/dashboard
  npm run dev 2>&1 | sed "s/^/${CYAN}[dashboard]${NC} /"
) &
DASH_PID=$!

# ── 5. Citizen App ───────────────────────────────────────────────────────────
echo -e "${PURPLE}[citizen]${NC} Starting citizen PWA on ${BOLD}http://localhost:3001${NC}"
(
  cd apps/citizen-app
  npm run dev 2>&1 | sed "s/^/${PURPLE}[citizen]${NC}  /"
) &
CIT_PID=$!

# ── Summary ──────────────────────────────────────────────────────────────────
sleep 4
echo ""
echo -e "${BOLD}═══════════════════════════════════════════════════════════${NC}"
echo -e "  ${GREEN}✅ All services running!${NC}"
echo ""
echo -e "  ${GREEN}FastAPI Backend${NC}        → http://localhost:8000"
echo -e "  ${GREEN}Swagger Docs${NC}           → http://localhost:8000/docs"
echo -e "  ${GREEN}System Health${NC}          → http://localhost:8000/health"
echo -e "  ${CYAN}Dashboard${NC}              → http://localhost:3000"
echo -e "  ${PURPLE}Citizen App${NC}            → http://localhost:3001"
echo -e "  ${BLUE}Neo4j Browser${NC}          → http://localhost:7474"
echo -e "  ${BLUE}Kafka UI${NC}               → http://localhost:8080"
echo -e "  ${BLUE}Redis Commander${NC}        → http://localhost:8081"
echo ""
echo -e "${BOLD}═══════════════════════════════════════════════════════════${NC}"
echo -e "  Press ${RED}Ctrl+C${NC} to stop all services."
echo ""

# ── Cleanup on exit ──────────────────────────────────────────────────────────
cleanup() {
  echo ""
  echo -e "${RED}[stop]${NC} Shutting down all services..."
  kill $API_PID $DASH_PID $CIT_PID 2>/dev/null
  docker compose -f infra/docker-compose.yml down 2>/dev/null
  echo -e "${GREEN}[stop]${NC} All services stopped. Goodbye!"
  exit 0
}

trap cleanup SIGINT SIGTERM

# Wait for all background processes
wait
