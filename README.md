# 🚨 StealthGuard AI — Multi-Modal Emergency & Highway SOS System

A real-time, stealth-triggered personal & highway safety system powered by **FastAPI** and **Google Gemini Multi-Modal AI**.

## 🔗 Live Demo Links
- **Live Control Room Dashboard:** https://onrender.com
- **Disguised SOS Trigger (Calculator UI):** https://onrender.com *(Tap `=` 3 times quickly to trigger)*

## ✨ Key Features
1. **Disguised Stealth Trigger (PWA):** Looks like a standard calculator; tapping `=` 3 times switches to a black stealth screen and silently captures GPS location, camera photo, and live audio.
2. **Instant Control Room Sync:** Uses an asynchronous FastAPI backend to immediately dispatch evidence to the live responder dashboard.
3. **Geospatial Help Finder:** Queries OpenStreetMap (Overpass API) to locate the nearest police station and provides direct Google Maps coordinates + NHAI Highway Helpline (`1033`).
4. **Multi-Modal AI Triage (`google-genai`):** Analyzes both captured image and audio simultaneously to transcribe speech, assess threat severity (`CRITICAL` / `HIGH` / `MODERATE`), and generate a 1-line situational summary.

## 🛠️ Tech Stack
- **Backend:** Python, FastAPI, Uvicorn, Async Background Tasks
- **AI Engine:** Google Gemini Multi-Modal (`google-genai` SDK — Vision + Audio)
- **Geolocation:** OpenStreetMap Overpass API
- **Frontend:** HTML5, JavaScript, MediaDevices API, Progressive Web App (PWA)
- **Deployment:** Render Cloud
## 🏗️ System Architecture

```text
+-----------------------------------------------------------------------+

|                        CLIENT LAYER (Mobile PWA)                      |
|  [Disguised Calculator UI] ---> (3x '=' Rapid Tap Trigger)            |
|         │                                                             |
|         ├──► Stealth Black Screen Overlay                             |
|         ├──► HTML5 Geolocation API (Live GPS Coordinates)             |
|         └──► MediaDevices API (Silent Photo + 15s Audio Capture)      |
+-----------------------------------+-----------------------------------+
                                    │ HTTPS POST (Multipart Form-Data)
                                    ▼
+-----------------------------------------------------------------------+

|                     BACKEND & AI LAYER (FastAPI)                      |
|  [/api/sos-trigger Endpoint]                                          |
|         │                                                             |
|         ├──► 1. Geospatial Lookup (OpenStreetMap Overpass API)        |
|         │       └──► Finds Nearest Police Station (5km) & NHAI 1033   |
|         │                                                             |
|         ├──► 2. Instant Real-Time Broadcast (WebSockets /ws)          |
|         │       └──► Pushes Photo, Audio & Map Link to Control Room   |
|         │                                                             |
|         └──► 3. Async Background AI Triage (Google Gemini)            |
|                 ├──► Multimodal Vision + Audio Analysis               |
|                 └──► Outputs Threat Level, Transcript & Summary       |
+-----------------------------------------------------------------------+
```
