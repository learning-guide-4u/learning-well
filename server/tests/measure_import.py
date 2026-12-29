"""Shows why Lumi reads large documents in another process. It is not a test, so start it by hand:

    python -m tests.measure_import

A thread shares its turn with everything else in Lumi, so requests have to wait for it. Another
process works next to it. The longest pause is what a user would feel.
"""

import asyncio
import tempfile
from concurrent.futures import Executor, ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
from time import perf_counter

from app.services.uploads import read_document

EVENT = """BEGIN:VEVENT
UID:{0}
SUMMARY:Meeting {0}
DTSTART;TZID=Asia/Kolkata:20260305T103000
DTEND;TZID=Asia/Kolkata:20260305T113000
RRULE:FREQ=WEEKLY;BYDAY=TH
END:VEVENT
"""


async def measure(name: str, helper: Executor, file: Path) -> None:
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(helper, len, "")  # Starting the helper is not part of it.
    started = perf_counter()
    work = loop.run_in_executor(helper, read_document, file, file.name, file.name, "UTC")
    pauses = []
    while not work.done():
        before = perf_counter()
        await asyncio.sleep(0.001)
        pauses.append((perf_counter() - before) * 1000)
    seconds = perf_counter() - started
    pauses.sort()
    usual, longest = pauses[len(pauses) // 2], pauses[-1]
    print(f"{name:16} {seconds:6.1f} s   usual pause {usual:6.1f} ms   longest {longest:6.1f} ms")


async def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "calendar.ics"
        events = "".join(EVENT.format(number) for number in range(20_000))
        file.write_text(f"BEGIN:VCALENDAR\n{events}END:VCALENDAR\n")
        print(f"A calendar file with {file.stat().st_size / 1_000_000:.1f} MB")
        with ThreadPoolExecutor(1) as thread, ProcessPoolExecutor(1) as process:
            await measure("In a thread", thread, file)
            await measure("In a process", process, file)


if __name__ == "__main__":
    asyncio.run(main())
