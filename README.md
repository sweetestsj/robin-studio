# 로빈스튜디오 (Robin Studio)

Mobile-first Korean family memory PWA (`로빈네컷` · `카드뉴스` · `시네마틱` · `보관함`).
See [CLAUDE.md](CLAUDE.md) for engineering rules and [ROADMAP.md](ROADMAP.md) for milestones. Fonts in `backend/assets/fonts` are licensed under SIL OFL 1.1 (license files alongside).

## Quickstart (Prototype with 100 Text-Free Mock Photos)

1. Start the full stack (Postgres `pgvector`, MinIO, FastAPI, Vite PWA):
   ```bash
   docker compose up --build
   ```

2. Download 100 clean, text-free CC0 photography samples locally (gitignored in `backend/data/seed_photos/`):
   ```bash
   cd backend
   python -m worker.seed download --count 100 --dir data/seed_photos
   ```

3. Ingest them into MinIO + Postgres through the M1 Vault Worker pipeline (burst dedup, 1600px downscale, Korean+English tags, 768-dim `pgvector` embeddings):
   ```bash
   # $0 offline prototype mode (no Gemini API key needed):
   ROBIN_DATABASE_URL=postgresql://robin:robin@localhost:5432/robin \
   ROBIN_S3_ENDPOINT_URL=http://localhost:9000 \
   python -m worker.seed ingest --dir data/seed_photos

   # Or with live Gemini Vision tagging + embeddings:
   ROBIN_GEMINI_API_KEY=... python -m worker.seed ingest --dir data/seed_photos --use-gemini
   ```

4. Open the PWA at `http://localhost:5173` — or expose it over **Tailscale HTTPS** to test on Android Chrome / iPhone Safari (enables PWA install & native Share Sheet):
   ```bash
   tailscale serve 5173
   ```
   Then open `https://<your-mac-mini>.<tailnet>.ts.net` on your phone. Later, swap in real Google Drive `/Robin-Inbox` (or Google Photos) sync via `python -m worker.cli --loop`.
