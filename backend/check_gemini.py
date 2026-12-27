"""Run `python check_gemini.py` to see why Gemini is or is not replying."""
from app.config import settings

if settings.llm_provider == "fake":
    raise SystemExit("LLM_PROVIDER is 'fake', so you only see sample text. Set it to gemini in backend/.env")
if not settings.llm_configured:
    raise SystemExit("GEMINI_API_KEY or GEMINI_MODEL is missing. Copy .env.example to .env and fill it.")

from google import genai

try:
    client = genai.Client(api_key=settings.gemini_api_key)
    reply = client.models.generate_content(model=settings.gemini_model, contents="Reply with: OK")
    print("Gemini works:", reply.text)
except Exception as exc:
    print("Gemini failed:", exc)
