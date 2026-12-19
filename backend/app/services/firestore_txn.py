"""Compatibility shim: transactions now run on Supabase Postgres."""
from app.services.txn import run_transaction
__all__ = ["run_transaction"]
