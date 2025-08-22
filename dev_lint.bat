@echo off

echo Running linter (Ruff) inside Docker...
docker compose exec app ruff check .

echo.
echo Linting complete.