.PHONY: up down check-deploy

up:
	@test -f .env || { echo "copy .env.example to .env first"; exit 1; }
	docker compose up -d --wait

down:
	docker compose down

check-deploy:
	uv run --env-file .env python manage.py check --deploy --fail-level WARNING
