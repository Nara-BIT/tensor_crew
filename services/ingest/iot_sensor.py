import asyncio
import json
import random
import os
from datetime import datetime, timezone

from aiokafka import AIOKafkaProducer, AIOKafkaConsumer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from services.api.database import engine
from services.api.models import SensorReading

KAFKA_BROKER = os.getenv("KAFKA_BROKER", "localhost:9092")
REDIS_URL = os.getenv("REDIS_URL", "redis://localhost:6379")
TOPIC = "urban.sensors.raw"

async def simulate_sensors():
    """Publishes mock sensor data to Kafka every 10 seconds."""
    # Wait for Kafka to boot properly
    await asyncio.sleep(5)
    
    producer = AIOKafkaProducer(
        bootstrap_servers=KAFKA_BROKER,
        value_serializer=lambda v: json.dumps(v).encode('utf-8')
    )
    await producer.start()
    try:
        sensor_ids = [f"SNR-{str(i).zfill(3)}" for i in range(1, 21)]
        types = ["drain_fill", "road_stress", "flood_depth"]
        
        while True:
            for sid in sensor_ids:
                s_type = random.choice(types)
                if s_type == "drain_fill":
                    val = random.uniform(0.0, 100.0) # percentage
                elif s_type == "road_stress":
                    val = random.uniform(0.0, 100.0) # percentage
                else:
                    val = random.uniform(0.0, 50.0)  # cm of flood depth
                    
                payload = {
                    "sensor_id": sid,
                    "type": s_type,
                    "value": round(val, 2),
                    "lat": round(random.uniform(40.7, 40.8), 6),
                    "lon": round(random.uniform(-74.0, -73.9), 6),
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
                
                await producer.send_and_wait(TOPIC, payload)
            
            print(f"[{datetime.now().isoformat()}] Published 20 sensor readings to {TOPIC}.")
            await asyncio.sleep(10)
    finally:
        await producer.stop()

async def ingest_sensors():
    """Consumes Kafka events, writes to Postgres, and updates Redis."""
    # Wait for Kafka to boot properly
    await asyncio.sleep(5)
    
    consumer = AIOKafkaConsumer(
        TOPIC,
        bootstrap_servers=KAFKA_BROKER,
        group_id="ingest_group",
        value_deserializer=lambda v: json.loads(v.decode('utf-8'))
    )
    
    redis_client = Redis.from_url(REDIS_URL, decode_responses=True)
    AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    await consumer.start()
    print("Started Kafka consumer for IoT ingestion...")
    try:
        async for msg in consumer:
            data = msg.value
            
            # 1. Update Redis Real-Time Cache
            # Storing latest reading per sensor. e.g. state:sensor:SNR-001
            cache_key = f"state:sensor:{data['sensor_id']}"
            await redis_client.hset(cache_key, mapping={
                "type": data["type"],
                "value": str(data["value"]),
                "timestamp": data["timestamp"]
            })
            
            # 2. Write historical log to PostgreSQL
            async with AsyncSessionLocal() as session:
                reading = SensorReading(
                    sensor_id=data["sensor_id"],
                    type=data["type"],
                    value=data["value"],
                    lat=data["lat"],
                    lon=data["lon"],
                    timestamp=datetime.fromisoformat(data["timestamp"])
                )
                session.add(reading)
                await session.commit()
                
    except Exception as e:
        print(f"Error in ingest consumer: {e}")
    finally:
        await consumer.stop()
        await redis_client.close()

async def main():
    await asyncio.gather(
        simulate_sensors(),
        ingest_sensors()
    )

if __name__ == "__main__":
    asyncio.run(main())
