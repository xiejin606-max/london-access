"""Product acceptance: usable actions, trustworthy facts and recovery."""
from test_dialogue import chat_app
from test_routes import application, REQUEST


def test_actual_disruptions_take_priority_over_static_facilities():
    from london_nav.journey_analysis import summarize
    result = summarize([{'disruptions': ['Bus diverted'], 'station_checks': [
        {'name': 'A', 'facilities': ['static facility'] * 20, 'disruptions': ['Entrance maintenance']}]}])[0]
    assert any('Bus diverted' in note for note in result['notices'])
    assert any('Entrance maintenance' in note for note in result['notices'])
    assert len(result['notices']) <= 12


def test_soft_transfer_preference_is_not_a_zero_transfer_limit():
    with chat_app() as app:
        result = app.post('/api/chat', json={'message': '我不想换乘太多', 'draft': {'travel_mode': 'transit'}}).json()
        assert result['preferences']['priority'] == 'fewest_transfers'
        assert result['preferences']['max_transfers'] is None


def test_cancelling_inactive_priority_preserves_active_priority_and_limits():
    with chat_app() as app:
        result = app.post('/api/chat', json={'message': '取消少换乘优先', 'preferences': {'priority': 'least_walking', 'max_walking_m': 500}}).json()
        assert result['preferences']['priority'] == 'least_walking'
        assert result['preferences']['max_walking_m'] == 500


def test_explicit_no_transfers_remains_hard_limit():
    with chat_app() as app:
        result = app.post('/api/chat', json={'message': '不要换乘'}).json()
        assert result['preferences']['max_transfers'] == 0


def current_context(app):
    from london_nav.journey_analysis import summarize
    routes = [
        {'travel_mode': 'transit', 'duration_s': 1200, 'walking_distance_m': 200, 'transfers': 0, 'last_mile_m': 100,
         'applied_constraints': {'step_free_to_vehicle': True}, 'station_checks_complete': True,
         'legs': [{'title': '步行到 Alpha', 'mode': 'walking', 'departure': 'Start', 'arrival': 'Alpha', 'distance_m': 100},
                  {'title': '乘公交 10', 'mode': 'bus', 'departure': 'Alpha', 'arrival': 'Beta', 'departure_time': '2026-10-15T20:00:00Z'}],
         'station_checks': [{'name': 'Beta', 'checked': True, 'facilities': ['须使用指定入口：有'], 'disruptions': ['Entrance A maintenance']}],
         'geometry': {'coordinates': [[1, 2]]}},
        {'travel_mode': 'transit', 'duration_s': 1800, 'walking_distance_m': 300, 'transfers': 1,
         'applied_constraints': {'step_free_to_vehicle': True}, 'station_checks_complete': False,
         'legs': [{'title': '乘公交 25', 'mode': 'bus', 'departure': 'Gamma', 'arrival': 'Delta'}],
         'station_checks': [{'name': 'Delta', 'checked': False, 'facilities': [], 'disruptions': ['Lift maintenance notice']}]},
    ]
    return app.app.state.contexts.put(summarize(routes))


def test_specific_itinerary_uses_requested_route_without_selecting_it():
    with chat_app() as app:
        context = current_context(app)
        answer = app.post('/api/chat', json={'message': '第二个方案怎么走', 'route_context_id': context, 'selected_index': 0}).json()
        assert answer['action'] == 'information'
        assert '公交 25' in answer['reply'] and 'Gamma' in answer['reply']
        assert '公交 10' not in answer['reply']
        assert answer['route_index'] is None


def test_risk_answer_contains_real_announcements_and_unknowns():
    with chat_app() as app:
        context = current_context(app)
        answer = app.post('/api/chat', json={'message': '方案2有什么风险', 'route_context_id': context, 'selected_index': 0}).json()
        assert answer['action'] == 'information'
        assert 'Lift maintenance notice' in answer['reply']
        assert '待确认' in answer['reply']
        assert answer['route_index'] is None


def test_unavailable_number_never_falls_back_to_another_itinerary():
    with chat_app() as app:
        context = current_context(app)
        answer = app.post('/api/chat', json={'message': '第九个方案怎么走', 'route_context_id': context, 'selected_index': 0}).json()
        assert '没有' in answer['reply']
        assert '公交 10' not in answer['reply']


def test_preferences_and_capability_answers_preserve_draft():
    with chat_app() as app:
        draft = {'origin_query': 'Waterloo', 'destination_query': 'Museum', 'travel_mode': 'transit'}
        answer = app.post('/api/chat', json={'message': '我的偏好是什么', 'draft': draft, 'preferences': {'priority': 'least_walking', 'max_walking_m': 500, 'max_transfers': 0}}).json()
        assert '500' in answer['reply'] and '0 次' in answer['reply'] and '少走路' in answer['reply']
        assert answer['draft']['travel_mode'] == 'transit'
        answer = app.post('/api/chat', json={'message': '你能做什么', 'draft': draft}).json()
        assert answer['action'] == 'information'
        assert '方案' in answer['reply'] and '刷新' in answer['reply']


def test_crowding_question_does_not_change_mode_or_invent_comparison():
    with chat_app() as app:
        answer = app.post('/api/chat', json={'message': '哪条公交路线人少', 'draft': {'travel_mode': 'wheelchair'}}).json()
        assert answer['action'] == 'information'
        assert answer['draft']['travel_mode'] == 'wheelchair'
        assert '人流' in answer['reply'] and '无法' in answer['reply']
        assert answer['route_index'] is None


def test_refresh_requests_requery_but_preserves_trip_and_preferences():
    with chat_app() as app:
        draft = {'origin_query': 'Waterloo', 'destination_query': 'Museum', 'travel_mode': 'transit'}
        result = app.post('/api/chat', json={'message': '出发前再查一下电梯', 'draft': draft, 'preferences': {'max_walking_m': 500}}).json()
        assert result['action'] == 'refresh'
        assert result['draft']['origin_query'] == 'Waterloo'
        assert result['draft']['travel_mode'] == 'transit'
        assert result['preferences']['max_walking_m'] == 500


def test_refresh_does_not_plan_without_both_endpoint_queries():
    with chat_app() as app:
        result = app.post('/api/chat', json={'message': '重新规划路线', 'draft': {'origin_query': 'Waterloo'}}).json()
        assert result['action'] == 'information'
        assert '终点' in result['reply'] or '目的地' in result['reply']


def test_negated_refresh_never_triggers_route_call():
    with chat_app() as app:
        result = app.post('/api/chat', json={'message': '不要重新查询路线'}).json()
        assert result['action'] == 'information'
        assert result['next_action'] is None


def test_route_response_exposes_expiry_and_query_timestamp_for_recovery():
    from datetime import datetime, timezone
    with application() as app:
        result = app.post('/api/routes', json=REQUEST).json()
        expires = datetime.fromisoformat(result['context_expires_at'])
        assert 895 <= (expires - datetime.now(timezone.utc)).total_seconds() <= 901
        context = app.app.state.contexts.get(result['context_id'])
        assert context['queried_at'] == result['queried_at']
        app.app.state.contexts.items.clear()
        reply = app.post('/api/chat', json={'message': '当前行程怎么走', 'route_context_id': result['context_id']}).json()
        assert reply['next_action'] == 'refresh'
        assert reply['route_index'] is None


def test_summary_is_bounded_and_never_contains_geometry():
    from london_nav.journey_analysis import summarize
    result = summarize([{'travel_mode': 'taxi', 'legs': [{'title': 'x'*2000}]*100, 'geometry': 'secret-geometry',
                         'station_checks': [{'name': 'Station', 'facilities': ['facility']*20, 'disruptions': ['note']*20}]*20}])[0]
    assert len(result['legs']) == 20 and len(result['legs'][0]['title']) == 500
    assert len(result['notices']) == 12
    assert 'geometry' not in result


def test_model_can_route_unfamiliar_phrase_to_grounded_itinerary_tool():
    import httpx
    from test_dialogue import INTENT, model_response
    intent = {**INTENT, 'origin_query': None, 'destination_query': None, 'travel_mode': None,
              'assistant_task': {'kind': 'itinerary', 'route_number': 2, 'topic': None}}
    with chat_app(lambda r: httpx.Response(200, json=model_response(intent)), configured=True) as app:
        context = current_context(app)
        result = app.post('/api/chat', json={'message': '给我捋一下第二种安排的顺序', 'route_context_id': context}).json()
        assert result['mode'] == 'model'
        assert result['action'] == 'information'
        assert '公交 25' in result['reply']


def test_editor_preferences_are_validated_and_compared_without_changing_mode():
    with chat_app() as app:
        context = current_context(app)
        result = app.post('/api/chat', json={'message': '应用这些出行偏好', 'route_context_id': context, 'draft': {'travel_mode': 'transit'},
            'preferences': {'priority': 'fewest_transfers', 'max_walking_m': 500, 'max_transfers': 0}}).json()
        assert result['action'] == 'advice'
        assert result['preferences']['max_transfers'] == 0
        assert result['draft']['travel_mode'] == 'transit'
        invalid = app.post('/api/chat', json={'message': '应用这些出行偏好', 'preferences': {'max_walking_m': -1}})
        assert invalid.status_code == 422


def test_missing_context_is_marked_expired_for_ui_even_for_information():
    with chat_app() as app:
        result = app.post('/api/chat', json={'message': '我的偏好是什么', 'route_context_id': 'expired-context'}).json()
        assert result['context_expired'] is True


def test_combined_preference_changes_apply_before_refresh():
    import httpx
    from test_dialogue import INTENT, model_response
    for configured in (False, True):
        with chat_app(lambda r: httpx.Response(200, json=model_response(INTENT)), configured=configured) as app:
            result = app.post('/api/chat', json={'message': '少走路优先，重新查询路线', 'draft': {'origin_query': 'Waterloo', 'destination_query': 'Museum'}, 'preferences': {'priority': 'fastest', 'max_walking_m': 800}}).json()
            assert result['action'] == 'refresh'
            assert result['preferences']['priority'] == 'least_walking'
            assert result['preferences']['max_walking_m'] == 800
            result = app.post('/api/chat', json={'message': '把我的偏好调整为少换乘优先', 'preferences': {'priority': 'fastest'}}).json()
            assert result['preferences']['priority'] == 'fewest_transfers'


def test_refresh_negation_is_associated_with_refresh_not_other_constraints():
    with chat_app() as app:
        draft = {'origin_query': 'Waterloo', 'destination_query': 'Museum', 'travel_mode': 'transit'}
        for text in ('不需要重新查询路线', '不想重新规划路线'):
            assert app.post('/api/chat', json={'message': text, 'draft': draft}).json()['action'] == 'information'
        result = app.post('/api/chat', json={'message': '不要换乘，重新查询路线', 'draft': draft}).json()
        assert result['action'] == 'refresh'
        assert result['preferences']['max_transfers'] == 0


def test_out_of_range_full_number_is_never_truncated():
    with chat_app() as app:
        context = current_context(app)
        for text in ('第11个方案怎么走', '第二十个方案怎么走', '方案0怎么走', '方案100怎么走'):
            result = app.post('/api/chat', json={'message': text, 'route_context_id': context, 'selected_index': 0}).json()
            assert result['action'] == 'information'
            assert '没有这个编号' in result['reply']
            assert '公交 10' not in result['reply'] and '公交 25' not in result['reply']


def test_negated_reset_and_compound_cancellation_preserve_intent():
    with chat_app() as app:
        preferences = {'priority': 'fewest_transfers', 'max_walking_m': 800, 'max_transfers': 1}
        answer = app.post('/api/chat', json={'message': '不要重置偏好', 'preferences': preferences}).json()
        assert all(answer['preferences'][k] == v for k, v in preferences.items())
        answer = app.post('/api/chat', json={'message': '取消少换乘优先，接驳最多500米', 'preferences': preferences}).json()
        assert answer['preferences']['priority'] == 'balanced'
        assert answer['preferences']['max_walking_m'] == 500
        assert answer['preferences']['max_transfers'] == 1
