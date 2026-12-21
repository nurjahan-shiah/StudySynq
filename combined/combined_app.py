"""
StudySynq combined backend: all 11 FastAPI microservices in ONE process.

Why this works with almost no code changes:
- Every service is a single main.py exposing `app`, with routes already
  carrying their full public paths (/auth/login, /groups/{id}/tasks, ...).
- Services never call each other over HTTP. They share one Postgres DB and
  validate JWTs themselves via shared/shared_auth.py. The gateway only
  proxied and pre-validated tokens, so merging routes preserves behavior.
- No service defines middleware, exception handlers, or websockets.

This module loads each service main.py under a unique module name, copies
its APIRoutes into one root FastAPI app (preserving each service's route
order), and adds the gateway's CORS + public-route JWT gate on top.

NOT pushed to GitHub. Prototype for the always-on consolidation plan.
"""

import importlib.util
import os
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from jose import JWTError, jwt

# Layout inside the combined image (see Dockerfile):
#   /shared/*.py          shared_models, shared_database, ...
#   /app/services/<name>-service/main.py
#   /app/combined_app.py  this file
# Locally, set STUDYSYNQ_ROOT to the repo root and SHARED_DIR to repo/shared.
ROOT = Path(os.getenv("STUDYSYNQ_ROOT", "/app"))
SHARED_DIR = os.getenv("SHARED_DIR", "/shared")
if SHARED_DIR not in sys.path:
    sys.path.insert(0, SHARED_DIR)

SERVICES = [
    "auth", "users", "groups", "sessions", "resources", "courses",
    "admin", "recommendations", "notifications", "announcements",
    "tasks", "social",
]

PUBLIC_ROUTES = {
    "/auth/register", "/auth/login", "/auth/refresh", "/auth/logout",
    "/auth/health", "/", "/docs", "/openapi.json", "/health/services",
    "/health",
}

SECRET_KEY = os.getenv("SECRET_KEY", "your-secret-key-change-in-production")
ALGORITHM = os.getenv("ALGORITHM", "HS256")


def load_service_app(name: str) -> FastAPI:
    """Import services/<name>-service/main.py as a unique module."""
    path = ROOT / "services" / f"{name}-service" / "main.py"
    spec = importlib.util.spec_from_file_location(f"studysynq_{name}", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)  # defines module.app; __main__ guard skips uvicorn
    return module.app


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Each service lifespan only ran init_db() (create_all). Run it once,
    # plus the idempotent light migrations several services ran.
    from shared_database import engine, run_light_migrations
    from shared_models import Base

    Base.metadata.create_all(bind=engine)
    run_light_migrations()
    print("StudySynq combined backend starting, services:", ", ".join(SERVICES))
    yield
    print("StudySynq combined backend shutting down")


app = FastAPI(
    title="StudySynq API",
    description="All StudySynq microservices in one process",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        o.strip()
        for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
        if o.strip()
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def gateway_auth_gate(request: Request, call_next):
    """Replicate the old gateway: JWT required except on public routes.

    Services re-validate the token in get_current_user, so this is a
    behavior-preserving outer gate, not the only check.
    """
    path = request.url.path
    if request.method == "OPTIONS" or path in PUBLIC_ROUTES or path.endswith("/health"):
        return await call_next(request)
    auth = request.headers.get("authorization", "")
    scheme, _, token = auth.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        return JSONResponse(
            status_code=401,
            content={"detail": "Missing authorization header"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        payload = jwt.decode(token.strip(), SECRET_KEY, algorithms=[ALGORITHM])
        if not (payload.get("user_id") or payload.get("sub")) \
                or not payload.get("email") or not payload.get("role"):
            raise JWTError("missing claims")
    except JWTError:
        return JSONResponse(
            status_code=401,
            content={"detail": "Invalid or expired access token"},
            headers={"WWW-Authenticate": "Bearer"},
        )
    return await call_next(request)


@app.get("/")
@app.get("/health")
async def health():
    return {"status": "ok", "service": "studysynq-combined", "services": SERVICES}


@app.get("/health/services")
async def health_services():
    # Old gateway polled 12 services over HTTP. In-process, all are up
    # if this process is up.
    return {
        "services": {name: {"status": "ok", "status_code": 200} for name in SERVICES},
    }


# Merge routes last so root health routes win over any service route.
# Skip each sub-app's docs/openapi routes; root app serves its own.
_skip = {"/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"}
for _name in SERVICES:
    _sub = load_service_app(_name)
    for _route in _sub.routes:
        if isinstance(_route, APIRoute) and _route.path not in _skip:
            app.router.routes.append(_route)

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
