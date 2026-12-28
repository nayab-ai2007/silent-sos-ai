import json
import os
import uuid
from fastapi import BackgroundTasks, FastAPI, File, Form, UploadFile, WebSocket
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


def analyze_multimodal_sos(
    photo_path: str, audio_path: str, location_info: dict
):
  if not ai_client:
    return {
        "threat_level": "HIGH",
        "transcript": "Gemini API key not added yet",
        "summary": "Photo & audio captured. Manual review required.",
    }
  try:
    with open(photo_path, "rb") as f:
      img_bytes = f.read()
    with open(audio_path, "rb") as f:
      aud_bytes = f.read()

    prompt = f"""
        You are an Emergency AI Triage System. Analyze this captured SOS photo and audio clip.
        Location Info: {location_info}
        Return strictly valid JSON with these 3 keys:
        - "threat_level": "CRITICAL", "HIGH", or "MODERATE"
        - "transcript": exact words spoken in Hindi/English from audio (or "Background noise/silence")
        - "summary": 1-line description combining what is visible in the photo and heard in the audio
        """

    # Auto-find active Gemini model so 404 never happens
    models_to_try = [
        "gemini-2.5-flash",
        "gemini-3-flash-preview",
        "gemini-2.5-pro",
    ]
    try:
      for m in ai_client.models.list():
        if "flash" in m.name.lower() or "pro" in m.name.lower():
          clean_name = m.name.replace("models/", "")
          if clean_name not in models_to_try:
            models_to_try.insert(0, clean_name)
    except Exception:
      pass

    last_err = ""
    for model_name in models_to_try:
      try:
        response = ai_client.models.generate_content(
            model=model_name,
            contents=[
                types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
                types.Part.from_bytes(data=aud_bytes, mime_type="audio/webm"),
                prompt,
            ],
            config=types.GenerateContentConfig(
                response_mime_type="application/json"
            ),
        )
        return json.loads(response.text)
      except Exception as e:
        last_err = str(e)
        continue

    return {
        "threat_level": "HIGH",
        "transcript": "Audio/Image captured",
        "summary": f"AI Note: {last_err[:100]}",
    }
  except Exception as e:
    return {
        "threat_level": "HIGH",
        "transcript": "Audio/Image captured",
        "summary": f"AI Note: {str(e)[:80]}",
    }


async def broadcast_alert(data: dict):
  for ws in active_dashboards[:]:
    try:
      await ws.send_json(data)
    except Exception:
      if ws in active_dashboards:
        active_dashboards.remove(ws)


async def process_background_tasks(
    alert_id: str, photo_path: str, audio_path: str, location_info: dict
):
  ai_report = analyze_multimodal_sos(photo_path, audio_path, location_info)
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


@app.get("/api/alerts")
async def get_all_alerts():
  return {"alerts": alerts_history}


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
  background_tasks.add_task(
      process_background_tasks, alert_id, photo_path, audio_path, loc_info
  )
  return {"status": "SENT", "alert_id": alert_id}
