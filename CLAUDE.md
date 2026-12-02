# CLAUDE.md — 로빈스튜디오 (Robin Studio)

Mobile-first Korean family memory PWA. FastAPI + PostgreSQL (pgvector) + S3-compatible storage (MinIO/R2) + FFmpeg.

## Layout
- backend/app — FastAPI app (config, health). backend/worker — Drive vault worker (M1). backend/verticals — 로빈네컷 / 카드뉴스 / 시네마틱.
- backend/db/init.sql — idempotent schema. backend/assets/fonts — bundled OFL Korean fonts (Gaegu, Jua, Pretendard).
- frontend — Vite + React 18 + strict TS + vite-plugin-pwa.

## Commands
- Backend tests: cd backend && pip install -r requirements-dev.txt && pytest
- Frontend: cd frontend && npm install && npm run typecheck && npm run build
- Stack: docker compose up --build

## Rules
- Backend tests MUST be 100% hermetic: mock Google Drive, Gemini API, S3. FFmpeg tests use generated fixture PNG/WAV.
- DB schema changes MUST be idempotent: CREATE TABLE IF NOT EXISTS, ALTER TABLE ... ADD COLUMN IF NOT EXISTS. Never DROP TABLE.
- Hangul text is ALWAYS rendered deterministically (Pillow/FFmpeg with bundled fonts), never drawn by an AI image model.
- Videos are never downloaded from Drive; use thumbnailLink (=s1200).
- Small PRs against main; manual merges only; max 2 in flight (1 backend, 1 frontend). See ROADMAP.md.
