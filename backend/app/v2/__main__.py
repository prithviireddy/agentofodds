"""Start the v2 server: uv run --locked python -m backend.app.v2 [--port 8770]."""
import argparse
import sys

import uvicorn
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg_pool import ConnectionPool

from backend.app.v2 import db, settings
from backend.app.v2.api import DEFAULT_PORT, create_app
from backend.app.v2.auth import auth_settings_from_env, make_oauth_client
from backend.app.v2.graph import build_graph
from backend.app.v2.service import RunService
from backend.app.v2.settings import make_llm
from backend.app.v2.store import PostgresStore


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Run the Agent of Odds v2 server on 127.0.0.1.")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT)
    args = parser.parse_args(argv)

    settings.load_env()
    try:
        auth = auth_settings_from_env(args.port)
    except ValueError:
        print("AOO_SESSION_SECRET is not set. Add it to .env (see .env.example).", file=sys.stderr)
        return 2
    url = settings.database_url()
    if url is None:
        print("AOO_DATABASE_URL is not set. Add it to .env (see .env.example).", file=sys.stderr)
        return 2
    if db.current_revision(url) != "0003":
        print("The v2 database is not migrated. Run: uv run --locked alembic upgrade head", file=sys.stderr)
        return 2

    pool = ConnectionPool(conninfo=url, open=True, kwargs={"autocommit": True, "prepare_threshold": 0})
    try:
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()
        store = PostgresStore(url)
        data = settings.data_module()
        graph = build_graph(make_llm(), store, checkpointer, data)
        app = create_app(RunService(graph, store, data), auth, make_oauth_client(auth))
        print(f"Open {auth.public_url}/v2/", flush=True)
        if not auth.login_configured:
            print("Warning: GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET is not set, so sign-in is disabled.")
        uvicorn.run(app, host="127.0.0.1", port=args.port)
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
