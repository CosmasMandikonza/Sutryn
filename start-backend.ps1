# Sutryn — Start Backend (Windows PowerShell)
# Run from the repository root
cd backend
py -3 -m pip install fastapi "uvicorn[standard]" sqlmodel python-multipart aiofiles "pydantic-settings" httpx --quiet
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
py -3 -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
