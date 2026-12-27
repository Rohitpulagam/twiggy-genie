# Release procedure

Local installation and smoke commands are in README.md. Run make lint and make test before release. The GitHub Actions workflow defines SQLite and PostgreSQL jobs and a Docker build. It does not publish.

## Containers

Use Docker with Compose v2. Export a private alphanumeric POSTGRES_PASSWORD as shown in README.md. Run make docker-check, docker compose up --build and then curl -fsS http://127.0.0.1:8000/health/ready. Compose keeps PostgreSQL in a named volume and exposes only the application on loopback. Run docker compose down to stop. Back up the volume before upgrades. For production terminate TLS at a trusted reverse proxy, disable buffering for /api/chat, /mcp and /api/events, and allow long reads. Run migrations once before scaling workers.

## Vercel with PostgreSQL

1. After the assignment unlock, create a new public GitHub repository. Push the extracted contents including .github and vercel.json at root. Exclude .env, databases and test logs. Check service costs before activating resources.
2. Create a persistent PostgreSQL database. Use a private TLS connection string. Set DATABASE_URL in a trusted local shell and run make seed. Back up existing data first. Inspect the migrations table and verify catalogue parity. Use a separate preview database.
3. Import the repository root on Vercel as a Python project with no frontend output directory. Configure DATABASE_URL for each environment using a pooled connection appropriate for serverless workloads. Optionally add GEMINI_API_KEY and GEMINI_MODEL to the server. The app refuses SQLite under Vercel.
4. vercel.json routes to api/index.py and bundles web and data. Confirm the plan allows the configured 60 seconds. Check /health/live and /health/ready for schema 4 and 3120 records. Run `BASE_URL=https://your-deployment.example python smoke.py` against the public origin. The evaluator must be able to reach /api/eval/token and /mcp without a platform login.
5. Verify signup, streaming chunks before completion, group links, two approvals, SSE reconnect across a minute and persistence after redeployment. If buffering or duration interferes, use a long-running ASGI host with the same routes. Roll back by reverting the application and restoring a compatible database backup.

Local PostgreSQL succeeded. Public routing, proxy buffering, provider billing, container build and hosted CI remain unverified.
