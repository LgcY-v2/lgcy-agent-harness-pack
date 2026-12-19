# Recipe: Multi-Platform Social Automation (Typefully API v2 + DPAPI)

## Why Typefully API v2 + DPAPI Beats Raw Scripts
- **Zero plaintext keys on disk:** Seal `typefully_api_key` into Win32 DPAPI (`01-win32-dpapi-agent-vault.py`) and inject `TYPEFULLY_API_KEY` strictly in-process when invoking the API or official `typefully/agent-skills` CLI.
- **One draft -> 6 platforms:** Target `x`, `linkedin`, `threads`, `bluesky`, `mastodon`, and `substack` in a single API call, with native per-platform text overrides when needed.
- **Standalone X Articles:** Use `platforms: { x_article: { content_markdown, cover_media_id } }` for long-form engineering guides that earn high dwell time and bookmarks.
- **Organic 7-day non-round-minute queue:** Replace `:00` weekday-only defaults with off-hour EU/US overlap slots (`14:17`, `17:43`, `20:29` CET, Mon-Sun) via `PUT /v2/social-sets/{id}/queue/schedule`.
- **S3 Presigned Media Upload Gotcha:** When uploading PNG/MP4 to the presigned S3 URL returned by `POST /v2/social-sets/{id}/media/upload`, do **NOT** send a `Content-Type` header (in Python, use `http.client` instead of `urllib.request`, which auto-adds `application/x-www-form-urlencoded` and triggers HTTP 403).
