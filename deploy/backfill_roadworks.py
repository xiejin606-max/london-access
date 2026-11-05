"""Build the current London event directory from already verified stored objects."""
import argparse
import asyncio
import json
from pathlib import Path

from london_nav.config import Settings
from london_nav.storage import make_store
from london_nav.roadworks import backfill, Roadworks, identity


async def run(snapshot=None):
    settings = Settings()
    if snapshot and settings.storage_backend != 'sqlite':
        raise SystemExit('Snapshot import is restricted to a local SQLite database.')
    store = make_store(settings)
    try:
        if snapshot:
            data = json.loads(Path(snapshot).read_text())
            for event in data['objects']:
                key = ('objects', identity(event))
                await store.transact([key], lambda _, key=key, event=event: (None, {key:event}))
            key = ('meta', 'street_manager')
            await store.transact([key], lambda _: (None, {key:data['meta']}))
        count = await backfill(store)
        view = await Roadworks(store).map_data()
        print(json.dumps({'indexed_objects':count,'visible_events':view['total'],'status':view['status']}))
    finally:
        await store.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--snapshot', help='Local verified-data snapshot for acceptance testing only')
    asyncio.run(run(parser.parse_args().snapshot))
