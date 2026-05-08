"""Quick live API connectivity check.

This script sends one tiny request to the configured provider. It is useful
before running the full pipeline because it confirms that `.env`, API endpoint,
model name, and network access are all valid.

Usage:
    python scripts/check_api.py
"""

import asyncio
import os
import sys
from pathlib import Path

from dotenv import load_dotenv

# Allow this file to be executed from the repository root without installing the package.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.api_client import ChatMessage, ProviderConfig, UnifiedAPIClient


async def main() -> None:
    """Load credentials, send one health-check request, then close the client."""
    load_dotenv()
    key_env = "ZHIPU_API_KEY_1"
    if not os.environ.get(key_env):
        raise SystemExit(
            "Missing ZHIPU_API_KEY_1. Run `cp .env.example .env` and add your API key."
        )

    # Use a single provider for the health check to keep the request cheap and deterministic.
    provider = ProviderConfig(
        name="zhipu_key1",
        base_url="https://open.bigmodel.cn/api/paas/v4",
        api_key_env=key_env,
        model=os.environ.get("ZHIPU_MODEL", "glm-4-flash-250414"),
        max_tokens=64,
        temperature=0.2,
    )
    client = UnifiedAPIClient([provider], max_concurrent=1, retry_attempts=2, retry_delay=2)
    try:
        # Keep max_tokens low: the goal is connectivity, not content quality.
        response = await client.chat(
            messages=[ChatMessage(role="user", content="Reply with: connection ok")],
            max_tokens=16,
        )
        if not response.success:
            raise SystemExit(f"API check failed: {response.error}")
        print("API connection succeeded.")
        print(f"Model: {response.model}")
        print(f"Response: {response.content.strip()[:120]}")
    finally:
        await client.close()


if __name__ == "__main__":
    # Run the asynchronous health check when the script is executed directly.
    asyncio.run(main())
