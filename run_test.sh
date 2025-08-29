#!/bin/bash
echo "Running pytest in container..."
docker compose exec -T app pytest --tb=short -v 2>&1
echo "Test execution completed."
