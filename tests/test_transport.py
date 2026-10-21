import asyncio
import json
from copy import deepcopy

import httpx
import pytest
from london_nav.config import Settings
from london_nav.ors import OrsGateway, ProviderError
from london_nav.schemas import RouteRequest
from test_routes import REQUEST, ROUTE_RESPONSE, application

@pytest.mark.parametrize('mode,profile', [('walking','foot-walking'), ('taxi','driving-car')])
def test_mode_uses_correct_ors_profile(mode, profile):
    def handler(req):
        assert req.url.path == f'/v2/directions/{profile}/geojson'
        body = json.loads(req.content)
        assert 'profile_params' not in body['options']
        if mode == 'taxi': assert 'steps' not in body['options']['avoid_features']
        return httpx.Response(200,json=ROUTE_RESPONSE)
    with application(handler) as app:
        r=app.post('/api/routes',json={**REQUEST,'travel_mode':mode})
        assert r.status_code == 200
        assert r.json()['routes'][0]['travel_mode'] == mode

JOURNEY = {'journeys':[{'duration':20,'legs':[
 {'duration':4,'distance':200,'mode':{'id':'walking'},'departurePoint':{'commonName':'Origin'},'arrivalPoint':{'commonName':'Station A','naptanId':'A'},'path':{'lineString':'[[51.508,-0.1281],[51.51,-0.12]]'},'instruction':{'summary':'Walk to A'},'disruptions':[]},
 {'duration':10,'distance':52,'mode':{'id':'tube'},'departurePoint':{'commonName':'Station A','naptanId':'A'},'arrivalPoint':{'commonName':'Station B','naptanId':'B'},'path':{'lineString':'[[51.51,-0.12],[51.5194,-0.1269]]'},'instruction':{'summary':'Take line'},'routeOptions':[{'name':'Test line'}],'disruptions':[]},
 {'duration':6,'distance':300,'mode':{'id':'walking'},'departurePoint':{'commonName':'Station B','naptanId':'B'},'arrivalPoint':{'commonName':'Destination'},'path':{'lineString':'[[51.5194,-0.1269],[51.52,-0.12]]'},'instruction':{'summary':'Walk to destination'},'disruptions':[]}
]}]}

def run_transit(handler):
    from london_nav.transport import TransportPlanner
    settings=Settings(tfl_app_key='secret-tfl',ors_api_key='secret-ors',_env_file=None)
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TransportPlanner(settings,client,OrsGateway(settings,client)).directions(RouteRequest(**REQUEST,travel_mode='transit'))
    return asyncio.run(run())

def transport_handler(req):
    if '/Journey/' in req.url.path:
        assert req.url.params['accessibilityPreference']=='stepFreeToVehicle'
        assert req.url.params['journeyPreference']=='leastwalking'
        return httpx.Response(200,json=JOURNEY)
    if req.url.path.endswith('/Disruption'): return httpx.Response(200,json=[])
    return httpx.Response(200,json={'additionalProperties':[{'key':'AccessViaLift','value':'Yes'}]})

def test_transit_keeps_segments_and_never_uses_rail_distance_as_metres():
    result=run_transit(transport_handler)
    route=result['routes'][0]
    assert route['geometry']['coordinates'][0][0]==[-0.1281,51.508]
    assert route['distance_m'] is None
    assert route['last_mile_m']==300
    assert route['walking_distance_m']==500
    assert route['legs'][1]['arrival']=='Station B'
    assert route['station_checks'][0]['checked'] is True
    assert 'secret-tfl' not in json.dumps(result)

def test_faulty_lift_excludes_journey_even_if_planner_returned_it():
    def handler(req):
        if req.url.path=='/StopPoint/B/Disruption':
            return httpx.Response(200,json=[{'description':'Step free access is not available due to faulty lifts.'}])
        return transport_handler(req)
    with pytest.raises(ProviderError) as error: run_transit(handler)
    assert error.value.code=='no_accessible_journey'

def test_failed_station_check_is_unknown_not_passed():
    def handler(req):
        if req.url.path.endswith('/Disruption'): return httpx.Response(503)
        return transport_handler(req)
    result=run_transit(handler)
    assert result['routes'][0]['station_checks'][0]['checked'] is False
    assert result['dynamic_data_checked'] is False

def test_parent_hub_facilities_keep_their_source_scope():
    def handler(req):
        if req.url.path == '/StopPoint/A':
            return httpx.Response(200, json={'id': 'HUB', 'commonName': 'Parent station',
                'additionalProperties': [{'key': 'Lifts', 'value': '1'}]})
        return transport_handler(req)
    facility = run_transit(handler)['routes'][0]['station_checks'][0]['facilities'][0]
    assert 'Parent station' in facility
    assert '静态记录' in facility

def test_malformed_tfl_geometry_fails_without_invented_line():
    def handler(req):
        if '/Journey/' in req.url.path:
            data=deepcopy(JOURNEY); data['journeys'][0]['legs'][1]['path']['lineString']='garbage'
            return httpx.Response(200,json=data)
        return transport_handler(req)
    with pytest.raises(ProviderError): run_transit(handler)

@pytest.mark.parametrize('message,expected', [('我想坐公交去大英博物馆','transit'), ('从A到B，打车','taxi'), ('从A到B，步行','walking'), ('我要轮椅路线','wheelchair'), ('不要打车','wheelchair')])
def test_chat_keeps_travel_mode(message, expected):
    from london_nav.dialogue import DialogueService, ChatRequest
    async def run():
        async with httpx.AsyncClient() as client:
            return await DialogueService(Settings(_env_file=None),client).respond(ChatRequest(message=message))
    result=asyncio.run(run())
    assert result['draft']['travel_mode']==expected

@pytest.mark.parametrize('description',['The lift is out of order.','Step-free access is not possible.','There is no step free access.'])
def test_other_explicit_access_failures_are_excluded(description):
    def handler(req):
        if req.url.path=='/StopPoint/B/Disruption': return httpx.Response(200,json=[{'description':description}])
        return transport_handler(req)
    with pytest.raises(ProviderError): run_transit(handler)

@pytest.mark.parametrize('bad',[None,{},[]])
def test_invalid_disruption_entries_cannot_pass_check(bad):
    def handler(req):
        if req.url.path.endswith('/Disruption'): return httpx.Response(200,json=[bad])
        return transport_handler(req)
    result=run_transit(handler)
    assert not result['routes'][0]['station_checks_complete']

def test_missing_walk_distance_is_not_zero():
    def handler(req):
        if '/Journey/' in req.url.path:
            data=deepcopy(JOURNEY); del data['journeys'][0]['legs'][0]['distance']
            return httpx.Response(200,json=data)
        return transport_handler(req)
    with pytest.raises(ProviderError): run_transit(handler)

@pytest.mark.parametrize('message',['不要走路，我要轮椅模式','不要坐公交，我要轮椅模式','不想打车，改成轮椅模式'])
def test_negated_mode_does_not_override_explicit_wheelchair(message):
    from london_nav.dialogue import DialogueService, ChatRequest
    async def run():
        async with httpx.AsyncClient() as c: return await DialogueService(Settings(_env_file=None),c).respond(ChatRequest(message=message))
    assert asyncio.run(run())['draft']['travel_mode']=='wheelchair'

def test_no_reported_lift_problems_is_not_an_outage():
    def handler(req):
        if req.url.path.endswith('/Disruption'): return httpx.Response(200,json=[{'description':'There are no reported lift problems.'}])
        return transport_handler(req)
    assert run_transit(handler)['routes']

def test_bus_individual_stop_id_checked_when_naptan_missing():
    visited=[]
    def handler(req):
        visited.append(req.url.path)
        if '/Journey/' in req.url.path:
            data=deepcopy(JOURNEY)
            point=data['journeys'][0]['legs'][1]['arrivalPoint']
            point['individualStopId']=point.pop('naptanId')
            data['journeys'][0]['legs'][2]['departurePoint']=deepcopy(point)
            return httpx.Response(200,json=data)
        return transport_handler(req)
    result=run_transit(handler)
    assert '/StopPoint/B/Disruption' in visited
    assert len(result['routes'][0]['station_checks'])==2

def test_bus_stop_closure_excludes_journey():
    def handler(req):
        if req.url.path.endswith('/B/Disruption'): return httpx.Response(200,json=[{'type':'Closure','description':'Bus Stop Closed'}])
        return transport_handler(req)
    with pytest.raises(ProviderError): run_transit(handler)

def test_mixed_malformed_notice_does_not_erase_valid_fault():
    def handler(req):
        if req.url.path.endswith('/B/Disruption'): return httpx.Response(200,json=[{'description':'The lift is out of order.'},None])
        return transport_handler(req)
    with pytest.raises(ProviderError): run_transit(handler)

@pytest.mark.parametrize('message',['我不能步行，请用轮椅模式','不想再走路了，请用轮椅模式'])
def test_explicit_wheelchair_mode_overrides_incidental_mode(message):
    from london_nav.dialogue import DialogueService,ChatRequest
    async def run():
        async with httpx.AsyncClient() as c: return await DialogueService(Settings(_env_file=None),c).respond(ChatRequest(message=message))
    assert asyncio.run(run())['draft']['travel_mode']=='wheelchair'


def test_bus_group_id_does_not_replace_individual_stop_evidence():
    def handler(req):
        if '/Journey/' in req.url.path:
            data=deepcopy(JOURNEY)
            for leg in data['journeys'][0]['legs']:
                for name in ('departurePoint', 'arrivalPoint'):
                    point=leg[name]
                    if point.get('naptanId')=='A':
                        point.update(naptanId='490G000402',individualStopId='490000254J',stopLetter='J')
            return httpx.Response(200,json=data)
        if req.url.path=='/StopPoint/490G000402/Disruption':
            return httpx.Response(200,json=[{'description':'Other stop closed', 'type':'Closure'}])
        return transport_handler(req)
    result=run_transit(handler)
    ids=[s['id'] for s in result['routes'][0]['station_checks']]
    assert '490000254J' in ids and '490G000402' not in ids


def test_transit_uses_confirmed_tfl_station_id_instead_of_unconnected_centroid():
    from london_nav.transport import TransportPlanner
    request = RouteRequest(**{**REQUEST, 'travel_mode':'transit', 'origin':{
        'id':'tfl:940GZZLUWLO','label':'Waterloo Underground Station','lat':51.504269,'lon':-0.113356,'source':'tfl'}})
    def handler(req):
        if '/Journey/' in req.url.path:
            assert req.url.path == '/Journey/JourneyResults/940GZZLUWLO/to/51.5194,-0.1269'
            assert req.url.params['accessibilityPreference'] == 'stepFreeToVehicle'
        return transport_handler(req)
    async def run():
        settings=Settings(tfl_app_key='test-tfl',_env_file=None)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TransportPlanner(settings,client,OrsGateway(settings,client)).directions(request)
    assert asyncio.run(run())['routes']


def test_tfl_station_search_normalizes_suffix_and_returns_explicit_station_candidates():
    from london_nav.transport import TransportPlanner
    def handler(req):
        if req.url.path == '/StopPoint/HUBWAT':
            return httpx.Response(200,json={'children':[{'id':'940GZZLUWLO','commonName':'Waterloo Underground Station','lat':51.503299,'lon':-0.11478,'stopType':'NaptanMetroStation'},{'id':'490G000275','commonName':'Bus cluster','lat':51.5,'lon':-0.1,'stopType':'NaptanOnstreetBusCoachStopCluster'}]})
        assert req.url.path == '/StopPoint/Search'
        assert req.url.params['query'] == 'Waterloo'
        return httpx.Response(200,json={'matches':[
            {'id':'HUBWAT','name':'Waterloo','lat':51.504269,'lon':-0.113356},
            {'id':'outside','name':'Outside','lat':55,'lon':-1},
            {'id':'../../bad','name':'Bad','lat':51.5,'lon':-0.1}]})
    async def run():
        settings=Settings(tfl_app_key='test-tfl',_env_file=None)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TransportPlanner(settings,client,OrsGateway(settings,client)).search_stations('Waterloo Station London')
    places=asyncio.run(run())
    assert len(places)==1
    assert places[0].id=='tfl:940GZZLUWLO'
    assert places[0].source=='tfl'
    assert places[0].lat==51.503299


def test_transit_place_search_keeps_stations_when_ors_is_unavailable():
    from fastapi.testclient import TestClient
    from london_nav.app import create_app
    from london_nav.transport import TransportPlanner
    def handler(req):
        if req.url.host=='api.openrouteservice.org': return httpx.Response(503)
        return httpx.Response(200,json={'matches':[{'id':'940GZZLUWLO','name':'Waterloo Underground Station','lat':51.503299,'lon':-0.11478}]})
    settings=Settings(tfl_app_key='test-tfl',ors_api_key='test-ors',_env_file=None)
    client=httpx.AsyncClient(transport=httpx.MockTransport(handler));ors=OrsGateway(settings,client)
    with TestClient(create_app(settings,gateway=ors,transport=TransportPlanner(settings,client,ors))) as app:
        result=app.get('/api/places',params={'q':'Waterloo Station','travel_mode':'transit'})
        assert result.status_code==200
        assert result.json()['places'][0]['id']=='tfl:940GZZLUWLO'
        assert result.json()['requires_selection'] is True


def test_tfl_place_rejects_path_characters_and_missing_prefix():
    from pydantic import ValidationError
    from london_nav.schemas import Place
    for value in ['tfl:../bad','HUBWAT','tfl:','tfl:HUBWAT']:
        with pytest.raises(ValidationError):
            Place(id=value,label='Station',lat=51.5,lon=-0.1,source='tfl')


def test_failed_hub_lookup_does_not_offer_ambiguous_hub_as_a_station():
    from london_nav.transport import TransportPlanner
    def handler(req):
        if req.url.path=='/StopPoint/Search':
            return httpx.Response(200,json={'matches':[{'id':'HUBWAT','name':'Waterloo','lat':51.504269,'lon':-0.113356}]})
        return httpx.Response(503)
    async def run():
        settings=Settings(tfl_app_key='test-tfl',_env_file=None)
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await TransportPlanner(settings,client,OrsGateway(settings,client)).search_stations('Waterloo')
    with pytest.raises(ProviderError): asyncio.run(run())


def test_missing_accessible_journey_never_retries_without_accessibility_requirement():
    calls=[]
    def handler(req):
        calls.append(req)
        return httpx.Response(404,json={'message':'No journey found for your inputs.'})
    with pytest.raises(ProviderError) as error: run_transit(handler)
    assert error.value.code=='no_accessible_journey'
    assert len(calls)==1
    assert calls[0].url.params['accessibilityPreference']=='stepFreeToVehicle'
