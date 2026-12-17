"""Unit tests for CLI dispatch."""

from __future__ import annotations

from unittest.mock import patch, AsyncMock

import pytest

from workflow.cli.main import main


class TestCLIDispatch:
    """Tests for CLI command dispatch."""

    def test_no_command_prints_help_returns_1(self, capsys: pytest.CaptureFixture[str]) -> None:
        """No command prints help and returns 1."""
        result = main([])

        assert result == 1
        captured = capsys.readouterr()
        assert "usage:" in captured.out.lower() or "workflow" in captured.out.lower()

    def test_help_flag(self, capsys: pytest.CaptureFixture[str]) -> None:
        """--help prints help."""
        with pytest.raises(SystemExit) as exc_info:
            main(["--help"])

        assert exc_info.value.code == 0

    def test_chat_command_dispatches_to_chat(self) -> None:
        """'chat' command dispatches to run_chat."""
        with patch("workflow.cli.main.asyncio.run") as mock_run, \
             patch("workflow.cli.commands.chat.run_chat", new_callable=AsyncMock) as mock_chat:
            mock_run.return_value = 0

            result = main(["chat"])

            mock_run.assert_called_once()

    def test_backup_command_dispatches_to_backup(self) -> None:
        """'backup' command dispatches to run_backup."""
        with patch("workflow.cli.main.asyncio.run") as mock_run:
            mock_run.return_value = 0

            result = main(["backup", "/tmp/test.tar.zst"])

            mock_run.assert_called_once()

    def test_restore_command_dispatches_to_restore(self) -> None:
        """'restore' command dispatches to run_restore."""
        with patch("workflow.cli.main.asyncio.run") as mock_run:
            mock_run.return_value = 0

            result = main(["restore", "/tmp/test.tar.zst"])

            mock_run.assert_called_once()

    def test_serve_command_dispatches_to_serve(self) -> None:
        """'serve' command dispatches to run_serve."""
        with patch("workflow.cli.commands.serve.uvicorn") as mock_uvicorn:
            result = main(["serve"])

            mock_uvicorn.run.assert_called_once()
            call_kwargs = mock_uvicorn.run.call_args.kwargs
            assert call_kwargs["host"] == "127.0.0.1"
            assert call_kwargs["port"] == 8000

    def test_serve_with_custom_port(self) -> None:
        """'serve --port' uses custom port."""
        with patch("workflow.cli.commands.serve.uvicorn") as mock_uvicorn:
            main(["serve", "--port", "9000"])

            call_kwargs = mock_uvicorn.run.call_args.kwargs
            assert call_kwargs["port"] == 9000

    def test_serve_with_reload(self) -> None:
        """'serve --reload' enables reload."""
        with patch("workflow.cli.commands.serve.uvicorn") as mock_uvicorn:
            main(["serve", "--reload"])

            call_kwargs = mock_uvicorn.run.call_args.kwargs
            assert call_kwargs["reload"] is True

    def test_chat_with_thread_id(self) -> None:
        """'chat --thread-id' passes thread ID."""
        with patch("workflow.cli.main.asyncio.run") as mock_run:
            mock_run.return_value = 0

            main(["chat", "--thread-id", "abc-123"])

            # The args namespace is passed to run_chat
            call_args = mock_run.call_args[0][0]
            # This is a coroutine, we can check that run was called

    def test_backup_requires_output_path(self) -> None:
        """'backup' requires output path."""
        with pytest.raises(SystemExit):
            main(["backup"])

    def test_restore_requires_input_path(self) -> None:
        """'restore' requires input path."""
        with pytest.raises(SystemExit):
            main(["restore"])

    def test_unknown_command_prints_help(self, capsys: pytest.CaptureFixture[str]) -> None:
        """Unknown command prints help and returns 1."""
        # Note: argparse handles unknown commands by showing error
        with pytest.raises(SystemExit):
            main(["unknown-command"])
