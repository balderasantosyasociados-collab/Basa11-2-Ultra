import os
import re
import ssl
import json
import time
import wave
import shutil
import asyncio
import urllib3
import requests
import numpy as np
from datetime import datetime, timezone
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from pydantic import BaseModel
from github import Github, Auth
from google import genai
from google.genai import types

# ==============================================================================
# 1. CONFIGURACIÓN GLOBAL Y PARCHE SSL PARA PRODUCCIÓN EN LA NUBE
# ==============================================================================
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
try:
    ssl._create_default_https_context = ssl._create_unverified_context
except Exception:
    pass


# ==============================================================================
# 2. NÚCLEO AUTÓNOMO DE AUTO-REPARACIÓN, IA Y MULTI-NUBE (BasaAutonomousCore)
# ==============================================================================
class BasaAutonomousCore:
    """Núcleo autónomo 24/7: auto-reparación <5s, síntesis WAV, IA v1beta y Multi-Nube."""

    def __init__(self):
        self.backup_dir = ".basa_cloud_mirror"
        self.media_dir = "basa_media_vault"
        os.makedirs(self.backup_dir, exist_ok=True)
        os.makedirs(self.media_dir, exist_ok=True)
        self.load_runtime_secrets()

    def get_secret(self, key: str, default: str = "") -> str:
        """Lee variables de entorno de producción (Render, Railway, Docker, etc.)."""
        return os.getenv(key, default).strip()

    def load_runtime_secrets(self):
        self.backend_url = self.get_secret("BACKEND", "").rstrip("/")
        self.gemini_key = self.get_secret("GEMINI_API_KEY", "")
        self.github_token = self.get_secret("GITHUB_TOKEN", "")
        self.github_repo = self.get_secret("GITHUB_REPO", "")
        self.webhook_url = self.get_secret("WEBHOOK_URL", "")
        self.firebase_json = self.get_secret("FIREBASE_CREDENTIALS", "")

    def get_gemini_client(self):
        """Inicializa el cliente oficial google-genai en versión v1beta."""
        if not self.gemini_key:
            return None
        return genai.Client(
            api_key=self.gemini_key,
            http_options=types.HttpOptions(api_version="v1beta")
        )

    def validate_repo_name(self, repo_name: str) -> bool:
        """Valida formato estricto usuario/repositorio antes de operar en GitHub."""
        return bool(re.match(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$", repo_name.strip()))

    def create_snapshot_backup(self, files=("main.py", "requirements.txt")):
        """Crea copia de seguridad íntegra local para recuperación instantánea (<5s)."""
        for f in files:
            if os.path.exists(f):
                try:
                    with open(f, "r", encoding="utf-8") as src:
                        content = src.read()
                    if f.endswith(".py"):
                        compile(content, f, "exec")
                    shutil.copy2(f, os.path.join(self.backup_dir, f"{f}.bak"))
                except Exception:
                    pass

    def self_heal_watchdog(self, target_files=("main.py",)) -> list:
        """Motor de análisis y auto-reparación en < 5 segundos ante corrupción o fallos."""
        t_start = time.time()
        reports = []
        client = self.get_gemini_client()

        for fname in target_files:
            if not os.path.exists(fname):
                bak_path = os.path.join(self.backup_dir, f"{fname}.bak")
                if os.path.exists(bak_path):
                    shutil.copy2(bak_path, fname)
                    reports.append(f"Restaurado {fname} desde espejo local en {time.time()-t_start:.2f}s")
                continue

            try:
                with open(fname, "r", encoding="utf-8") as f:
                    code = f.read()
                if len(code.strip()) < 50:
                    raise ValueError("Archivo vacío o truncado")
                compile(code, fname, "exec")
                shutil.copy2(fname, os.path.join(self.backup_dir, f"{fname}.bak"))
            except Exception as err:
                repaired = False
                if client and (time.time() - t_start) < 3.5:
                    try:
                        prompt = (
                            f"Corrige el siguiente error de sintaxis o corrupción en {fname}: {err}.\n"
                            f"Devuelve ÚNICAMENTE el código Python completo y válido sin bloques markdown:\n\n{code[:12000]}"
                        )
                        resp = client.models.generate_content(
                            model="gemini-2.5-flash",
                            contents=prompt
                        )
                        fixed_code = resp.text.replace("```python", "").replace("```", "").strip()
                        compile(fixed_code, fname, "exec")
                        with open(fname, "w", encoding="utf-8") as out:
                            out.write(fixed_code)
                        reports.append(f"Auto-reparado {fname} con IA v1beta en {time.time()-t_start:.2f}s")
                        repaired = True
                    except Exception:
                        repaired = False

                if not repaired:
                    bak_path = os.path.join(self.backup_dir, f"{fname}.bak")
                    if os.path.exists(bak_path):
                        shutil.copy2(bak_path, fname)
                        reports.append(f"Recuperado {fname} desde snapshot verificado en {time.time()-t_start:.2f}s")
                    else:
                        reports.append(f"Alerta en {fname}: {err} (sin snapshot previo)")

        if not reports:
            reports.append(f"Integridad 100/100 verificada en {time.time()-t_start:.2f}s")
        return reports

    def synthesize_wav_track(self, title: str, bpm: int = 122, duration_sec: int = 8) -> str:
        """Sintetiza una pista WAV real lista para emitir o consumir vía API."""
        sample_rate = 44100
        t = np.linspace(0, duration_sec, int(sample_rate * duration_sec), endpoint=False)
        beat_freq = bpm / 60.0
        chord = (
            0.35 * np.sin(2 * np.pi * 220.0 * t)
            + 0.25 * np.sin(2 * np.pi * 277.18 * t)
            + 0.20 * np.sin(2 * np.pi * 329.63 * t)
        )
        pulse = 0.5 * (1.0 + np.sin(2 * np.pi * beat_freq * t))
        audio = np.clip(chord * pulse, -0.95, 0.95)
        pcm = (audio * 32767).astype(np.int16)

        safe_name = re.sub(r"[^a-zA-Z0-9_-]", "_", title)[:40]
        filename = os.path.join(self.media_dir, f"{safe_name}_{int(time.time())}.wav")
        with wave.open(filename, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(pcm.tobytes())
        return filename

    def replicate_multicloud(self, data: dict) -> dict:
        """Guarda y sincroniza la producción en Bóveda Local, GitHub y Webhook externo."""
        status = {"local_vault": False, "github": False, "webhook": False}

        # 1. Guardar en Bóveda JSON Local
        vault_file = os.path.join(self.media_dir, "basa_multicloud_catalog.json")
        catalog = []
        if os.path.exists(vault_file):
            try:
                with open(vault_file, "r", encoding="utf-8") as f:
                    catalog = json.load(f)
            except Exception:
                catalog = []
        catalog.insert(0, data)
        catalog = catalog[:200]  # Mantener últimos 200 registros óptimos
        with open(vault_file, "w", encoding="utf-8") as f:
            json.dump(catalog, f, indent=2, ensure_ascii=False)
        status["local_vault"] = True

        # 2. Sincronizar con GitHub si hay credenciales válidas
        if self.github_token and self.validate_repo_name(self.github_repo):
            try:
                g = Github(auth=Auth.Token(self.github_token))
                repo = g.get_repo(self.github_repo)
                gh_path = "catalog/basa_multicloud_catalog.json"
                content_str = json.dumps(catalog, indent=2, ensure_ascii=False)
                try:
                    existing = repo.get_contents(gh_path)
                    repo.update_file(
                        gh_path,
                        f"Sync autónomo BASA {data.get('timestamp', '')}",
                        content_str,
                        existing.sha
                    )
                except Exception:
                    repo.create_file(
                        gh_path,
                        f"Init catálogo BASA {data.get('timestamp', '')}",
                        content_str
                    )
                status["github"] = True
            except Exception as e:
                status["github_error"] = str(e)

        # 3. Notificar a cualquier aplicación externa vía Webhook
        if self.webhook_url:
            try:
                r = requests.post(self.webhook_url, json=data, timeout=5, verify=False)
                status["webhook"] = r.status_code < 400
            except Exception as e:
                status["webhook_error"] = str(e)

        return status

    def generate_trending_production(self) -> dict:
        """Analiza tendencias actuales con Gemini v1beta, crea guion 5K y pista WAV."""
        client = self.get_gemini_client()
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        trend_data = {
            "timestamp": timestamp,
            "tema_tendencia": "Cyber-Retrowave Latino & Documentales Sci-Fi 5K",
            "titulo_cancion": "Pulso Orbital Banda A",
            "bpm": 124,
            "guion_locutor": "Estás escuchando BASA Radio AI Studio en transmisión autónoma Dual-Band 24/7.",
            "concepto_serie_5k": {
