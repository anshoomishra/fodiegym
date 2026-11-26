# FodieGym

Django modular-monolith scaffold. Domain features belong in the app that owns
them; cross-app infrastructure belongs in `common/`.

## Local development

Docker Compose starts Django and PostgreSQL. From the repository root:

```powershell
docker compose up --build
```

In another terminal, apply migrations:

```powershell
docker compose exec web python manage.py migrate
```

The app is available at <http://localhost:8000>. Stop the services with
`docker compose down`; the PostgreSQL data volume is preserved. To remove the
local database data as well, run `docker compose down --volumes`.

The local settings use PostgreSQL when `DB_HOST` is set (as in Compose), and
SQLite otherwise. For staging or production, set `DJANGO_SETTINGS_MODULE` to
`config.settings.staging` or `config.settings.production`, and provide
`DJANGO_SECRET_KEY` and `DJANGO_ALLOWED_HOSTS` (a comma-separated list). Those
environments use PostgreSQL settings configured with `DB_NAME`, `DB_USER`,
`DB_PASSWORD`, `DB_HOST`, and `DB_PORT`.

## Layout

- `apps/`: business capabilities, kept as Django apps in one deployable.
- `common/`: shared cross-cutting utilities.
- `config/`: environment-specific settings and ASGI, WSGI, URL, and Celery setup.
- `tests/`: factories and API, service, and security test packages.
