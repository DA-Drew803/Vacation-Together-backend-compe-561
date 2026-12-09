# Vacation Together Backend

🌎 FastAPI backend for Vacation Together, a group trip planning app for coordinating dates, budgets, destination voting, and shared itineraries.

The backend should follow `Vacation_Together_OpenAPI_Final.yaml` as the API source of truth.

Frontend repository: [Vacation Together Frontend](https://github.com/DA-Drew803/Vacation-Together-frontend-compe-561)

## Stack

- Python 3.12
- FastAPI
- SQLAlchemy
- PostgreSQL
- Pydantic
- Uvicorn
- Pytest
- pre-commit
- uv
- Docker

## Folder Structure

```text
Dockerfile
docker-compose.yml
src/
└── app/
    ├── main.py
    ├── core/          # security, database, dependencies
    ├── models/        # SQLAlchemy models
    ├── repository/    # database access functions
    ├── routers/       # FastAPI endpoint modules
    ├── schemas/       # Pydantic request/response schemas
    └── services/      # business logic
tests/                 # pytest tests
```

## Setup

Install `uv` if needed:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Set up the project:

```bash
uv python pin 3.12
uv venv
source .venv/bin/activate
uv sync
uv run pre-commit install
```

Create a `.env` file with the backend and Docker configuration:

```dotenv
POSTGRES_DB=
POSTGRES_USER=
POSTGRES_PASSWORD=
JWT_SECRET_KEY=
OPENAI_API_KEY=
OPENAI_MODEL=
OPENAI_TIMEOUT_SECONDS=
GOOGLE_PLACES_API_KEY=
RESEND_API_KEY=
```

Set `FRONTEND_ORIGINS` to the comma-separated frontend origins allowed by CORS, for example
`http://localhost:3000`.

Run hooks manually:

```bash
uv run pre-commit run --all-files
```

## Run Local Server

```bash
cp .env.example .env
uv run dev
```

Set `FRONTEND_ORIGINS` in `.env` to the comma-separated frontend origins allowed by CORS, for example `http://localhost:3000`.

Open:

```text
http://localhost:8000/docs
```

## Run the Full App With Docker

Keep this backend repository and `Vacation-Together-frontend-compe-561` in the same parent
directory. Copy `.env.example` to `.env`, fill in the database password and JWT secret, and
start Docker Desktop. Then run this command from the backend directory:

```bash
docker compose up --build
```

Open the frontend at `http://localhost:3000` and the API docs at `http://localhost:8000/docs`.
PostgreSQL is available to local tools at `localhost:5433` and to the API container at `db:5432`.
The API container receives `OPENAI_API_KEY`, `GOOGLE_PLACES_API_KEY`, and `RESEND_API_KEY` from
the backend `.env` file. `NEXT_PUBLIC_GOOGLE_MAPS_API_KEY` is optional and is embedded in the
frontend image during the build. Rebuild the frontend after changing either `NEXT_PUBLIC_` value.

Stop containers:

```bash
docker compose down
```

## Test

```bash
uv run pytest
```

Run tests against Docker PostgreSQL:

```bash
TEST_DATABASE_URL=postgresql+psycopg://vacation_user:vacation_password@localhost:5433/vacation_together_test uv run pytest
```

With coverage:

```bash
uv run pytest --cov=app --cov-report=term-missing
```
