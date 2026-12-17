"""Backup command - create zstd-compressed tar backup."""

from __future__ import annotations

import io
import json
import os
import tarfile
from argparse import Namespace
from datetime import datetime, timezone

import zstandard as zstd
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from workflow.infrastructure import get_settings


TABLES_TO_BACKUP = [
    "threads",
    "runs",
    "feedback",
    "audit_log",
    "outbox",
    "settings",
]


async def run_backup(args: Namespace) -> int:
    """Create a backup of the database to a zstd-compressed tar file."""
    # Determine database URL
    if args.db_url:
        db_url = args.db_url
    else:
        settings = get_settings()
        db_url = settings.db.dsn

    # Ensure output path ends with .tar.zst
    output_path = args.output
    if not output_path.endswith(".tar.zst"):
        output_path = f"{output_path}.tar.zst"

    print(f"Creating backup to {output_path}...")

    # Connect to database
    engine = create_async_engine(db_url)

    try:
        async with engine.connect() as conn:
            # Create in-memory tar
            tar_buffer = io.BytesIO()

            with tarfile.open(fileobj=tar_buffer, mode="w") as tar:
                # Add metadata
                metadata = {
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "version": "0.1.0",
                    "tables": TABLES_TO_BACKUP,
                }
                metadata_bytes = json.dumps(metadata, indent=2).encode("utf-8")
                metadata_info = tarfile.TarInfo(name="metadata.json")
                metadata_info.size = len(metadata_bytes)
                tar.addfile(metadata_info, io.BytesIO(metadata_bytes))

                # Backup each table
                for table_name in TABLES_TO_BACKUP:
                    print(f"  Backing up {table_name}...")

                    # Fetch all rows as JSON
                    result = await conn.execute(
                        text(f"SELECT row_to_json(t) FROM {table_name} t")  # noqa: S608
                    )
                    rows = [row[0] for row in result.fetchall()]

                    # Add to tar as JSONL
                    table_data = "\n".join(json.dumps(row) for row in rows)
                    table_bytes = table_data.encode("utf-8")

                    table_info = tarfile.TarInfo(name=f"tables/{table_name}.jsonl")
                    table_info.size = len(table_bytes)
                    tar.addfile(table_info, io.BytesIO(table_bytes))

                    print(f"    {len(rows)} rows")

            # Compress with zstd
            tar_data = tar_buffer.getvalue()
            cctx = zstd.ZstdCompressor(level=3)
            compressed_data = cctx.compress(tar_data)

            # Write to file
            with open(output_path, "wb") as f:
                f.write(compressed_data)

            print(f"\nBackup complete: {output_path}")
            print(f"  Uncompressed: {len(tar_data):,} bytes")
            print(f"  Compressed: {len(compressed_data):,} bytes")
            print(f"  Ratio: {len(compressed_data) / len(tar_data):.1%}")

    finally:
        await engine.dispose()

    return 0
