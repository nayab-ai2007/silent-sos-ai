import json
import os
import uuid
from fastapi import BackgroundTasks, Body, FastAPI, File, Form, UploadFile, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google import genai
from google.genai import types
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

GEMINI_KEY = os.environ.get("GEMINI_API_KEY", "")
ai_client = genai.Client(api_key=GEMINI_KEY) if GEMINI_KEY else None

active_dashboards: list[WebSocket] = []
alerts_history: list[dict] = []

def get_nearest_help(lat: float, lon: float):
  overpass_url = "https://overpass-api.de"
  query = f'[out:json];node["amenity"="police"](around:10000,{lat},{lon});out 1;'
  maps_link = f"https://google.com{lat},{lon}"
  try:
    res = requests.get(overpass_url, params={"data": query}, timeout=5).json()
    if res.get("elements"):
      name = (
          res["elements"][0]
          .get("tags", {})
          .get("name", "Nearest Police Station")
      )
      return {"police": name, "map": maps_link, "nhai": "1033"}
  except Exception:
    pass
  return {
      "police": "Nearest Police Station (10km)",
      "map": maps_link,
      "nhai": "1033",
  }

def analyze_multimodal_sos(
    front_path: str, back_path: str, audio_path: str, location_info: dict
):
  if not ai_client:
    return {
        "threat_level": "HIGH",
        "transcript": "Gemini key missing",
        "summary": "Front & Back photos captured.",
    }
  try:
    with open(front_path, "rb") as f:
      front_bytes = f.read()
    with open(back_path, "rb") as f:
      back_bytes = f.read()
    with open(audio_path, "rb") as f:
      aud_bytes = f.read()

    prompt = (
        "Analyze these 2 emergency SOS photos (Photo 1: Front camera user, Photo 2: Back camera suspect/surroundings) "
        "and the 5-second audio clip. Return a JSON object with exact keys: "
        '"threat_level" (CRITICAL/HIGH/MODERATE), "transcript" (spoken words in Hindi/English), '
        '"summary" (1-line description of suspect/surroundings + user + audio).'
    )

    candidate_models = [
        "gemini-2.5-flash",
        "gemini-3.5-flash-lite",
        "gemini-2.0-flash",
    ]
    for m in ai_client.models.list():
      if "flash" in m.name and "generateContent" in (
          m.supported_actions or []
      ):
        clean_name = m.name.replace("models/", "")
        if clean_name not in candidate_models:
          candidate_models.append(clean_name)

    for model_name in candidate_models:
      try:
        response = ai_client.models.generate_content(
            model=model_name,
            contents=[
                types.Part.from_bytes(data=front_bytes, mime_type="image/jpeg"),
                types.Part.from_bytes(data=back_bytes, mime_type="image/jpeg"),
                types.Part.from_bytes(data=aud_bytes, mime_type="audio/webm"),
                prompt,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            ),
        )
        parsed = json.loads(response.text)
        if isinstance(parsed, list) and len(parsed) > 0:
          parsed = parsed[0]
        return {
            "threat_level": parsed.get("threat_level", "HIGH"),
            "transcript": parsed.get("transcript", "Audio captured"),
            "summary": parsed.get(
                "summary", "Front & back evidence analyzed."
            ),
        }
      except Exception:
        continue
  except Exception:
    pass
  return {
      "threat_level": "HIGH",
      "transcript": "Audio captured",
      "summary": "Dual photos & audio received.",
  }

async def broadcast_alert(data: dict):
  for ws in active_dashboards[:]:
    try:
      await ws.send_json(data)
    except Exception:
      if ws in active_dashboards:
        active_dashboards.remove(ws)

async def process_background_tasks(
    alert_id: str, front_path: str, back_path: str, audio_path: str, loc_info: dict
):
  ai_report = analyze_multimodal_sos(
      front_path, back_path, audio_path, loc_info
  )
  for item in alerts_history:
    if item["alert_id"] == alert_id:
      item["ai_report"] = ai_report
      break
  await broadcast_alert(
      {"type": "AI_UPDATE", "alert_id": alert_id, "ai_report": ai_report}
  )

@app.get("/manifest.json")
async def get_manifest():
  return JSONResponse({
      "name": "Calculator",
      "short_name": "Calculator",
      "start_url": "/sos",
      "display": "standalone",
      "background_color": "#000000",
      "theme_color": "#000000",
  })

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
    photo_front: UploadFile = File(...),
    photo_back: UploadFile = File(...),
    audio: UploadFile = File(...),
):
  alert_id = str(uuid.uuid4())[:6].upper()
  front_path = f"uploads/{alert_id}_front.jpg"
  back_path = f"uploads/{alert_id}_back.jpg"
  audio_path = f"uploads/{alert_id}.webm"

  with open(front_path, "wb") as f:
    f.write(await photo_front.read())
  with open(back_path, "wb") as f:
    f.write(await photo_back.read())
  with open(audio_path, "wb") as f:
    f.write(await audio.read())

  loc_info = get_nearest_help(lat, lon)

  alert_data = {
      "type": "NEW_SOS",
      "alert_id": alert_id,
      "photo_front": f"/{front_path}",
      "photo_back": f"/{back_path}",
      "audio": f"/{audio_path}",
      "location": loc_info,
      "ai_report": None,
  }
  alerts_history.append(alert_data)

  await broadcast_alert(alert_data)
  background_tasks.add_task(
      process_background_tasks,
      alert_id,
      front_path,
      back_path,
      audio_path,
      loc_info,
  )
  return {"status": "SENT", "alert_id": alert_id}

@app.post("/api/update-location")
async def update_live_location(payload: dict = Body(...)):
  alert_id = payload.get("alert_id")
  lat = payload.get("lat")
  lon = payload.get("lon")
  new_map = f"https://google.com{lat},{lon}"
  for item in alerts_history:
    if item["alert_id"] == alert_id:
      item["location"]["map"] = new_map
      break
  await broadcast_alert(
      {"type": "LOC_UPDATE", "alert_id": alert_id, "map": new_map}
  )
  return {"status": "UPDATED"}
