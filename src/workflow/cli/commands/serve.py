"""Serve command - start the API server."""

from __future__ import annotations

from argparse import Namespace

import uvicorn


def run_serve(args: Namespace) -> int:
    """Start the API server using uvicorn."""
    uvicorn.run(
        "workflow.api.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0
