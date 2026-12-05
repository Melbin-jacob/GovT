CANADIAN_FRAMEWORKS := dadm-section6 psd aia gc-ai-strategy gc-ai-principles

.PHONY: setup lint typecheck terminology test up down check import-golden migrate demo demo-review demo-assessment demo-monitoring demo-ui accuracy annotation-report real-run servicenow-check demo-servicenow-seed demo-servicenow demo-servicenow-reset demo-video-voices demo-video demo-video-smoke

setup:  ## Install all workspace packages and dev tools; enable the pre-push gate (.githooks)
	uv sync --all-packages --frozen
	@if git rev-parse --git-dir >/dev/null 2>&1; then \
		git config core.hooksPath .githooks && echo "pre-push hook enabled: pushes run make check"; \
	fi

lint:  ## Ruff lint + format check
	uv run ruff check .
	uv run ruff format --check .

typecheck:  ## mypy (strict for shared and rulebook)
	uv run mypy

terminology:  ## French catalog text and UI strings against the terminology list (FAIL: Official terms)
	uv run python scripts/terminology.py --quiet

test:  ## Run the test suite (starts the Compose postgres unless RULEBOOK_TEST_DATABASE_URL is set)
	@if [ -z "$$RULEBOOK_TEST_DATABASE_URL" ]; then docker compose up -d --wait postgres; fi
	uv run pytest

check: lint typecheck terminology test  ## Everything CI runs, except the container job

up:  ## Build and start postgres + rulebook (API on http://localhost:8000)
	docker compose up -d --build --wait

down:  ## Stop the stack
	docker compose down

import-golden:  ## Regenerate catalogs from the golden-set CSVs (real and synthetic demo)
	for name in $(CANADIAN_FRAMEWORKS); do uv run rulebook import-golden data/golden/$$name.csv || exit 1; done
	uv run rulebook import-golden data/demo/golden/example-widgets.csv --out-dir data/demo/catalogs
	uv run rulebook import-golden data/frameworks/nist-ai-rmf/golden/nist-ai-rmf-demo.csv \
		--out-dir data/frameworks/nist-ai-rmf/catalogs
	uv run python scripts/crosswalk.py
	uv run python scripts/framework_profiles.py

migrate:  ## Apply database migrations to RULEBOOK_DATABASE_URL
	uv run rulebook migrate

demo:  ## Run the synthetic policy-diff -> impact-report demo against `make up`
	scripts/demo-impact.sh http://localhost:8000 demo-output

demo-review:  ## Run the task -> decision -> verified log -> POA&M demo against `make up`
	scripts/demo-review.sh demo-review-output

demo-monitoring:  ## Monitoring: MLflow (mock) and CSV results, thresholds, breaches -> findings; after demo-review
	scripts/demo-monitoring.sh demo-monitoring-output

demo-assessment:  ## Assessment-engine drafts on synthetic evidence (scripted fake model); after demo-review
	scripts/demo-assessment.sh demo-assessment-output

accuracy:  ## Accuracy harness on the synthetic cases (recorded replies, no model) + release gate
	MODEL_GATEWAY_RECORDINGS=data/accuracy/synthetic-demo/recordings MODEL_GATEWAY_MODEL=scripted-fake-v1 \
		uv run assessment-engine accuracy run --cases data/accuracy/synthetic-demo/cases.csv \
		--out accuracy-output --hardware "recorded replies, no model" --write-latest accuracy-output/latest.json
	uv run assessment-engine accuracy gate --run accuracy-output/latest.json \
		--baseline data/accuracy/synthetic-demo/baseline.json --scores synthetic-demo
	MODEL_GATEWAY_RECORDINGS=data/accuracy/synthetic-demo/recordings MODEL_GATEWAY_MODEL=scripted-fake-v1 \
		uv run assessment-engine accuracy draft-run --cases data/accuracy/synthetic-demo/drafting/cases.csv \
		--out accuracy-output --hardware "recorded replies, no model" --write-latest accuracy-output/latest-drafting.json
	uv run assessment-engine accuracy gate --run accuracy-output/latest-drafting.json \
		--baseline data/accuracy/synthetic-demo/drafting/baseline.json --scores synthetic-demo
	MODEL_GATEWAY_RECORDINGS=data/accuracy/synthetic-canada/recordings MODEL_GATEWAY_MODEL=scripted-fake-v1 \
		uv run assessment-engine accuracy run --cases data/accuracy/synthetic-canada/cases.csv \
		--out accuracy-output --hardware "recorded replies, no model" --write-latest accuracy-output/latest-frameworks.json
	uv run assessment-engine accuracy gate --run accuracy-output/latest-frameworks.json \
		--baseline data/accuracy/synthetic-canada/baseline.json --scores synthetic-demo \
		--require-catalogs $(CANADIAN_FRAMEWORKS)

annotation-report:  ## Annotator agreement from the golden-set sheet: make annotation-report SHEET=path.xlsx [WRITE=1 SOURCE_DATE=...]
	@test -n "$(SHEET)" || { echo "usage: make annotation-report SHEET=golden-set.xlsx [WRITE=1 SOURCE_DATE=2027-01-15T00:00:00Z]"; exit 2; }
	uv run python scripts/annotation_roundtrip.py "$(SHEET)" $(if $(WRITE),--write --source-date "$(SOURCE_DATE)")

real-run:  ## Both accuracy harnesses on the synthetic cases with a real local model server; writes real-run-output/report.md (no evidence text)
	uv run python scripts/real_run.py

demo-ui:  ## Click through the web UI (EN/FR) in Chromium with axe scans; after `make demo-review`
	CONTROL_CENTRE_URL=$${CONTROL_CENTRE_URL:-http://127.0.0.1:8004} E2E_OUTPUT=e2e-output \
		uv run pytest services/control-centre/e2e -p no:cacheprovider

chart-check:  ## Lint the Helm charts and validate the rendered manifests (needs helm, kubeconform)
	helm lint deploy/helm/govhub -f deploy/helm/govhub/values-demo.yaml
	helm lint deploy/helm/govhub-postgres
	helm lint deploy/helm/govhub -f deploy/helm/govhub/values-production.yaml
	# Route and EgressFirewall (OpenShift) have no standard schema: skipped, rendered in tests.
	for v in values-demo.yaml values-production.yaml; do \
		helm template t deploy/helm/govhub -f deploy/helm/govhub/$$v \
			| kubeconform -strict -summary -ignore-missing-schemas -kubernetes-version 1.31.0 - || exit 1; \
	done
	helm template t deploy/helm/govhub-postgres | kubeconform -strict -summary -kubernetes-version 1.31.0 -

demo-all:  ## The whole evaluator demo from a clean clone: build, start, load, print URLs and sign-ins (Docker)
	scripts/demo-all.sh

demo-k8s:  ## The demo on a local kind cluster (restricted pod security, random UID); needs docker, kind, kubectl, helm
	deploy/scripts/kind-e2e.sh up
	deploy/scripts/kind-e2e.sh forward
	@echo "Control centre: http://127.0.0.1:8004 (port-forwards run in the background; 'make demo-k8s-down' to delete)"

demo-k8s-down:  ## Delete the local kind cluster
	deploy/scripts/kind-e2e.sh down

demo-oidc:  ## Sign in through the pinned Keycloak (EN/FR) in Chromium; stack started with AUTH_MODE=oidc
	CONTROL_CENTRE_OIDC_URL=$${CONTROL_CENTRE_OIDC_URL:-http://127.0.0.1:8004} E2E_OUTPUT=e2e-output \
		uv run pytest services/control-centre/e2e_oidc -p no:cacheprovider

demo-drafts:  ## Policy change -> AI drafts -> approve in the UI -> catalog 1.1.0 -> impact; run LAST (publishes)
	CONTROL_CENTRE_URL=$${CONTROL_CENTRE_URL:-http://127.0.0.1:8004} E2E_OUTPUT=e2e-output E2E_DRAFTS=1 \
		uv run pytest services/control-centre/e2e/test_drafts_demo.py -p no:cacheprovider

demo-servicenow-seed:  ## Live demo, step 1: fictional DEMO import files for an admin, then what the instance holds (never CI)
	uv run connector-hub demo-servicenow seed

demo-servicenow:  ## Live demo on your ServiceNow developer instance (needs make up and .env.servicenow); DRY_RUN=1 writes nothing
	uv run connector-hub demo-servicenow run $(if $(DRY_RUN),--dry-run)

demo-servicenow-reset:  ## Close every DEMO task (never delete); DRY_RUN=1 writes nothing
	uv run connector-hub demo-servicenow reset $(if $(DRY_RUN),--dry-run)

demo-video-voices:  ## Demo video, once: download the Piper voice models (hashes pinned in data/demo-video/voices.toml)
	PYTHONPATH=scripts uv run python -m demo_video voices

demo-video:  ## The narrated demo video, EN and FR (after make demo-all; never in CI); LANG_ONLY=en|fr, SCENES=1,3
	PYTHONPATH=scripts uv run python -m demo_video build $(if $(LANG_ONLY),--lang $(LANG_ONLY)) $(if $(SCENES),--scenes $(SCENES))

demo-video-smoke:  ## Demo video smoke test: scene 1 only, English, offline stand-in voice (needs the hub running)
	DEMO_VIDEO_SMOKE=1 uv run pytest shared/tests/test_demo_video.py -k smoke -p no:cacheprovider

servicenow-check:  ## Check a REAL ServiceNow instance (.env.servicenow); never run in CI
	uv run connector-hub check-servicenow
