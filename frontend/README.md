# InvoMind Frontend

React 19 + TypeScript + Vite + Tailwind CSS v4 frontend for the **InvoMind** Agentic AI-Based Intelligent Invoice Processing System.

## Tech Stack

- **React 19** + **TypeScript 5**
- **Vite 6** (with `/api` and `/health` dev proxy to `http://127.0.0.1:8000`)
- **Tailwind CSS v4** (`@tailwindcss/vite`)
- **React Router DOM v7**
- **Lucide React** icons

## Environment Variables

Copy `.env.example` to `.env` if needed:

- `VITE_API_BASE_URL` — Leave empty during local `vite` development so requests go through the Vite proxy (`/api/*` -> `http://127.0.0.1:8000`). Set this to your deployed backend origin (for example `https://api.example.com`) when building standalone static assets.

## Local Development

Make sure the backend API is running on `http://127.0.0.1:8000` first, then start the frontend:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:3000`.

### Windows PowerShell Troubleshooting

1. **PowerShell execution policy blocks `npm.ps1`:**
   Run via Node or `cmd.exe`:
   ```powershell
   node "C:\Program Files\nodejs\node_modules\npm\bin\npm-cli.js" install
   node .\node_modules\vite\bin\vite.js --port 3000 --host 127.0.0.1
   ```
2. **Spawn `ENOENT` or misconfigured `ComSpec` during `npm install` / `vite`:**
   Reset `ComSpec` in your current PowerShell session:
   ```powershell
   $env:ComSpec = "C:\Windows\System32\cmd.exe"
   ```

## Typechecking & Production Build

```powershell
node .\node_modules\typescript\bin\tsc -b
node .\node_modules\vite\bin\vite.js build
```

For production deployments where the frontend is served from a different origin than the FastAPI server:
1. Set `VITE_API_BASE_URL` in `frontend/.env` before running `vite build`.
2. Add your frontend origin to `ALLOWED_ORIGINS` in `backend/.env`.
