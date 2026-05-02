import asyncio
import json
import random
import os
import httpx
from datetime import datetime, timezone

from aiokafka import AIOKafkaProducer, AIOKafkaConsumer
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import sessionmaker

from services.api.database import engine
from services.api.models import WeatherEvent

KAFKA_BROKER = os.getenv("KAFKA_BROKER", "localhost:9092")
TOPIC = "urban.weather.raw"
OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY")

async def fetch_weather_data() -> dict:
    """Fetches real weather from OpenWeatherMap or falls back to a realistic mock."""
    if OPENWEATHER_API_KEY and OPENWEATHER_API_KEY != "your_openweather_api_key":
        # New York coordinates
        url = f"https://api.openweathermap.org/data/2.5/weather?lat=40.7128&lon=-74.0060&appid={OPENWEATHER_API_KEY}&units=metric"
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(url, timeout=5.0)
                if resp.status_code == 200:
                    data = resp.json()
                    # 1h rainfall in mm
                    rain = data.get("rain", {}).get("1h", 0.0)
                    condition = data.get("weather", [{}])[0].get("main", "Clear").lower()
                    return {"rainfall_mm": rain, "weather_condition": condition}
        except Exception as e:
            print(f"OpenWeather API failed: {e}. Falling back to mock data.")
            
    # Mock data
    conditions = ["clear", "clear", "clouds", "rain", "rain", "heavy_rain", "snow"]
    condition = random.choice(conditions)
    if condition == "heavy_rain":
        rain = random.uniform(15.0, 50.0)
    elif condition == "rain":
        rain = random.uniform(2.0, 15.0)
    else:
        rain = 0.0
        
    return {"rainfall_mm": rain, "weather_condition": condition}

async def simulate_weather():
    """Polls weather every 5 minutes and pushes to Kafka."""
    await asyncio.sleep(5)
    
    producer = AIOKafkaProducer(
        bootstrap_servers=KAFKA_BROKER,
        value_serializer=lambda v: json.dumps(v).encode('utf-8')
    )
    await producer.start()
    try:
        # Mocking 10 traffic zones to broadcast weather across the city
        zones = [f"TZ-{str(i).zfill(3)}" for i in range(1, 11)]
        
        while True:
            weather_data = await fetch_weather_data()
            
            for zone_id in zones:
                # Add slight localized noise per zone
                noise = random.uniform(-2.0, 2.0)
                local_rain = max(0.0, weather_data["rainfall_mm"] + noise)
                
                payload = {
                    "zone_id": zone_id,
                    "rainfall_mm": round(local_rain, 2),
                    "weather_condition": weather_data["weather_condition"],
                    "timestamp": datetime.now(timezone.utc).isoformat()
                }
                
                await producer.send_and_wait(TOPIC, payload)
            
            print(f"[{datetime.now().isoformat()}] Published weather events for {len(zones)} zones to {TOPIC}.")
            # Poll every 5 minutes (300 seconds)
            await asyncio.sleep(300)
    except Exception as e:
        print(f"Error in weather producer: {e}")
    finally:
        await producer.stop()

async def ingest_weather():
    """Consumes Kafka weather events and writes to PostgreSQL."""
    await asyncio.sleep(5)
    
    consumer = AIOKafkaConsumer(
        TOPIC,
        bootstrap_servers=KAFKA_BROKER,
        group_id="weather_ingest_group",
        value_deserializer=lambda v: json.loads(v.decode('utf-8'))
    )
    
    AsyncSessionLocal = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
    
    await consumer.start()
    print("Started Kafka consumer for Weather ingestion...")
    try:
        async for msg in consumer:
            data = msg.value
            
            async with AsyncSessionLocal() as session:
                event = WeatherEvent(
                    zone_id=data["zone_id"],
                    rainfall_mm=data["rainfall_mm"],
                    weather_condition=data["weather_condition"],
                    timestamp=datetime.fromisoformat(data["timestamp"])
                )
                session.add(event)
                await session.commit()
                
    except Exception as e:
        print(f"Error in weather consumer: {e}")
    finally:
        await consumer.stop()

async def main():
    await asyncio.gather(
        simulate_weather(),
        ingest_weather()
    )

if __name__ == "__main__":
    asyncio.run(main())
