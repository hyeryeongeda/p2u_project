"""진행률 유틸 sync/async 양쪽 동작 스모크.

실행:
    docker exec backend-api-1 python scripts/check_progress.py
"""
import asyncio

from utils.progress import (
    clear_progress_sync,
    get_progress,
    set_progress_sync,
)


async def main() -> None:
    drawing_id = "smoke-test"

    set_progress_sync(drawing_id, 75)
    value = await get_progress(drawing_id)
    print(f"after sync set: {value}")
    assert value == 75, f"expected 75, got {value}"

    clear_progress_sync(drawing_id)
    value = await get_progress(drawing_id)
    print(f"after sync clear: {value}")
    assert value == 0, f"expected 0, got {value}"

    print("OK")


if __name__ == "__main__":
    asyncio.run(main())
