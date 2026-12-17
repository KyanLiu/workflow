"""Interactive chat CLI command."""

from __future__ import annotations

import json
import sys
from argparse import Namespace
from typing import TYPE_CHECKING

import httpx

if TYPE_CHECKING:
    pass


async def run_chat(args: Namespace) -> int:
    """Run an interactive chat session."""
    api_url = args.api_url.rstrip("/")
    headers = {"Authorization": f"Bearer {args.token}"}

    async with httpx.AsyncClient(timeout=120.0) as client:
        # Get or create thread
        thread_id = args.thread_id
        if thread_id is None:
            # Create new thread
            resp = await client.post(
                f"{api_url}/v1/threads",
                headers=headers,
                json={"title": "CLI Chat Session"},
            )
            if resp.status_code != 201:
                print(f"Error creating thread: {resp.status_code} {resp.text}", file=sys.stderr)
                return 1
            thread_id = resp.json()["id"]
            print(f"Created new thread: {thread_id}")
        else:
            # Verify thread exists
            resp = await client.get(
                f"{api_url}/v1/threads/{thread_id}",
                headers=headers,
            )
            if resp.status_code != 200:
                print(f"Thread not found: {thread_id}", file=sys.stderr)
                return 1
            print(f"Continuing thread: {thread_id}")

        print("\nType your message and press Enter. Type 'quit' or Ctrl+C to exit.\n")

        while True:
            try:
                # Get user input
                user_input = input("You: ").strip()
                if not user_input:
                    continue
                if user_input.lower() in ("quit", "exit", "q"):
                    print("Goodbye!")
                    break

                # Stream response
                print("Assistant: ", end="", flush=True)

                async with client.stream(
                    "POST",
                    f"{api_url}/v1/chat",
                    headers=headers,
                    json={"thread_id": thread_id, "message": user_input},
                ) as response:
                    if response.status_code != 200:
                        body = await response.aread()
                        print(f"\nError: {response.status_code} {body.decode()}", file=sys.stderr)
                        continue

                    async for line in response.aiter_lines():
                        if not line:
                            continue
                        if line.startswith("event:"):
                            event_type = line[6:].strip()
                            continue
                        if line.startswith("data:"):
                            data_str = line[5:].strip()
                            try:
                                data = json.loads(data_str)
                                if "token" in data:
                                    print(data["token"], end="", flush=True)
                                elif "error" in data:
                                    print(f"\nError: {data['error']}", file=sys.stderr)
                            except json.JSONDecodeError:
                                pass

                print("\n")

            except KeyboardInterrupt:
                print("\nGoodbye!")
                break
            except EOFError:
                print("\nGoodbye!")
                break

    return 0
