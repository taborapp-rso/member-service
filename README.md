# Member Service (`member-service`)

Profili članov Rodu bistre Savinje: ustvarjanje profila ob prvi prijavi, primerjava s seznamom pričakovanih članov, potrjevanje in zavrnitev registracij, dodelitev vloge `clan` v Keycloaku (Admin API), izvoz CSV.

Del sistema **TaborApp** (RSO 2026/27). Celotna dokumentacija: [`taborapp-docs`](https://github.com/taborapp-rso/taborapp-docs/blob/main/README.md).

- **Sklad:** Python 3.13, FastAPI, Pydantic v2, SQLAlchemy 2 (async) + asyncpg, Alembic, httpx, tenacity, pybreaker, PyJWT
- **Baza:** `member_db` (samo ta storitev ima dostop do nje)
- **Komunikacija:** Keycloak Admin API (dodelitev vloge, z retry in circuit breakerjem). Kliče jo Event Service: `GET /internal/members/{sub}/status`.
- **Zastavice:** `profile_registration_enabled`

## Zgradba

```
src/app/
  api/            # routerji FastAPI, sheme, preslikava domenskih napak v HTTP
  application/    # primeri uporabe, vmesniki (ports)
  domain/         # entitete, poslovna pravila, izjeme
  infrastructure/ # SQLAlchemy modeli, repozitoriji, odjemalci HTTP
  core/           # config, security (JWT), health, metrics, logging, features, resilience
  main.py
tests/            # pytest (SQLite, odvisne storitve zamenjane z respx)
migrations/       # Alembic
```

Modul `src/app/core/security.py` (preverjanje JWT) je **namenoma enaka kopija** v vseh štirih
storitvah; ob spremembi ga posodobi povsod.

## Zagon lokalno

Najlažje s celotnim sistemom: `docker compose up --build` v mapi `taborapp-infra` (<http://localhost>).

Samo ta storitev (potrebuje PostgreSQL in Keycloak, npr. iz compose):

```bash
cp .env.example .env
```

```bash
uv sync
```

```bash
uv run alembic upgrade head
```

```bash
uv run uvicorn app.main:app --app-dir src --reload --port 8001
```

V `.env` nastavi geslo v `DATABASE_URL` in po potrebi `FEATURES_FILE`.

## Testi in lint

```bash
uv run pytest
```

```bash
uv run ruff check .
```

Testi uporabljajo SQLite, podpisane testne žetone in `respx` namesto drugih storitev – Docker ni potreben.

## Konfiguracija

Vse nastavitve so okoljske spremenljivke (`src/app/core/config.py`, primer v `.env.example`).

| Parameter | Namen |
|-----------|-------|
| `DATABASE_URL` | povezava do lastne baze `member_db` |
| `OIDC_ISSUER_URL`, `OIDC_INTERNAL_URL`, `OIDC_AUDIENCE` | preverjanje žetonov Keycloak |
| `LOG_LEVEL`, `PORT`, `CORS_ORIGINS` | splošno |
| `FEATURES_FILE`, `FEATURES_RELOAD_SECONDS` | zastavice funkcionalnosti (branje vsakih 30 s) |
| `SEED_DATA` | demo podatki (`python -m app.seed`) |
| `KEYCLOAK_ADMIN_CLIENT_ID` / `KEYCLOAK_ADMIN_CLIENT_SECRET` | zaupni odjemalec za Keycloak Admin API |
| `HTTP_TIMEOUT_MS`, `RETRY_ATTEMPTS`, `CB_FAIL_MAX`, `CB_RESET_SECONDS` | odpornost klicev v Keycloak |

Celotna tabela s privzetimi vrednostmi in viri: [konfiguracija.md](https://github.com/taborapp-rso/taborapp-docs/blob/main/konfiguracija.md).

## API

- Swagger UI: `/api/members/docs` (npr. <http://localhost/api/members/docs>)
- OpenAPI: `/api/members/openapi.json`, izvoz v [`taborapp-docs/openapi/member-service.openapi.json`](https://github.com/taborapp-rso/taborapp-docs/blob/main/openapi/member-service.openapi.json)
- Pregled končnih točk: [api.md](https://github.com/taborapp-rso/taborapp-docs/blob/main/api.md)
- Zdravje in metrike: `/health/live`, `/health/ready`, `/metrics`

## Vsebnik

```bash
docker build -t member-service:dev .
```

Večstopenjski `Dockerfile` (`python:3.13-slim`, neprivilegiran uporabnik, `uvicorn` na `PORT`).
Migracije: `alembic upgrade head` (v Kubernetesu jih zažene Helm hook Job).
