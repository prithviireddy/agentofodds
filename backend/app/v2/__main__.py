"""Start the v2 server: uv run --locked python -m backend.app.v2 [--port 8770]."""
import argparse
import sys

import uvicorn
from langgraph.checkpoint.postgres import PostgresSaver
from psycopg_pool import ConnectionPool

from backend.app.v2 import cloud_backup, db, prices, settings, universe
from backend.app.llm import usage
from backend.app.v2.api import DEFAULT_PORT, create_app
from backend.app.v2.auth import auth_settings_from_env, make_oauth_client
from backend.app.v2.graph import build_graph
from backend.app.v2.progress import ProgressStore
from backend.app.v2.sources import yahoo
from backend.app.v2.service import RunService
from backend.app.v2.settings import make_llm
from backend.app.v2.store import PostgresStore
from backend.app.v2.usage_store import UsageStore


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
    if db.current_revision(url) != "0007":
        print("The v2 database is not migrated. Run: uv run --locked alembic upgrade head", file=sys.stderr)
        return 2

    pool = ConnectionPool(conninfo=url, open=True, kwargs={"autocommit": True, "prepare_threshold": 0})
    try:
        checkpointer = PostgresSaver(pool)
        checkpointer.setup()
        store = PostgresStore(url)
        interrupted = store.fail_interrupted_runs()  # runs left 'running' by a previous stop cannot continue
        if interrupted:
            print(f"Marked {interrupted} interrupted run(s) as failed.", flush=True)
        data = settings.data_module()
        usage_store = UsageStore(url, usage.load_prices())
        usage.set_recorder(usage_store.record)
        progress = ProgressStore()
        graph = build_graph(make_llm(), store, checkpointer, data, progress=progress)
        poll_seconds = settings.price_poll_seconds()
        price_store = prices.PriceStore(url)
        price_service = prices.PriceService(price_store, universe.SYMBOLS, poll_seconds=poll_seconds)
        poller = prices.PricePoller(price_store, universe.SYMBOLS, poll_seconds, yahoo.fetch_bars)
        service = RunService(graph, store, data, progress=progress, prices=price_service)
        app = create_app(service, auth, make_oauth_client(auth), prices=price_service, usage=usage_store)
        print(f"Open {auth.public_url}/", flush=True)
        if not auth.login_configured:
            print("Warning: GOOGLE_CLIENT_ID or GOOGLE_CLIENT_SECRET is not set, so sign-in is disabled.")
        poller.start()
        cloud_backup.maybe_start_background(url)
        try:
            uvicorn.run(app, host="127.0.0.1", port=args.port)
        finally:
            poller.stop()
    finally:
        pool.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
