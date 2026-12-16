# test_live_updates.py (#32)
# Checks the LiveUpdates class WITHOUT Kafka: we call tell_everyone ourselves,
# as the Kafka thread would, and check what each open page (queue) receives.

import asyncio

from app.live_updates import LiveUpdates


# Every open page gets the changed order id
def test_every_open_page_hears_the_change():
    async def scenario():
        live = LiveUpdates()
        live.loop = asyncio.get_running_loop()   # normally set by start()
        page_a = live.add_listener()
        page_b = live.add_listener()
        live.tell_everyone(12)                   # "order 12 changed"
        return await page_a.get(), await page_b.get()

    assert asyncio.run(scenario()) == (12, 12)


# A page that was closed (remove_listener) gets nothing
def test_closed_page_hears_nothing():
    async def scenario():
        live = LiveUpdates()
        live.loop = asyncio.get_running_loop()
        page = live.add_listener()
        live.remove_listener(page)
        live.tell_everyone(12)
        await asyncio.sleep(0)                   # let the loop run the handed-over work
        return page.empty()

    assert asyncio.run(scenario()) is True
