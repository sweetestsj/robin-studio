# ROADMAP

| Milestone | Scope |
|---|---|
| M0 Foundation | docker-compose, FastAPI skeleton, pgvector idempotent init, bundled fonts, Vite PWA skeleton, CLAUDE.md, ROADMAP.md |
| M1 Vault Worker | Daily Drive (/Robin-Inbox) worker: burst clustering, sharpest winner, downscale 1600px, video thumbnails, vision tags, embeddings, trash processed files |
| M2 Shared PWA & Sessions | Shared feedback UX, session/version history, feedback router, Save/Share, 초기화, 보관함 feed |
| M3 로빈네컷 | Character sheet, 2x2 / 1x4 art, Pillow compositor with Gaegu/Jua captions |
| M4 카드뉴스 | 1080x1350 card, Vault photo selection, raw/stylized toggle, Pretendard/Jua typography |
| M5 시네마틱 | 1080x1920 H.264+AAC reel via FFmpeg, Ken Burns, xfade, CC0 music, title card |

## PR rules
- Sequential, small, reviewable PRs, one per milestone, opened against main.
- Manual merge by the owner only; never self-merge.
- At most 2 non-overlapping PRs in flight: one touching backend/, one touching frontend/.
- Backend: pytest fully hermetic. Frontend: npm run typecheck && npm run build must pass.
- DB changes idempotent only; never DROP TABLE.
- Record test results in the PR body.
