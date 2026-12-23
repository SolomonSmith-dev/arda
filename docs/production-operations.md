# Release and recover ARDA

The public demo runs one API container on loopback. It rebuilds its corpus at startup. The private stack owns the Redis queue, schedules, bot memory, SQLite threads and Finrod indexes. Use separate Compose projects for the two stacks.

## Start on a clean Linux host

1. Install Git, Docker Engine, the Compose plugin (2.24 or newer), Bash, flock and Python 3.12+. Verify with `docker info`, `docker compose version` and `flock --version`. Leave room for two CPU embedding images and allow build-time access to PyPI, PyTorch and Hugging Face.
2. Clone ARDA, enter the clone, fetch tags and select a reviewed commit with the release tooling. Verify `git status --short` is empty. Use a separate checkout for each deployment. Keep secrets outside Git.
3. For a local rehearsal, put a disposable API key and mock LLM setting in the private and demo environment files as shown in `scripts/rehearse-release.sh`. On a real host Solomon provisions the demo key, provider limits, tunnel and edge rules using [the setup runbook](deploy-demo.md). Public traffic must reach only the tunnel. Confirm the origin port listens on loopback.
4. From the checkout run `bash deploy/demo/release.sh deploy <tag-or-commit>`. This builds the named revision, retains the last healthy image when replacing it, and waits up to three minutes for health. The release host reuses its checked-out Compose settings. For a Compose schema change, review those settings separately before rolling back an older image.
5. Run `EXPECTED_DEMO_MODE=mock NO_EDGE=1 bash deploy/demo/check.sh http://127.0.0.1:5001` for a rehearsal. For production run `bash deploy/demo/check.sh` from outside the host. Check the commit in the health output against `git rev-parse <tag-or-commit>^{commit}`. Pass means the page answers, the corpus is loaded and the private routes refuse requests. The external check also exercises edge throttling.
6. After a second release, run `bash deploy/demo/release.sh rollback`. Run the same health check and compare its commit with the prior release. The first release on an empty host has no rollback image. Keep the tagged images until their rollback window closes.

CI runs the same release and health commands on a fresh Ubuntu runner. The **Clean-host rehearsal** job records image bytes, resident memory, the second deployment, rollback, restore checks and dependency audit findings. Check that job on the proposed commit for the walkthrough result. Solomon approves CI changes before merging.

In the local Linux ARM64 rehearsal, the first dependency install attempted to pull GPU libraries. The CPU-only PyTorch build fixed that. The first read-only boot then failed when LlamaIndex tried writing its cache to the root filesystem. Moving the cache to tmpfs allowed all 22 chunks to load with the network disabled. The image measured 675,350,445 bytes. The API process used 732,196 KiB RSS after startup under a 2 GiB container limit. The offline paraphrase test ranked the expected document first among three.

The production Core 2 Duo CPU and its available RAM remain unverified for this image. Before the first public deployment, run the versioned release command on the target with the tunnel closed. It indexes the corpus with the actual CPU, a read-only root, networking disabled and a 2 GiB memory cap before replacing the API. Stop if it fails. Use the tunnel setup only after that check passes. Backups in the CI rehearsal must restore a named LangGraph thread and a queryable Finrod document as well as a Redis queue entry.

## Private backup and restore

Run from the private checkout. Protect backup directories as production data. Copy completed backups to restricted off-host storage and record their commit and timestamp outside the archive.

- Before upgrading an existing stack with an anonymous Redis volume, record the volume mounted at `/data` using `docker inspect --format '{{range .Mounts}}{{.Destination}} {{.Name}}{{println}}{{end}}' <redis-container>`. Capture an RDB with `docker compose exec -T redis redis-cli --rdb - > redis-before-upgrade.rdb` and verify it with `redis-check-rdb`. Keep the original volume. Seed the new named volume with that RDB while the new Redis instance is stopped. Quiesce producers and consumers for the final cutover so queued work does not diverge. Check known queue and schedule counts before resuming.
- For routine backups, run `bash deploy/private-state.sh backup <project> <new-directory>`. The command snapshots Redis, uses SQLite online backup, and locks each Finrod index against concurrent persistence. A completed directory contains two archives and SHA256SUMS. These are component snapshots taken in sequence. Pause writes upstream if a workflow requires a single cross-service cutoff.
- Restore only trusted backups. Use an empty project on an isolated host, the matching image, original application configuration and compatible model settings. Run `bash deploy/private-state.sh restore <fresh-project> <directory>`. Checksums and Redis format must pass before starting services. If restore is interrupted, keep that project stopped and use another empty project. The script refuses existing containers and volumes.
- Start Redis and the API first with `docker compose -p <fresh-project> up -d --no-build --wait redis api`. Verify the saved queue, a known thread and a known source document. Start workers and bot profiles only after deciding which queued jobs may safely replay. Keep the source stack stopped before enabling external deliveries on the restored stack.
- The backup covers the default SQLite and Finrod paths on the shared state volume and the Redis dataset. Back up separate operator inputs, including Letterboxd exports, bot identity settings and host-managed configuration, through the host's private backup process. The public demo has no persistent volume.

## Monitor and respond

The text-only demo has one temporary dependency-audit exception through January 6, 2027 UTC. Pillow ships with sentence-transformers. The affected ImageMath integer operations require image processing, while the demo accepts text and embeds Markdown. The advisory listed no patched version on December 23. The exception covers only CVE-2026-137940. Recheck before merging or adding any image input, and remove the exception when a fixed Pillow release is available. CI audits the public Torch version corresponding to the CPU wheel because PyPI does not index the local CPU suffix. [Pillow advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)

Configure the uptime monitor to check the public `/health` every minute and notify Solomon after two consecutive failures. Verify the notification destination with the owner. Compare the reported revision with the release log. Scrape `/metrics` for failures and refusals. Read the daily allowance from `/demo/status`.

| Symptom | Operator action | Confirm recovery |
|---|---|---|
| Tunnel down | Compare loopback health with public health. Inspect cloudflared service status and its routing configuration. Restart the connector after correcting the cause. | Both checks report the same commit. |
| Model errors | Inspect aggregate errors and provider status. Confirm configured mode, model access and quota. Roll back if errors began with a release. | Health passes and an owner-authorized test request completes. |
| Daily budget exhausted | Check remaining tokens and UTC reset time. Keep the cap in place. Inform Solomon before changing spend limits. | Remaining tokens replenish at the next UTC reset. |
| Disk full | Check host and Docker disk use. Preserve current and rollback images, private volumes and the latest verified backup. Move archived backups off-host before reclaiming space. | Writes resume and a new backup verifies. |
| Key exposed | Stop the tunnel, notify Solomon and revoke the affected key at its issuer. Replace it in the private host configuration, recreate the affected services and check provider usage. | The exposed key is revoked and the replacement works. |
| Take demo offline | Stop the demo tunnel service and stop its API with the demo Compose project. Keep the private project running. | From outside, the public URL fails. Private health remains available inside its network. |

## Configuration reference

Names below are settings, without secret values.

| Names | Purpose |
|---|---|
| ARDA_API_KEY, ANTHROPIC_API_KEY | Private API authentication and live provider access |
| ARDA_COMMIT, ARDA_DEMO_IMAGE, ARDA_DEMO_PROJECT | Running revision, release image and isolated demo project |
| DEMO_MODE, USE_MOCK_LLM, USE_MOCK_EMBEDDER | Public route restrictions, model selection and embedding selection |
| ARDA_EXTRAS, BAKE_DEMO_MODEL, EMBEDDING_MODEL_PATH, HF_HUB_OFFLINE, HF_HOME, LLAMA_INDEX_CACHE_DIR | Build dependencies, model packaging, local weights, offline policy and writable caches |
| DEMO_RATE_LIMIT_PER_IP, DEMO_DAILY_TOKEN_CAP, DEMO_MAX_MESSAGE_CHARS, DEMO_TRUST_CF_HEADER, DEMO_CORPUS_DIR | Visitor limit, shared allowance, input bound, trusted proxy setting and seed corpus |
| ORCHESTRATOR_MODEL, RETRIEVER_MODEL, SPECIALIST_MODEL | Model selection by agent role |
| JUDGE_ENABLED, JUDGE_MODEL, JUDGE_BASE_URL, LESSONS_PATH | Optional judge and lessons storage |
| REDIS_HOST, REDIS_PORT, REDIS_DB, MILVUS_HOST, MILVUS_PORT | Private data service endpoints and Redis database |
| CHECKPOINTER_DB_PATH, FINROD_PERSIST_DIR | Durable thread database and retrieval index |
| ARDA_PORT, ARDA_API_URL, INTERNAL_API_URL | Private port mapping, MCP API endpoint and worker callback endpoint |
| EARENDIL_ALLOW_ANY_COMMAND, EARENDIL_LS_ROOTS | Private command execution policy and permitted listing roots |
| DISCORD_TOKEN, TMDB_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_ALLOWED_CHAT_IDS | Optional bot credentials and authorized Telegram chats |
| GITHUB_TOKEN, GITHUB_USERNAME, LETTERBOXD_EXPORT_DIR | GitHub audit identity and film export mount |
| SENTRY_DSN, SENTRY_ENVIRONMENT, LOG_LEVEL, LOG_FORMAT | Error reporting and local logs |
| EXPECTED_DEMO_MODE, NO_EDGE, DEMO_PUBLIC_URL | Health-check mode, edge-check switch and harness URL |
| REKEY, OVERWRITE_DNS | Owner controls for the initial tunnel setup |
