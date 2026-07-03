#!/usr/bin/env python3
"""Lightweight GPT Client for AI Commit Tool
Independent OpenAI client without project dependencies
"""

import logging
import time
from collections.abc import Callable, Sequence
from importlib import import_module
from typing import Any, Protocol, cast

from zinfra.config.secret_provider import get_secret_provider

GPT_CLIENT_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


class _OpenAIMessage(Protocol):
    content: str | None


class _OpenAIChoice(Protocol):
    message: _OpenAIMessage


class _OpenAIResponse(Protocol):
    choices: Sequence[_OpenAIChoice]


class _OpenAICompletions(Protocol):
    def create(
        self,
        *,
        model: str,
        messages: list[dict[str, str]],
        max_tokens: int,
        temperature: float,
        timeout: int,
    ) -> _OpenAIResponse: ...


class _OpenAIChat(Protocol):
    completions: _OpenAICompletions


class _OpenAIClient(Protocol):
    chat: _OpenAIChat


class LightweightGPTClient:
    """Lightweight GPT client for commit message generation"""

    def __init__(self, api_key: str | None = None, model: str = "gpt-4"):
        """Initialize GPT client

        Args:
            api_key: OpenAI API key (defaults to OPENAI_API_KEY env var)
            model: GPT model to use
        """
        self.api_key = api_key or get_secret_provider().get_optional("OPENAI_API_KEY", default="")
        self.model = model
        self.timeout = 30
        self.max_retries = 3
        self.logger = logging.getLogger(__name__)
        self.client: _OpenAIClient | None = None

        if not self.api_key:
            raise ValueError(
                "OpenAI API key not provided. Set OPENAI_API_KEY environment variable."
            )

        # Try to import openai
        try:
            openai_module = import_module("openai")
            openai_factory = cast(Callable[..., _OpenAIClient], vars(openai_module)["OpenAI"])
            self.client = openai_factory(api_key=self.api_key)
            self.openai_available = True
        except ImportError:
            self.logger.warning("OpenAI package not installed. AI features disabled.")
            self.openai_available = False

    def generate_commit_message(self, diff_content: str, context: str | None = None) -> str:
        """Generate commit message from git diff

        Args:
            diff_content: Git diff output
            context: Additional context for commit message

        Returns:
            Generated commit message
        """
        if not self.openai_available or self.client is None:
            return self._fallback_commit_message(diff_content)

        try:
            prompt = self._build_commit_prompt(diff_content, context)

            for attempt in range(self.max_retries):
                try:
                    response = self.client.chat.completions.create(
                        model=self.model,
                        messages=[
                            {
                                "role": "system",
                                "content": (
                                    "You are a helpful assistant that generates "
                                    "concise, meaningful git commit messages."
                                ),
                            },
                            {"role": "user", "content": prompt},
                        ],
                        max_tokens=200,
                        temperature=0.7,
                        timeout=self.timeout,
                    )

                    commit_message = response.choices[0].message.content
                    if not commit_message:
                        return self._fallback_commit_message(diff_content)
                    return self._clean_commit_message(commit_message)

                except GPT_CLIENT_RECOVERABLE_EXCEPTIONS as e:
                    self.logger.warning("Attempt %s failed: %s", attempt + 1, e)
                    if attempt == self.max_retries - 1:
                        raise
                    time.sleep(2**attempt)  # Exponential backoff

        except GPT_CLIENT_RECOVERABLE_EXCEPTIONS as e:
            self.logger.error("Failed to generate AI commit message: %s", e)
            return self._fallback_commit_message(diff_content)
        return self._fallback_commit_message(diff_content)

    def _build_commit_prompt(self, diff_content: str, context: str | None = None) -> str:
        """Build prompt for commit message generation"""
        prompt = f"""Generate a concise git commit message for the following changes:

{diff_content[:2000]}  # Limit diff size

Requirements:
- Use conventional commit format (type: description)
- Keep under 72 characters for the first line
- Be specific about what changed
- Use present tense
"""

        if context:
            prompt += f"\nAdditional context: {context}"

        return prompt

    def _clean_commit_message(self, message: str) -> str:
        """Clean and format commit message"""
        # Remove quotes if present
        message = message.strip("\"'")

        # Ensure it doesn't start with "commit:" or similar
        prefixes_to_remove = ["commit:", "git commit:", "message:"]
        for prefix in prefixes_to_remove:
            if message.lower().startswith(prefix):
                message = message[len(prefix) :].strip()

        # Limit first line to 72 characters
        lines = message.split("\n")
        if lines and len(lines[0]) > 72:
            lines[0] = lines[0][:69] + "..."

        return "\n".join(lines)

    def _fallback_commit_message(self, diff_content: str) -> str:
        """Generate fallback commit message when AI is unavailable"""
        # Simple heuristics based on diff content
        if "def " in diff_content or "class " in diff_content:
            return "feat: add new functionality"
        elif "fix" in diff_content.lower() or "bug" in diff_content.lower():
            return "fix: resolve issue"
        elif "test" in diff_content.lower():
            return "test: add or update tests"
        elif "doc" in diff_content.lower() or "readme" in diff_content.lower():
            return "docs: update documentation"
        else:
            return "chore: update code"

    def analyze_changes(self, files: list[str]) -> dict[str, Any]:
        """Analyze changed files and provide insights"""
        file_types: dict[str, int] = {}
        change_categories: list[str] = []
        analysis: dict[str, Any] = {
            "total_files": len(files),
            "file_types": file_types,
            "change_categories": change_categories,
            "risk_level": "low",
        }

        # Analyze file types
        for file_path in files:
            ext = file_path.split(".")[-1] if "." in file_path else "no_ext"
            file_types[ext] = file_types.get(ext, 0) + 1

        # Determine change categories
        if any("test" in f.lower() for f in files):
            change_categories.append("testing")
        if any(f.endswith((".py", ".js", ".ts", ".java")) for f in files):
            change_categories.append("code")
        if any(f.lower().endswith((".md", ".txt", ".rst")) for f in files):
            change_categories.append("documentation")
        config_extensions = (".json", ".yaml", ".yml", ".toml")
        if any("config" in f.lower() or f.endswith(config_extensions) for f in files):
            change_categories.append("configuration")

        # Assess risk level
        if len(files) > 10:
            analysis["risk_level"] = "high"
        elif len(files) > 5:
            analysis["risk_level"] = "medium"

        return analysis
