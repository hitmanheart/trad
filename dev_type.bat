@echo off

echo Running type checker (Mypy) in Docker...
docker compose exec app mypy .
echo.
echo Type checking complete.