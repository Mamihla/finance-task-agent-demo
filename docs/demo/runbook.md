# Local Runbook

This runbook describes how to run the public demo locally. Commands assume a Windows PowerShell environment and the repository root as the working directory.

## Install Dependencies

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Frontend:

```powershell
cd .\web
npm install
npm run build
cd ..
```

## Configure Environment

Create a local `.env` file from `.env.example` and fill in the required keys:

```powershell
Copy-Item .env.example .env
```

Do not commit `.env` or print API keys in logs.

## Start the Product

```powershell
.\venv\Scripts\python.exe .\webapp.py
```

Default URL:

```text
http://127.0.0.1:8000/
```

## Frontend Development Mode

Run the backend and frontend in separate terminals:

```powershell
.\venv\Scripts\python.exe .\webapp.py
```

```powershell
cd .\web
npm run dev
```

## Verification

Backend:

```powershell
.\venv\Scripts\python.exe -m pytest
```

Frontend:

```powershell
cd .\web
npm test
npm run build
```
