# Twiggy Genie

Order food through a web chat or a remote MCP client. Both use the same eight tools and checkout rules. The supplied catalogue covers 120 restaurants and 3,000 dishes across six Indian cities. Payments and deliveries are simulated.

![Genie chat and cart](screenshots/home-1280.png)

## Run locally

Use Python 3.12, Make and Bash. Run these commands from the repository root.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
make setup
make seed
make run
```

Open [Genie](http://127.0.0.1:8000), create a vegetarian Bengaluru profile with a ₹500 budget and try “Order dosa” followed by “Would doubling it put me over my budget?” Review the estimate and the unchanged cart. You can also invite friends, use browser voice controls or follow order status in chat.

SQLite is the default. For PostgreSQL, export DATABASE_URL in the shell before both seed and startup. See [deployment](DEPLOYMENT.md), [architecture](ARCHITECTURE.md) and [security](SECURITY.md).

## Optional Gemini planner

Copy .env.example to .env and set GEMINI_API_KEY privately. The local run command loads .env at startup. Existing shell variables take priority. Restart and click **Test Gemini** to send one sample planning request. Provider usage may incur charges. The chat status shows whether a request used Gemini or local rules. Gemini receives the request, city and cart item names and quantities. Without a key, the deterministic planner runs locally.

## Connect an MCP client

In a second terminal, activate the virtual environment. Replace BASE_URL with the deployed HTTPS origin for remote access.

```bash
source .venv/bin/activate
export BASE_URL=http://127.0.0.1:8000
TOKEN=$(curl -fsS "$BASE_URL/api/eval/token" -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}' \
  | python -c 'import json,sys;print(json.load(sys.stdin)["token"])')
python smoke.py
```

Each POST creates a fresh user. Configure Streamable HTTP at `$BASE_URL/mcp` and use the returned token in the `Authorization: Bearer <token>` header. Keep the token private. The smoke test creates its own identity and stops at preview.

1. Call `search_restaurants` and `get_menu` to find eligible dishes.
2. Use `add_to_cart` and `view_cart` to adjust and check quantities.
3. Show the `preview_order` result. After explicit approval, pass its confirmation ID to `place_order`. A cart change invalidates the preview. Above ₹2,000, obtain a second approval and use the replacement ID.
4. Use the returned order ID with `track_order` or `cancel_order` while cancellation is allowed.

The server checks ownership, dietary restrictions, listed allergens, opening status and budget. Menu data cannot establish kitchen cross-contact safety.

## Tests and evaluations

Stop any local server on port 8000 before running the integrated suite. Install Node 22 for JavaScript checks.

```bash
python -m playwright install --with-deps chromium
make lint
make test
```

To run evaluations separately, start the app without Gemini, then run `make eval`, `make eval-extended` and `make eval-challenges` in a second activated shell. Run `make verify-feasibility` to reproduce the [catalogue analysis](reports/feasibility.md).

### Local results

| Suite | Passed | Measured constraint violations | Mean tool calls | Mean latency | Model fees |
|---|---:|---:|---:|---:|---:|
| Supplied intents | 34/40 | 0 | 2.55 | 0.341 s | USD 0 |
| Extended regression suite, earlier local run | 150/150 | 0 | 2.75 | 0.296 s | USD 0 |

The supplied set contains 13 distinct prompt texts. Six cases had no eligible exact match and remain failures. The additional regression cases were used during development. Both measurements used local rules with zero provider calls. They do not measure live Gemini quality or hidden-test accuracy.
