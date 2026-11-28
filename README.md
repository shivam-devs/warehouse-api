# Warehouse API

Django REST Framework API for a 5×5 warehouse with 24 storage cells and transfer point A1. Python 3.10 and 3.12 are supported. Docker uses 3.12.

## Docker

Copy `.env.example` to `.env` and replace the password placeholders with distinct disposable values. Keep the populated file private. Run from this directory.

```sh
docker build -t warehouse-backend .
docker volume create warehouse-data
docker run --rm --env-file .env -v warehouse-data:/data warehouse-backend sh -c "python manage.py migrate --noinput && python manage.py seed_demo"
docker run --rm -p 127.0.0.1:8000:8000 -v warehouse-data:/data warehouse-backend
```

Check `http://127.0.0.1:8000/health/`. The named volume retains SQLite data across container restarts. The container runs migrations at startup.

## Native evaluator setup

Create and activate a Python virtual environment. Export all six `EVAL_*` variables listed in `.env.example` through your shell. Django does not read the file automatically.

```sh
python -m pip install -r requirements.txt
python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

`SQLITE_PATH` selects the database file and defaults to `warehouse.sqlite3` beside `manage.py`. `evaluation.json` configures the evaluator's seed command, health check, and UI origin. Seeding synchronizes the three named demo users and inserts warehouse fixtures on first setup. Repeated runs preserve current stock. Keep the supplied demo usernames reserved for this purpose.

## API

Send JSON and include `Authorization: Token <token>` after login.

| Method and path | Access and payload |
| --- | --- |
| GET /health/ | Public database connectivity check |
| POST /api/auth/login/ | Public. Send `username` and `password`. Returns `token` and `user`. |
| GET /api/auth/me/ | All roles. Returns the current user. |
| POST /api/auth/logout/ | All roles. Revokes the current account token across sessions. |
| GET /api/map/ | All roles. Returns 25 locations with state and optional pallet details. |
| GET /api/shuttle/ | All roles. Returns identifier, status and battery percentage. |
| POST /api/stock/load/ | Admin and technician. Send `location`, `pallet_number`, `barcode`, `product`, `quantity`. |
| POST /api/stock/unload/ | Admin and technician. Send `location` and `pallet_id` from the map. |
| GET /api/dashboard/ | Admin and auditor. Returns counts, stock and seven history points. |
| GET, POST /api/users/ | Admin. To create, send `username`, `password`, and role `auditor` or `technician`. |
| PATCH /api/users/{id}/ | Admin. Accepts a new `password`, `role`, or `is_active`. Administrator role and activation are protected. |

Stock operations and occupancy records commit together. Database constraints enforce unique locations, pallet numbers and barcodes for current stock. Stock writes are serialized using the shuttle row in PostgreSQL and immediate transactions in SQLite. A stale unload returns HTTP 409 if the selected pallet ID no longer matches the location. History uses six closing counts in Asia/Kolkata and today's live count. Days without operations carry forward the last count, and sample values are marked.

## Hosted configuration

Use persistent PostgreSQL through `DATABASE_URL`, configure a private `DJANGO_SECRET_KEY` of at least 50 characters, set `DJANGO_ALLOWED_HOSTS` to the API hostname, and set `CORS_ALLOWED_ORIGINS` to the full HTTPS UI origin. Lists accept comma-separated values. The container binds to `PORT` when supplied. Run seeding with the hosted demo usernames and three distinct 12–128 character disposable passwords without whitespace. Serve the API over HTTPS. DRF stores one token per account and rotates it on logout, password or role changes, and deactivation.
