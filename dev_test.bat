@echo off

echo Running unit tests (Pytest) inside Docker...
docker compose exec app pytest

echo.
echo Testing complete.