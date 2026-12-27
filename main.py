import json
import os
import uuid
from fastapi import BackgroundTasks, FastAPI, File, Form, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from groq import Groq
import requests

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

os.makedirs("uploads", exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")

client = Groq(api_key=os.environ.get("GROQ_API_KEY", "YOUR_GROQ_API_KEY"))

active_dashboards: list[WebSocket] = []
alerts_history: list[dict] = []


def get_nearest_help(lat: float, lon: float):
  overpass_url = "https://overpass-api.de"
  query = f'[out:json];node["amenity"="police"](around:5000,{lat},{lon});out 1;'
  try:
    res = requests.get(overpass_url, params={"data": query}, timeout=5).json()
    if res.get("elements"):
      name = (
          res["elements"][0]
          .get("tags", {})
          .get("name", "Nearest Police Station")
      )
      return {
          "police": name,
          "map": f"https://google.com{lat},{lon}",
          "nhai": "1033",
      }
  except Exception:
    pass
  return {
      "police": "Local Police Station (5km)",
      "map": f"https://google.com{lat},{lon}",
      "nhai": "1033",
  }


def analyze_distress(audio_path: str, location_info: dict):
  try:
    with open(audio_path, "rb") as file:
      transcription = client.audio.transcriptions.create(
          file=(audio_path, file.read()),
          model="whisper-large-v3-turbo",
      )
    spoken_text = transcription.text

    prompt = f"""
        Emergency SOS Audio Transcript: "{spoken_text}"
        Location: {location_info}
        Analyze threat and return strictly JSON:
        {{"threat_level": "CRITICAL/HIGH/MODERATE", "summary": "1 line summary"}}
        """
    chat = client.chat.completions.create(
        messages=[{"role": "user", "content": prompt}],
        model="llama-3.1-8b-instant",
        response_format={"type": "json_object"},
    )
    report = json.loads(chat.choices[0].message.content)
    report["transcript"] = spoken_text
    return report
  except Exception:
    return {
        "threat_level": "HIGH",
        "summary": "Audio captured, manual check needed.",
        "transcript": "AI key not set or audio unclear",
    }


async def broadcast_alert(data: dict):
  for ws in active_dashboards[:]:
    try:
      await ws.send_json(data)
    except Exception:
      if ws in active_dashboards:
        active_dashboards.remove(ws)


async def run_ai_background(
    alert_id: str, audio_path: str, location_info: dict
):
  ai_report = analyze_distress(audio_path, location_info)
  for item in alerts_history:
    if item["alert_id"] == alert_id:
      item["ai_report"] = ai_report
      break
  await broadcast_alert(
      {"type": "AI_UPDATE", "alert_id": alert_id, "ai_report": ai_report}
  )


@app.get("/", response_class=HTMLResponse)
async def get_dashboard():
  with open("index.html", "r", encoding="utf-8") as f:
    return f.read()


@app.get("/sos", response_class=HTMLResponse)
async def get_trigger():
  with open("trigger.html", "r", encoding="utf-8") as f:
    return f.read()


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
  await websocket.accept()
  active_dashboards.append(websocket)
  await websocket.send_json({"type": "HISTORY", "alerts": alerts_history})
  try:
    while True:
      await websocket.receive_text()
  except Exception:
    if websocket in active_dashboards:
      active_dashboards.remove(websocket)


@app.post("/api/sos-trigger")
async def trigger_sos(
    background_tasks: BackgroundTasks,
    lat: float = Form(...),
    lon: float = Form(...),
    photo: UploadFile = File(...),
    audio: UploadFile = File(...),
):
  alert_id = str(uuid.uuid4())[:6].upper()
  photo_path = f"uploads/{alert_id}.jpg"
  audio_path = f"uploads/{alert_id}.webm"

  with open(photo_path, "wb") as f:
    f.write(await photo.read())
  with open(audio_path, "wb") as f:
    f.write(await audio.read())

  loc_info = get_nearest_help(lat, lon)

  alert_data = {
      "type": "NEW_SOS",
      "alert_id": alert_id,
      "photo": f"/{photo_path}",
      "audio": f"/{audio_path}",
      "location": loc_info,
      "ai_report": None,
  }
  alerts_history.append(alert_data)

  await broadcast_alert(alert_data)
  background_tasks.add_task(run_ai_background, alert_id, audio_path, loc_info)
  return {"status": "SENT", "alert_id": alert_id}

