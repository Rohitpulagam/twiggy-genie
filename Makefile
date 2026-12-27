PYTHON ?= python
.PHONY: setup migrate seed run test test-mcp test-browser eval eval-extended eval-gemini lint docker-check
setup:
	$(PYTHON) -m pip install -r requirements.lock
	$(PYTHON) -m pip check
migrate:
	$(PYTHON) store.py
seed: migrate
	$(PYTHON) verify.py
run:
	$(PYTHON) -m uvicorn api.index:app $(if $(wildcard .env),--env-file .env) --host 127.0.0.1 --port 8000
test:
	bash check.sh
test-mcp:
	$(PYTHON) test_mcp.py
test-browser:
	$(PYTHON) test_ui.py
eval:
	$(PYTHON) evaluate.py
eval-extended:
	$(PYTHON) eval_extended.py
eval-gemini:
	@test -n "$$GEMINI_API_KEY" || (echo 'Set GEMINI_API_KEY on the server and evaluator before this paid-provider check.'; exit 1)
	EVAL_OUTPUT=reports/gemini.json $(PYTHON) evaluate.py
	$(PYTHON) -c "import json; s=json.load(open('reports/gemini.json'))['summary']; assert s['provider_calls'] and not s['fallback_cases'] and not s['errors'], 'Gemini run incomplete'"
lint:
	ruff check .
	ruff format --check .
	mypy policies agent.py planner.py commerce.py dialogue.py api/index.py store.py
	node --check web/app.js
docker-check:
	POSTGRES_PASSWORD=$$(openssl rand -hex 24) docker compose config --quiet
	docker build -t twiggy-genie:check .

.PHONY: eval-challenges verify-feasibility test-checkout
eval-challenges:
	$(PYTHON) eval_challenges.py
verify-feasibility:
	$(PYTHON) audit_feasibility.py
test-checkout:
	$(PYTHON) test_checkout_ui.py
