 contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic ifrommport BaseModel
from db import get_connection, init_db

# НАСТРОЙКА: Порог температуры (в градусах), ниже которого срабатывает автоматика
MIN_TEMP_THRESHOLD = 18.0

# НАСТРОЙКА: Точное название устройства из db.py, которое должно включаться при холоде
HEATER_DEVICE_NAME = "Котёл отопления"


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(title="Smart Home Hub", lifespan=lifespan)


class SensorData(BaseModel):
    room: str
    temperature: float
    humidity: float


@app.get("/", response_class=HTMLResponse)
def index():
    with open("index.html", "r", encoding="utf-8") as f:
        return f.read()


@app.post("/api/sensors")
def receive_sensor(data: SensorData):
    with get_connection() as conn:
        conn.execute(
            "INSERT INTO readings (room, temperature, humidity) VALUES (?, ?, ?)",
            (data.room, data.temperature, data.humidity),
        )

        # НАСТРОЙКА: Правило автоматики при падении температуры.
        # Можно добавить условие по конкретной комнате, например:
        # if data.room == "Котельная" and data.temperature < MIN_TEMP_THRESHOLD:
        if data.temperature < MIN_TEMP_THRESHOLD:
            conn.execute(
                "UPDATE devices SET is_on = 1 WHERE name = ?", (HEATER_DEVICE_NAME,)
            )
            conn.execute(
                "INSERT INTO events (message, level) VALUES (?, 'warn')",
                (
                    f"❄️ Холодно ({data.temperature}°C, {data.room}) — {HEATER_DEVICE_NAME} включён",
                ),
            )
    return {"status": "ok"}


@app.post("/api/devices/{device_id}/toggle")
def toggle_device(device_id: int):
    with get_connection() as conn:
        device = conn.execute(
            "SELECT name, is_on FROM devices WHERE id = ?", (device_id,)
        ).fetchone()
        if not device:
            raise HTTPException(status_code=404, detail="Устройство не найдено")

        new_state = 0 if device["is_on"] else 1
        conn.execute("UPDATE devices SET is_on = ? WHERE id = ?", (new_state, device_id))

        # НАСТРОЙКА: Сюда добавляется реальная отправка сигнала на умную розетку/реле.
        # Например, для реле с прошивкой по  IP:
        # import urllib.request
        # cmd = "ON" if new_state else "OFF"
        # urllib.request.urlopen(f"http://192.168.1{cmd}")

        state_text = "включено" if new_state else "выключено"
        conn.execute(
            "INSERT INTO events (message, level) VALUES (?, 'info')",
            (f"🔘 {device['name']} — {state_text} вручную",),
        )
        return {"id": device_id, "is_on": bool(new_state)}


@app.get("/api/dashboard")
def get_dashboard():
    with get_connection() as conn:
        rooms = conn.execute("""
            SELECT 
                r.room,
                r.temperature,
                r.humidity,
                r.created_at,
                ROUND((SELECT AVG(temperature) FROM readings WHERE room = r.room), 1) AS avg_temp
            FROM readings r
            WHERE r.id IN (SELECT MAX(id) FROM readings GROUP BY room)
            ORDER BY r.room
        """).fetchall()

        devices = conn.execute(
            "SELECT id, name, room, is_on FROM devices ORDER BY id"
        ).fetchall()

        # НАСТРОЙКА: LIMIT 8 — сколько последних событий показывать в журнале на экране
        events = conn.execute(
            "SELECT message, level, created_at FROM events ORDER BY id DESC LIMIT 8"
        ).fetchall()

        return {
            "rooms": [dict(row) for row in rooms],
            "devices": [dict(row) for row in devices],
            "events": [dict(row) for row in events],
        }
