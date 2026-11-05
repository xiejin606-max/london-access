import asyncio
from datetime import datetime, timezone

import httpx
import pytest

from london_nav import roadworks
from london_nav.storage import SQLiteStore

NOW = datetime(2026, 11, 5, 18, tzinfo=timezone.utc)


def event(kind='PERMIT', reference='one', **fields):
    return {'object_type': kind, 'object_reference': reference, 'event_type': 'WORK_START',
            'event_time': '2026-11-05T17:00:00Z', 'object_data': {
                'street_name': 'CHURCH STREET', 'highway_authority': 'CITY OF WESTMINSTER',
                'works_location_coordinates': 'POINT(527155 182227)',
                'work_status_ref': 'in_progress', 'actual_start_date_time': '2026-11-05T09:00:00Z',
                'proposed_end_date': '2026-11-06T00:00:00Z',
                'close_footway_ref': 'yes_provide_alternative_route', **fields}}


def test_projection_converts_bng_and_does_not_equate_road_closure_with_footway():
    item = roadworks.project_event(event())
    assert item['geometry']['type'] == 'Point'
    lon, lat = item['geometry']['coordinates']
    assert -0.18 < lon < -0.16 and 51.52 < lat < 51.53
    assert roadworks.display_event(item, NOW)['severity'] == 'high'
    other = roadworks.project_event(event(close_footway_ref='no', traffic_management_type='Road closure'))
    assert roadworks.display_event(other, NOW)['severity'] == 'medium'


@pytest.mark.parametrize('fields', [
    {'work_status_ref': 'completed'}, {'actual_end_date_time': '2026-11-05T10:00:00Z'},
    {'permit_status': 'revoked'}, {'cancelled': 'Yes'},
    {'work_status_ref': 'planned', 'actual_start_date_time': None, 'proposed_end_date': '2026-11-04T00:00:00Z'},
])
def test_ended_events_are_not_current_hazards(fields):
    assert roadworks.display_event(roadworks.project_event(event(**fields)), NOW) is None


def test_future_unknown_and_overdue_are_explicit_and_section58_not_closure():
    planned = roadworks.project_event(event(work_status_ref='planned', actual_start_date_time=None,
                                           proposed_start_date='2026-11-07T00:00:00Z'))
    assert roadworks.display_event(planned, NOW)['phase'] == 'planned'
    late = roadworks.project_event(event(proposed_end_date='2026-11-04T00:00:00Z'))
    assert roadworks.display_event(late, NOW)['phase'] == 'overdue'
    unknown = roadworks.project_event(event(work_status_ref=None, actual_start_date_time=None, proposed_end_date=None))
    assert roadworks.display_event(unknown, NOW)['phase'] == 'unknown'
    section = roadworks.project_event(event('SECTION_58', section_58_coordinates='POINT(527155 182227)',
                                            start_date='2026-11-01T00:00:00Z', end_date='2027-11-01T00:00:00Z'))
    assert roadworks.display_event(section, NOW)['severity'] == 'info'


def test_geometry_outside_london_or_malformed_is_not_invented():
    for value in ['not wkt', 'POINT(NaN 182227)', 'POINT(-0.17 51.52)', 'POINT(300000 700000)']:
        assert roadworks.project_event(event(works_location_coordinates=value)) is None
    crossing = roadworks.project_event(event(works_location_coordinates='LINESTRING(526900 182227,527400 182227)'))
    assert crossing['geometry']['type'] == 'LineString'


def route(geometry, mode='wheelchair', **more):
    return {'travel_mode': mode, 'geometry': geometry, 'duration_s': 600, **more}


def test_ground_proximity_not_underground_and_planned_not_current_risk(tmp_path):
    async def run():
        store = SQLiteStore(tmp_path / 'events.db')
        payload = event()
        key = ('objects', 'PERMIT:one')
        await store.transact([key], lambda _: (None, {key: payload}))
        await roadworks.backfill(store)
        service = roadworks.Roadworks(store, now=lambda: NOW)
        item = roadworks.project_event(payload)
        x, y = item['geometry']['coordinates']
        line = {'type': 'LineString', 'coordinates': [[x-.001,y], [x+.001,y]]}
        routes = [route(line), route(line, 'transit', legs=[{'mode':'tube','geometry':line}]),
                  route(line, 'transit', legs=[{'mode':'walking','geometry':line}]),
                  route(line, 'transit', legs=[{'mode':'walking'}])]
        await service.assess(routes)
        assert routes[0]['roadworks']['high_count'] == 1
        assert routes[0]['roadworks']['impacts'][0]['distance_m'] < 2
        assert routes[1]['roadworks']['risk_score'] == 0
        assert routes[2]['roadworks']['high_count'] == 1
        assert routes[3]['roadworks']['status'] == 'partial'
        data = await service.map_data([x-.0001,y-.0001,x+.0001,y+.0001])
        assert len(data['features']) == 1
        assert 'payload' not in str(data)
    asyncio.run(run())


def test_directory_failure_is_unavailable_and_backfill_is_required(tmp_path, monkeypatch):
    async def run():
        store = SQLiteStore(tmp_path / 'events.db')
        service = roadworks.Roadworks(store, now=lambda: NOW)
        assert (await service.map_data())['status'] == 'initializing'
        async def broken(*args):
            raise OSError('secret database details')
        monkeypatch.setattr(store, 'get', broken)
        failed = roadworks.Roadworks(store, now=lambda: NOW)
        result = await failed.map_data()
        assert result['status'] == 'unavailable'
        assert 'secret' not in str(result)
    asyncio.run(run())


def test_cache_is_bounded_and_completed_work_disappears_after_refresh(tmp_path):
    async def run():
        store = SQLiteStore(tmp_path / 'events.db')
        value = event()
        key = ('objects', 'PERMIT:one')
        await store.transact([key], lambda _: (None, {key:value}))
        await roadworks.backfill(store)
        ticks = [0]
        service = roadworks.Roadworks(store, now=lambda: NOW, clock=lambda:ticks[0])
        assert len((await service.map_data())['features']) == 1
        done = event(work_status_ref='completed')
        done['event_time']='2026-11-05T17:50:00Z'
        shard = roadworks.shard_key(done)
        await store.transact([shard], lambda before:(None,{shard:roadworks.update_shard(before[shard],done)}))
        ticks[0] = 121
        assert (await service.map_data())['features'] == []
    asyncio.run(run())


def test_risk_influences_balanced_recommendation_and_assistant_evidence():
    from london_nav.journey_analysis import summarize, compare
    from london_nav.schemas import Preferences
    from london_nav.decision_support import evidence_catalog
    report = {'status':'ok','risk_score':3,'high_count':1,'medium_count':0,'impacts':[],
              'summary':'路线附近有 1 处道路事件，其中 1 处需重点确认。','note':'数据范围有限'}
    facts = summarize([{'travel_mode':'wheelchair','duration_s':100,'distance_m':100,'roadworks':report},
                       {'travel_mode':'wheelchair','duration_s':200,'distance_m':200,
                        'roadworks':{**report,'risk_score':0,'high_count':0,'summary':'未发现路线附近的道路事件'}}])
    assert compare(facts, Preferences())['recommended_index'] == 1
    assert compare(facts, Preferences(priority='fastest'))['recommended_index'] == 0
    assert any('道路事件' in row['text'] for row in evidence_catalog({'routes':facts}))


def test_live_route_response_and_chat_use_stored_events(tmp_path):
    from fastapi.testclient import TestClient
    from london_nav.app import create_app
    from london_nav.config import Settings
    from london_nav.ors import OrsGateway
    from test_routes import REQUEST, ROUTE_RESPONSE
    from copy import deepcopy
    settings = Settings(_env_file=None, ors_api_key='testing', street_manager_enabled=True,
                        data_path=tmp_path/'events.db')
    payload = event(proposed_end_date='2099-01-01T00:00:00Z')
    async def seed():
        s=SQLiteStore(settings.data_path); k=('objects','PERMIT:one')
        await s.transact([k],lambda _:(None,{k:payload})); await roadworks.backfill(s)
    asyncio.run(seed())
    lon,lat=roadworks.project_event(payload)['geometry']['coordinates']
    response=deepcopy(ROUTE_RESPONSE)
    response['features'][0]['geometry']['coordinates']=[[lon-.001,lat],[lon+.001,lat]]
    gateway=OrsGateway(settings,httpx.AsyncClient(transport=httpx.MockTransport(lambda _:httpx.Response(200,json=response))))
    with TestClient(create_app(settings,gateway=gateway)) as client:
        for invalid in ['nan,51,0,52','1,2,3','0,52,-1,51']:
            assert client.get('/api/roadworks',params={'bbox':invalid}).status_code==422
        data=client.post('/api/routes',json=REQUEST).json()
        assert data['routes'][0]['roadworks']['high_count']==1
        assert data['roadworks_checked'] is True
        assert 'CHURCH STREET' in str(data)
        chat=client.post('/api/chat',json={'message':'这条路线有没有施工？','model_id':'local',
                                         'route_context_id':data['context_id'],'selected_index':0}).json()
        assert 'CHURCH STREET' in chat['reply']
        assert '尚未接入' not in chat['reply']


def test_unprojectable_event_marks_partial_coverage(tmp_path):
    async def run():
        store=SQLiteStore(tmp_path/'events.db')
        value=event(works_location_coordinates='POINT(bad coordinates)')
        key=('objects','PERMIT:one'); meta=('meta','street_manager')
        await store.transact([key,meta],lambda _:(None,{key:value,meta:{'last_received_at':NOW.isoformat(),
            'subscriptions':{str(i):{'status':'confirmed'} for i in range(3)}}}))
        await roadworks.backfill(store)
        view=await roadworks.Roadworks(store,now=lambda:NOW).map_data()
        assert view['status']=='partial'
        assert view['unlocated_events']==1
    asyncio.run(run())


def test_completed_work_cannot_be_resurrected_by_older_permit_revision():
    old=event(reference='work-01',work_reference_number='work')
    old['event_time']='2026-10-20T17:00:00Z'
    done=event(reference='work-02',work_reference_number='work',work_status_ref='completed')
    done['event_time']='2026-10-21T17:00:00Z'
    assert roadworks.shard_key(old)==roadworks.shard_key(done)
    saved=roadworks.update_shard(None,done)
    saved=roadworks.update_shard(saved,old)
    assert not any(roadworks.display_event(item,NOW) for item in saved['items'].values())


def test_source_silence_is_stale_even_after_successful_database_read(tmp_path):
    async def run():
        store=SQLiteStore(tmp_path/'events.db');meta=('meta','street_manager')
        await store.transact([meta],lambda _:(None,{meta:{'last_received_at':'2026-10-01T12:00:00Z',
            'subscriptions':{str(i):{'status':'confirmed'} for i in range(3)}}}))
        await roadworks.backfill(store)
        data=await roadworks.Roadworks(store,now=lambda:NOW).map_data()
        assert data['status']=='stale'
        assert data['checked_at']==NOW.isoformat()
    asyncio.run(run())


def test_bst_date_only_boundaries_keep_the_london_day_and_precision():
    value=event(work_status_ref='planned',actual_start_date_time=None,
                proposed_start_date='2026-07-04T23:00:00Z',proposed_end_date='2026-07-05T23:00:00Z')
    item=roadworks.project_event(value)
    assert roadworks.timestamp(item['end'])==datetime(2026,7,6,23,tzinfo=timezone.utc)
    assert item['end_date_only']=='2026-07-06'
    assert roadworks.display_event(item,datetime(2026,7,6,12,tzinfo=timezone.utc)) is not None


def test_reverted_start_does_not_claim_work_in_progress():
    value=event(work_status_ref='planned',actual_start_date_time=None,proposed_start_date='2026-11-05T00:00:00Z')
    value['event_type']='WORK_START_REVERTED'
    assert roadworks.display_event(roadworks.project_event(value),NOW)['phase']=='scheduled'


def test_bus_closure_and_taxi_entrance_are_assessed_independently(tmp_path):
    async def run():
        store=SQLiteStore(tmp_path/'events.db');value=event(close_footway_ref='no',traffic_management_type='Road closure')
        key=('objects','PERMIT:one');await store.transact([key],lambda _:(None,{key:value}));await roadworks.backfill(store)
        x,y=roadworks.project_event(value)['geometry']['coordinates']
        walk={'type':'LineString','coordinates':[[x-.001,y],[x+.001,y]]}
        bus={'type':'LineString','coordinates':[[x-.001,y+.0001],[x+.001,y+.0001]]}
        far={'type':'LineString','coordinates':[[x-.001,y+.01],[x+.001,y+.01]]}
        routes=[route(walk,'transit',legs=[{'mode':'walking','geometry':walk},{'mode':'bus','geometry':bus}]),
                route(far,'taxi',access_points=[{'type':'Point','coordinates':[x,y]}])]
        await roadworks.Roadworks(store,now=lambda:NOW).assess(routes)
        assert routes[0]['roadworks']['high_count']==1
        assert routes[0]['roadworks']['impacts'][0]['segment_mode']=='bus'
        assert routes[1]['roadworks']['total']==1
        assert routes[1]['roadworks']['impacts'][0]['segment_mode']=='access_point'
    asyncio.run(run())
