"""Restore command - restore from zstd-compressed tar backup."""

from __future__ import annotations

import io
import json
import sys
import tarfile
from argparse import Namespace
from typing import Any

import zstandard as zstd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from workflow.infrastructure import get_settings


TABLES_RESTORE_ORDER = [
    "settings",
    "threads",
    "runs",
    "feedback",
    "audit_log",
    "outbox",
]


async def run_restore(args: Namespace) -> int:
    """Restore the database from a zstd-compressed tar backup."""
    input_path = args.input

    if not input_path.endswith(".tar.zst"):
        print(f"Warning: Expected .tar.zst file, got {input_path}", file=sys.stderr)

    # Determine database URL
    if args.db_url:
        db_url = args.db_url
    else:
        settings = get_settings()
        db_url = settings.db.dsn

    print(f"Restoring from {input_path}...")

    # Read and decompress
    with open(input_path, "rb") as f:
        compressed_data = f.read()

    dctx = zstd.ZstdDecompressor()
    tar_data = dctx.decompress(compressed_data)

    # Parse tar
    tar_buffer = io.BytesIO(tar_data)
    tables_data: dict[str, list[dict[str, Any]]] = {}

    with tarfile.open(fileobj=tar_buffer, mode="r") as tar:
        # Read metadata
        metadata_file = tar.extractfile("metadata.json")
        if metadata_file is None:
            print("Error: metadata.json not found in backup", file=sys.stderr)
            return 1

        metadata = json.loads(metadata_file.read().decode("utf-8"))
        print(f"  Backup created: {metadata['created_at']}")
        print(f"  Backup version: {metadata['version']}")

        # Read each table
        for member in tar.getmembers():
            if member.name.startswith("tables/") and member.name.endswith(".jsonl"):
                table_name = member.name[7:-6]  # Strip "tables/" and ".jsonl"
                table_file = tar.extractfile(member)
                if table_file is None:
                    continue

                content = table_file.read().decode("utf-8")
                rows = [json.loads(line) for line in content.strip().split("\n") if line]
                tables_data[table_name] = rows
                print(f"  Found {table_name}: {len(rows)} rows")

    # Confirm if not forced
    if not args.force:
        print("\nThis will DELETE all existing data. Continue? [y/N] ", end="")
        confirm = input().strip().lower()
        if confirm != "y":
            print("Aborted.")
            return 1

    # Connect and restore
    engine = create_async_engine(db_url)

    try:
        async with engine.begin() as conn:
            # Disable foreign key checks temporarily
            await conn.execute(text("SET session_replication_role = 'replica'"))

            # Truncate tables in reverse order
            for table_name in reversed(TABLES_RESTORE_ORDER):
                if table_name in tables_data:
                    await conn.execute(text(f"TRUNCATE TABLE {table_name} CASCADE"))  # noqa: S608
                    print(f"  Truncated {table_name}")

            # Restore tables in order
            for table_name in TABLES_RESTORE_ORDER:
                if table_name not in tables_data:
                    continue

                rows = tables_data[table_name]
                if not rows:
                    continue

                # Build INSERT statement
                columns = list(rows[0].keys())
                # Handle 'metadata' column rename
                col_names = ", ".join(
                    f'"{c}"' if c == "metadata" else c for c in columns
                )
                placeholders = ", ".join(f":{c}" for c in columns)

                for row in rows:
                    # Convert any nested dicts/lists to JSON strings for JSONB columns
                    params = {}
                    for k, v in row.items():
                        if isinstance(v, (dict, list)):
                            params[k] = json.dumps(v)
                        else:
                            params[k] = v

                    await conn.execute(
                        text(f"INSERT INTO {table_name} ({col_names}) VALUES ({placeholders})"),  # noqa: S608
                        params,
                    )

                print(f"  Restored {table_name}: {len(rows)} rows")

            # Reset sequences for tables with serial columns
            if "audit_log" in tables_data and tables_data["audit_log"]:
                max_id = max(row["id"] for row in tables_data["audit_log"])
                await conn.execute(
                    text(f"SELECT setval('audit_log_id_seq', {max_id})")
                )

            if "outbox" in tables_data and tables_data["outbox"]:
                max_id = max(row["id"] for row in tables_data["outbox"])
                await conn.execute(
                    text(f"SELECT setval('outbox_id_seq', {max_id})")
                )

            # Re-enable foreign key checks
            await conn.execute(text("SET session_replication_role = 'origin'"))

        print("\nRestore complete!")

    finally:
        await engine.dispose()

    return 0
