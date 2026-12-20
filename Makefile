.PHONY: sync lint format test run-once docker-build up down k8s-deploy k8s-delete

IMAGE ?= otel-net-prober:local
CONFIG ?= config.yaml

sync:
	uv sync --all-groups

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

test:
	uv run pytest

run-once:
	uv run otel-net-prober run --config $(CONFIG) --once

docker-build:
	DOCKER_BUILDKIT=1 docker build -t $(IMAGE) .

up:
	docker compose up --build -d

down:
	docker compose down

k8s-deploy:
	kubectl apply -f k8s/namespace.yaml
	kubectl apply -f k8s/configmap.yaml
	kubectl apply -f k8s/deployment.yaml
	kubectl apply -f k8s/service.yaml

k8s-delete:
	kubectl delete -f k8s/ --ignore-not-found=true
