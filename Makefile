.PHONY: install dev seed simulate up down

install:
	pip install -r requirements.txt

dev:          ## run the orchestrator with autoreload on :8000
	uvicorn app.main:app --reload --port 8000

seed:         ## file findings.json into your fork as GitHub issues
	python seed_issues.py

simulate:     ## fire N synthetic issue webhooks (default 1): make simulate N=5
	python simulate.py $(N)

up:           ## docker compose up
	docker compose up --build

down:
	docker compose down
