"""Main CLI entry point."""

from __future__ import annotations

import argparse
import asyncio
import sys
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    """Main CLI entry point."""
    parser = argparse.ArgumentParser(
        prog="wf",
        description="Workflow Agent Platform CLI",
    )
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # Chat command
    chat_parser = subparsers.add_parser("chat", help="Interactive chat session")
    chat_parser.add_argument(
        "--thread-id",
        help="Existing thread ID to continue (creates new if not specified)",
    )
    chat_parser.add_argument(
        "--api-url",
        default="http://localhost:8000",
        help="API base URL (default: http://localhost:8000)",
    )
    chat_parser.add_argument(
        "--token",
        default="dev-token-change-me",
        help="Authentication token",
    )

    # Backup command
    backup_parser = subparsers.add_parser("backup", help="Create a backup")
    backup_parser.add_argument(
        "output",
        help="Output file path (will be .tar.zst)",
    )
    backup_parser.add_argument(
        "--db-url",
        help="Database URL (default: from environment)",
    )

    # Restore command
    restore_parser = subparsers.add_parser("restore", help="Restore from backup")
    restore_parser.add_argument(
        "input",
        help="Input backup file (.tar.zst)",
    )
    restore_parser.add_argument(
        "--db-url",
        help="Database URL (default: from environment)",
    )
    restore_parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite existing data without confirmation",
    )

    # Serve command (convenience wrapper for uvicorn)
    serve_parser = subparsers.add_parser("serve", help="Start the API server")
    serve_parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="Host to bind to (default: 127.0.0.1)",
    )
    serve_parser.add_argument(
        "--port",
        type=int,
        default=8000,
        help="Port to bind to (default: 8000)",
    )
    serve_parser.add_argument(
        "--reload",
        action="store_true",
        help="Enable auto-reload for development",
    )

    args = parser.parse_args(argv)

    if args.command is None:
        parser.print_help()
        return 1

    if args.command == "chat":
        from workflow.cli.commands.chat import run_chat

        return asyncio.run(run_chat(args))
    elif args.command == "backup":
        from workflow.cli.commands.backup import run_backup

        return asyncio.run(run_backup(args))
    elif args.command == "restore":
        from workflow.cli.commands.restore import run_restore

        return asyncio.run(run_restore(args))
    elif args.command == "serve":
        from workflow.cli.commands.serve import run_serve

        return run_serve(args)
    else:
        parser.print_help()
        return 1


if __name__ == "__main__":
    sys.exit(main())
