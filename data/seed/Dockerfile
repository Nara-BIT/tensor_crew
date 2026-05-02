# data/seed/Dockerfile
# Lightweight Python image that runs the seed script once and exits.

FROM python:3.12-slim

WORKDIR /app

# Install seed dependencies only
COPY data/seed/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

# Copy seed script
COPY data/seed/seed_city_graph.py /app/seed_city_graph.py

CMD ["python", "seed_city_graph.py"]
