"""Grounded comparisons, cumulative preferences and stale result boundaries."""
from test_dialogue import chat_app
from test_routes import application, REQUEST


def test_preferences_accumulate_and_clear_individually_without_changing_mode():
    with chat_app() as app:
        draft = {'travel_mode': 'transit', 'origin_query': 'Waterloo', 'destination_query': 'Museum'}
        first = app.post('/api/chat', json={'message': '优先少换乘', 'draft': draft}).json()
        assert first['action'] == 'advice'
        assert first['preferences']['priority'] == 'fewest_transfers'
        second = app.post('/api/chat', json={'message': '接驳最多500米', 'draft': draft, 'preferences': first['preferences']}).json()
        assert second['preferences']['max_walking_m'] == 500
        assert second['preferences']['priority'] == 'fewest_transfers'
        assert second['draft']['travel_mode'] == 'transit'
        third = app.post('/api/chat', json={'message': '取消接驳距离限制', 'draft': draft, 'preferences': second['preferences']}).json()
        assert third['preferences']['max_walking_m'] is None
        assert third['preferences']['priority'] == 'fewest_transfers'


def test_routes_issue_context_and_analysis_uses_actual_distance():
    with application() as app:
        result = app.post('/api/routes', json=REQUEST).json()
        assert result.get('context_id')
        answer = app.post('/api/chat', json={'message': '为什么推荐这条路线', 'route_context_id': result['context_id'], 'selected_index': 0}).json()
        assert answer['action'] == 'advice'
        assert '1560' in answer['reply'] and '28 分钟' in answer['reply']
        assert answer['analysis']['recommended_index'] == 0
        assert answer['route_index'] is None


def test_unknown_context_does_not_invent_comparison_or_select():
    with chat_app() as app:
        answer = app.post('/api/chat', json={'message': '帮我选换乘最少的', 'route_context_id': 'no-longer-valid', 'route_count': 3}).json()
        assert answer['action'] == 'advice'
        assert answer['route_index'] is None
        assert answer['analysis']['recommended_index'] is None
        assert '重新查询' in answer['reply']


def test_hard_limit_does_not_silently_recommend_exceeding_route():
    with application() as app:
        result = app.post('/api/routes', json={**REQUEST, 'preferences': {'max_walking_m': 500}}).json()
        assert result['analysis']['recommended_index'] is None
        answer = app.post('/api/chat', json={'message': '哪个更适合轮椅', 'route_context_id': result['context_id'], 'preferences': {'max_walking_m': 500}}).json()
        assert answer['analysis']['recommended_index'] is None
        assert '500' in answer['reply']


def test_avoid_steps_preserves_transit_and_is_remembered():
    with chat_app() as app:
        answer = app.post('/api/chat', json={'message': '还要避开台阶', 'draft': {'travel_mode': 'transit'}, 'preferences': {'priority': 'least_walking'}}).json()
        assert answer['action'] == 'advice'
        assert answer['draft']['travel_mode'] == 'transit'
        assert answer['preferences']['priority'] == 'least_walking'
        assert answer['preferences']['avoid_steps'] is True


def test_comparison_keeps_unknown_separate_and_explains_ties():
    from london_nav.journey_analysis import compare, summarize
    from london_nav.schemas import Preferences
    routes = [
        {'travel_mode': 'transit', 'duration_s': 2400, 'walking_distance_m': 200, 'transfers': 1, 'station_checks_complete': True, 'applied_constraints': {'step_free_to_vehicle': True}},
        {'travel_mode': 'transit', 'duration_s': 1800, 'walking_distance_m': 700, 'transfers': 0, 'station_checks_complete': True, 'applied_constraints': {'step_free_to_vehicle': True}},
        {'travel_mode': 'transit', 'duration_s': 2100, 'walking_distance_m': 300, 'transfers': 0, 'station_checks_complete': True, 'applied_constraints': {'step_free_to_vehicle': True}},
    ]
    facts = summarize(routes)
    assert compare(facts, Preferences(priority='least_walking'))['recommended_index'] == 0
    fewest = compare(facts, Preferences(priority='fewest_transfers'))
    assert fewest['recommended_index'] == 2
    assert '相同' in fewest['reply']
    assert compare(facts, Preferences(priority='fastest'))['recommended_index'] == 1
    assert compare(facts, Preferences(max_walking_m=250, max_transfers=0))['recommended_index'] is None
    missing = summarize([{'travel_mode': 'transit', 'duration_s': 100, 'transfers': None, 'walking_distance_m': None}])
    assert compare(missing, Preferences(priority='least_walking'))['recommended_index'] is None
    assert compare(missing, Preferences(priority='fewest_transfers'))['recommended_index'] is None


def test_wheelchair_advice_rejects_taxi_and_blocked_routes():
    from london_nav.journey_analysis import compare, summarize
    from london_nav.schemas import Preferences
    facts = summarize([
        {'travel_mode': 'taxi', 'duration_s': 100, 'distance_m': 1000},
        {'travel_mode': 'transit', 'duration_s': 200, 'walking_distance_m': 100, 'transfers': 0, 'applied_constraints': {'step_free_to_vehicle': True}, 'station_checks': [{'blocked': True}]},
        {'travel_mode': 'wheelchair', 'duration_s': 500, 'distance_m': 400},
    ])
    assert compare(facts, Preferences(priority='wheelchair'))['recommended_index'] == 2
    assert compare(facts[:1], Preferences(max_walking_m=500))['recommended_index'] is None


def test_missing_transfer_corridor_cannot_satisfy_distance_limit():
    from london_nav.journey_analysis import compare, summarize
    from london_nav.schemas import Preferences
    facts = summarize([{'travel_mode': 'transit', 'walking_distance_m': 200, 'duration_s': 1000, 'transfers': 1,
                        'legs': [{'mode': 'bus'}, {'mode': 'tube'}]}])
    assert compare(facts, Preferences(max_walking_m=500))['recommended_index'] is None


def test_context_eviction_and_expiry_do_not_reuse_stale_facts():
    from london_nav.journey_analysis import ContextStore
    now = [0]
    store = ContextStore(capacity=1, ttl=10, clock=lambda: now[0])
    one = store.put([{'index': 0}])
    two = store.put([{'index': 1}])
    assert store.get(one) is None
    assert store.get(two)['routes'] == [{'index': 1}]
    now[0] = 10
    assert store.get(two) is None


def test_cancel_priority_does_not_enable_the_cancelled_priority():
    with chat_app() as app:
        answer = app.post('/api/chat', json={'message': '取消少换乘优先', 'preferences': {'priority': 'fewest_transfers', 'max_walking_m': 500}}).json()
        assert answer['preferences']['priority'] == 'balanced'
        assert answer['preferences']['max_walking_m'] == 500


def test_reference_to_last_recommendation_selects_same_option():
    with application() as app:
        result = app.post('/api/routes', json=REQUEST).json()
        context = result['context_id']
        answer = app.post('/api/chat', json={'message': '哪个更适合轮椅', 'route_context_id': context}).json()
        assert answer['route_index'] is None
        selected = app.post('/api/chat', json={'message': '就选你推荐的', 'route_context_id': context}).json()
        assert selected['route_index'] == 0


def test_model_receives_current_facts_but_cannot_replace_them():
    import asyncio
    import json
    import httpx
    from test_dialogue import INTENT, model_response
    from london_nav.dialogue import ChatRequest, DialogueService
    from london_nav.config import Settings
    from london_nav.journey_analysis import summarize
    def upstream(request):
        payload = json.loads(json.loads(request.content)['input'])
        assert payload['current_routes'][0]['walking_m'] == 321
        assert 'geometry' not in payload['current_routes'][0]
        return httpx.Response(200, json=model_response({**INTENT, 'origin_query': None, 'destination_query': None, 'travel_mode': None,
            'analysis': {'action': 'compare', 'priority': 'least_walking', 'max_walking_m': None, 'max_transfers': None, 'clear_walking': False, 'clear_transfers': False, 'reset': False}}))
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            service = DialogueService(Settings(_env_file=None, openai_api_key='test', llm_model='test'), client)
            context = {'routes': summarize([{'travel_mode': 'wheelchair', 'distance_m': 321, 'duration_s': 600}])}
            result = await service.respond(ChatRequest(message='我想挑个合心意的方案，你看呢'), route_context=context)
            assert result['mode'] == 'model'
            assert '321' in result['reply'] and result['analysis']['recommended_index'] == 0
    asyncio.run(run())


def test_negated_select_does_not_select_or_change_priority():
    with application() as app:
        context = app.post('/api/routes', json=REQUEST).json()['context_id']
        answer = app.post('/api/chat', json={'message': '不要帮我选最快的', 'route_context_id': context, 'preferences': {'priority': 'least_walking'}}).json()
        assert answer['route_index'] is None
        assert answer['preferences']['priority'] == 'least_walking'


def test_question_limit_applies_without_overwriting_remembered_limits():
    with application() as app:
        context = app.post('/api/routes', json=REQUEST).json()['context_id']
        answer = app.post('/api/chat', json={'message': '哪个接驳不超过500米？', 'route_context_id': context}).json()
        assert answer['analysis']['recommended_index'] is None
        assert answer['preferences']['max_walking_m'] is None


def test_combined_destination_and_mode_changes_keep_preferences():
    with chat_app() as app:
        draft = {'origin_query': 'Waterloo', 'destination_query': 'London Eye', 'travel_mode': 'wheelchair'}
        answer = app.post('/api/chat', json={'message': '改去大英博物馆，优先少换乘', 'draft': draft}).json()
        assert answer['action'] == 'update'
        assert answer['draft']['destination_query'] == '大英博物馆'
        assert answer['preferences']['priority'] == 'fewest_transfers'
        answer = app.post('/api/chat', json={'message': '改成公交，少走路', 'draft': draft}).json()
        assert answer['draft']['travel_mode'] == 'transit'
        assert answer['preferences']['priority'] == 'least_walking'


def test_accept_rechecks_new_hard_limit():
    with application() as app:
        context = app.post('/api/routes', json=REQUEST).json()['context_id']
        answer = app.post('/api/chat', json={'message': '就选你推荐的', 'route_context_id': context, 'preferences': {'max_walking_m': 500}}).json()
        assert answer['route_index'] is None
        assert answer['analysis']['recommended_index'] is None


def test_explanation_preserves_criterion_of_previous_recommendation():
    with application() as app:
        context = app.post('/api/routes', json=REQUEST).json()['context_id']
        app.post('/api/chat', json={'message': '哪个最快', 'route_context_id': context})
        answer = app.post('/api/chat', json={'message': '为什么推荐这条', 'route_context_id': context, 'selected_index': 0}).json()
        assert answer['analysis']['criterion'] == 'fastest'


def test_preference_with_missing_endpoint_is_not_a_place_or_mode_change():
    with chat_app() as app:
        for field in ('origin_query', 'destination_query'):
            draft = {field: 'Waterloo', 'travel_mode': 'transit'}
            answer = app.post('/api/chat', json={'message': '少走路', 'draft': draft}).json()
            assert answer['action'] == 'advice'
            assert answer['draft']['travel_mode'] == 'transit'
            assert answer['draft'].get('destination_query' if field == 'origin_query' else 'origin_query') is None
            assert answer['preferences']['priority'] == 'least_walking'


def test_no_shortest_walking_claim_when_all_totals_are_incomplete():
    from london_nav.journey_analysis import summarize, compare
    from london_nav.schemas import Preferences
    facts = summarize([{'travel_mode': 'transit', 'walking_distance_m': distance, 'transfers': transfers,
                        'duration_s': 1000, 'legs': [{'mode': 'bus'}, {'mode': 'tube'}]}
                       for distance, transfers in [(200, 2), (500, 1)]])
    answer = compare(facts, Preferences(priority='least_walking'))
    assert answer['recommended_index'] is None
    assert '最短' not in answer['reply']


def test_late_model_reply_cannot_overwrite_newer_recommendation():
    import asyncio
    import httpx
    from test_dialogue import INTENT, model_response
    from london_nav.dialogue import ChatRequest, DialogueService
    from london_nav.config import Settings
    from london_nav.journey_analysis import summarize
    async def run():
        started, release = asyncio.Event(), asyncio.Event()
        async def upstream(request):
            if started.is_set():
                return httpx.Response(200, json=model_response({'needs':['speed'], 'priority':'fastest', 'evidence_ids':[], 'question':None}))
            started.set()
            await release.wait()
            return httpx.Response(200, json=model_response({**INTENT, 'origin_query': None, 'destination_query': None, 'travel_mode': None,
                'analysis': {'action': 'compare', 'priority': 'fewest_transfers', 'max_walking_m': None, 'max_transfers': None, 'clear_walking': False, 'clear_transfers': False, 'reset': False}}))
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            service = DialogueService(Settings(_env_file=None, openai_api_key='test', llm_model='test'), client)
            context = {'routes': summarize([
                {'travel_mode': 'transit', 'duration_s': 2000, 'walking_distance_m': 500, 'transfers': 0},
                {'travel_mode': 'transit', 'duration_s': 1000, 'walking_distance_m': 500, 'transfers': 1}])}
            slow = asyncio.create_task(service.respond(ChatRequest(message='我不愿折腾上下车，你看呢'), route_context=context))
            await started.wait()
            newer = await service.respond(ChatRequest(message='哪个最快'), route_context=context)
            assert newer['analysis']['recommended_index'] == 1
            release.set()
            await slow
            accepted = await service.respond(ChatRequest(message='就选你推荐的'), route_context=context)
            assert accepted['route_index'] == 1
    asyncio.run(run())
