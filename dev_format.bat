@echo off

echo Running code formatter (Ruff) inside Docker...
docker compose exec app ruff format .

echo.
echo Formatting complete.