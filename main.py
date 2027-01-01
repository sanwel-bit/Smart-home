import json
import time
from contextlib import asynccontextmanager
from pathlib import Path
import tinytuya
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from db import get_connection, init_db

LOCKED_DEVICES = [
    # "ОТОПЛЕНИЕ ДОМА",
]

BASE_DIR = Path(__file__).resolve().parent
DEVICES_FILE = BASE_DIR / "devices.json"
CONFIG_FILE = BASE_DIR / "tinytuya.json"

_last_cloud_poll = 0.0
_cloud_sensors = []

def load_tuya_devices() -> dict:
    if not DEVICES_FILE.exists():
        return {}
    try:
        data = json.loads(DEVICES_FILE.read_text(encoding="utf-8"))
        return {item["name"].strip(): item for item in data}
    except Exception:
        return {}

def find_tuya_device(devices_map: dict, db_name: str):
    for k, v in devices_map.items():
        if k.lower().startswith(db_name.lower()):
            return v
    return None

def get_device_client(dev_info: dict) -> tinytuya.OutletDevice:
    d = tinytuya.OutletDevice(
        dev_id=dev_info["id"],
        address=dev_info["ip"],
        local_key=dev_info["key"],
        version=float(dev_info.get("version", 3.3)),
    )
    d.set_socketTimeout(1.0)
    return d

def send_tuya_command(device_name: str, turn_on: bool) -> str:
    devices_map = load_tuya_devices()
    target = find_tuya_device(devices_map, device_name)

    if not target or not target.get("ip"):
        return "не найдено в devices.json"

    try:
        d = get_device_client(target)
        if "свет улица" in device_name.lower():
            d.set_multiple_values({"1": turn_on, "2": turn_on})
        else:
            d.set_status(turn_on, switch=1)
        return "выполнено"
    except Exception as e:
        return f"ошибка связи: {e}"

def sync_live_data(db_devices: list) -> tuple[list, list]:
    global _last_cloud_poll, _cloud_sensors
    devices_map = load_tuya_devices()
    rooms_result = []
    updated_devices = []

    for dev in db_devices:
        dev_dict = dict(dev)
        dev_dict["telemetry"] = "Нет связи"
        target = find_tuya_device(devices_map, dev_dict["name"])

        if target and target.get("ip"):
            try:
                d = get_device_client(target)
                status = d.status()
                dps = status.get("dps", {})
                name_low = dev_dict["name"].lower()

                if "1" in dps:
                    real_on = bool(dps["1"]) or bool(dps.get("2", False))
                    dev_dict["is_on"] = 1 if real_on else 0

                if "отопление" in name_low:
                    cur_t = round(dps.get("24", 0) / 10.0, 1)
                    set_t = round(dps.get("16", 0) / 10.0, 1)
                    is_heating = dps.get("3") == "heating"
                    heat_badge = "🔥 Греет" if is_heating else "⏸ Ожидание"
                    dev_dict["telemetry"] = f"{heat_badge} • Цель {set_t}°C"

                    if "24" in dps:
                        rooms_result.append({
                            "room": "Дом (термостат)",
                            "temperature": cur_t,
                            "badge": heat_badge,
                            "sub": f"Цель: {set_t}°C • Ручной",
                        })

                elif "сауна" in name_low or "гирлянд" in name_low:
                    power_w = round(dps.get("19", 0) / 10.0, 1)
                    volt_v = round(dps.get("20", 0) / 10.0, 1)
                    curr_a = round(dps.get("18", 0) / 1000.0, 2)
                    dev_dict["telemetry"] = f"⚡ {power_w} Вт • {volt_v} В • {curr_a} А"

                elif "свет улица" in name_low:
                    k1 = "Вкл" if dps.get("1") else "Выкл"
                    k2 = "Вкл" if dps.get("2") else "Выкл"
                    dev_dict["telemetry"] = f"Контур 1: {k1} • Контур 2: {k2}"

            except Exception:
                dev_dict["telemetry"] = "⚠️ Нет ответа"

        updated_devices.append(dev_dict)

    now = time.time()
    if CONFIG_FILE.exists() and (now - _last_cloud_poll > 60):
        try:
            cfg = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            cloud = tinytuya.Cloud(
                apiRegion=cfg["apiRegion"],
                apiKey=cfg["apiKey"],
                apiSecret=cfg["apiSecret"],
                apiDeviceID=cfg["apiDeviceID"],
            )
            garden_dev = find_tuya_device(devices_map, "Температура Садовый")
            if garden_dev:
                res = cloud.getstatus(garden_dev["id"])
                items = res.get("result", [])
                env_temp, env_hum, probe_temp, bat = None, None, None, "—"

                for item in items:
                    code = item.get("code", "").lower()
                    val = item.get("value")
                    if "ext" in code or "probe" in code:
                        probe_temp = round(val / 10.0, 1)
                    elif "temp" in code:
                        env_temp = round(val / 10.0, 1)
                    elif "humidity" in code:
                        env_hum = int(val)
                    elif "battery" in code:
                        bat_map = {"high": "100%", "middle": "50%", "low": "Низкий"}
                        bat = bat_map.get(str(val).lower(), str(val))

                parsed = []
                if env_temp is not None:
                    parsed.append({
                        "room": "Садовый (внутри)",
                        "temperature": env_temp,
                        "badge": f"💧 {env_hum if env_hum is not None else '--'}%",
                        "sub": f"База • 🔋 {bat}",
                    })
                if probe_temp is not None:
                    parsed.append({
                        "room": "Улица (щуп)",
                        "temperature": probe_temp,
                        "badge": "❄️ Снаружи",
                        "sub": f"Щуп • 🔋 {bat}",
                    })
                if parsed:
                    _cloud_sensors = parsed
            _last_cloud_poll = now
        except Exception:
            pass

    return updated_devices, rooms_result + _cloud_sensors

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title="Smart Home Hub", lifespan=lifespan)

@app.get("/", response_class=HTMLResponse)
def index():
    html_path = BASE_DIR / "index.html"
    return html_path.read_text(encoding="utf-8")

@app.post("/api/devices/{device_id}/toggle")
def toggle_device(device_id: int):
    with get_connection() as conn:
        device = conn.execute(
            "SELECT name, is_on FROM devices WHERE id = ?", (device_id,)
        ).fetchone()
        if not device:
            raise HTTPException(status_code=404, detail="Устройство не найдено")

        dev_name = device["name"]

        if dev_name in LOCKED_DEVICES:
            conn.execute(
                "INSERT INTO events (message, level) VALUES (?, 'warn')",
                (f"🔒 {dev_name} — управление заблокировано",),
            )
            conn.commit()
            return {"id": device_id, "is_on": bool(device["is_on"])}

        devices_map = load_tuya_devices()
        target = find_tuya_device(devices_map, dev_name)
        current_on = bool(device["is_on"])
        if target and target.get("ip"):
            try:
                dps = get_device_client(target).status().get("dps", {})
                if "1" in dps:
                    current_on = bool(dps["1"]) or bool(dps.get("2", False))
            except Exception:
                pass

        new_state = 0 if current_on else 1
        conn.execute("UPDATE devices SET is_on = ? WHERE id = ?", (new_state, device_id))

        status_msg = send_tuya_command(dev_name, bool(new_state))
        state_text = "включено" if new_state else "выключено"
        conn.execute(
            "INSERT INTO events (message, level) VALUES (?, 'info')",
            (f"🔘 {dev_name} — {state_text} ({status_msg})",),
        )
        conn.commit()
        return {"id": device_id, "is_on": bool(new_state)}

@app.get("/api/dashboard")
def get_dashboard():
    with get_connection() as conn:
        db_devices = conn.execute(
            "SELECT id, name, room, is_on FROM devices ORDER BY id"
        ).fetchall()

        live_devices, live_rooms = sync_live_data(db_devices)

        for d in live_devices:
            conn.execute("UPDATE devices SET is_on = ? WHERE id = ?", (d["is_on"], d["id"]))
        conn.commit()

        events = conn.execute(
            "SELECT message, level, created_at FROM events ORDER BY id DESC LIMIT 6"
        ).fetchall()

        return {
            "rooms": live_rooms,
            "devices": live_devices,
            "events": [dict(row) for row in events],
        }
