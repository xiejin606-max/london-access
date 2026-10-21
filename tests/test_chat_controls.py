import httpx
import pytest
from test_dialogue import chat_app, model_response, INTENT

DRAFT={'origin_query':'Waterloo Station','destination_query':'British Museum','travel_mode':'walking'}

@pytest.mark.parametrize('message,mode',[('改成轮椅','wheelchair'),('我要坐公共汽车','transit'),('切换成出租车','taxi'),('我还是走路吧','walking')])
def test_mode_commands_preserve_places(message,mode):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':DRAFT}).json()
        assert data['draft']=={**DRAFT,'travel_mode':mode,'less_crowded':False}
        assert data['recognized']
        assert data['action']=='update'
        assert '出行方式' in data['reply']

def test_ambiguous_ride_does_not_guess_taxi_or_transit():
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':'我想搭车','draft':DRAFT}).json()
        assert data['action']=='clarify_transport'
        assert data['draft']['travel_mode']=='walking'
        assert '公共交通' in data['reply'] and '出租车' in data['reply']

@pytest.mark.parametrize('message,index',[('选择第二个方案',1),('选方案3',2),('就第一个吧',0)])
def test_selects_only_current_numbered_route(message,index):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':DRAFT,'route_count':3}).json()
        assert data['action']=='select_route'
        assert data['route_index']==index
        assert data['draft']=={**DRAFT,'less_crowded':False}

@pytest.mark.parametrize('count',[0,1])
def test_selection_without_valid_current_result_explains_missing_option(count):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':'选第二个方案','draft':DRAFT,'route_count':count}).json()
        assert data['action']=='unavailable_route'
        assert data['route_index'] is None


def test_model_can_extract_mode_not_covered_by_literal_keyword():
    intent={**INTENT,'origin_query':None,'destination_query':None,'less_crowded':None,'travel_mode':'taxi','route_choice':None,'clarify_transport':False}
    with chat_app(lambda r:httpx.Response(200,json=model_response(intent)),configured=True) as app:
        data=app.post('/api/chat',json={'message':'帮我换成叫一辆车接送的方式','draft':DRAFT}).json()
        assert data['mode']=='model'
        assert data['draft']['travel_mode']=='taxi'
        assert data['draft']['origin_query']==DRAFT['origin_query']


def test_model_route_selection_is_bounded_to_available_routes():
    intent={**INTENT,'origin_query':None,'destination_query':None,'less_crowded':None,'travel_mode':None,'route_choice':3,'clarify_transport':False}
    with chat_app(lambda r:httpx.Response(200,json=model_response(intent)),configured=True) as app:
        data=app.post('/api/chat',json={'message':'我要最后那个','draft':DRAFT,'route_count':2}).json()
        assert data['action']=='unavailable_route'
        assert data['route_index'] is None

@pytest.mark.parametrize('message',['不要选第二个方案','不要坐公共汽车','我不能步行'])
def test_negated_control_is_not_applied(message):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':DRAFT,'route_count':3}).json()
        assert data.get('action')!='select_route'
        assert data['draft']['travel_mode']=='walking'

@pytest.mark.parametrize('message,topic',[('选择出行的按钮在哪里','travel_mode'),('轮椅按钮在哪里','travel_mode'),('怎么选第二条路线','route_choices'),('当前位置在哪里设置','current_location'),('这个网站怎么使用','planning')])
def test_help_answers_without_changing_journey(message,topic):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':DRAFT,'route_count':3}).json()
        assert data['action']=='help'
        assert data['help_topic']==topic
        assert data['draft']=={**DRAFT,'less_crowded':False}
        assert '按钮' in data['reply'] or '方案' in data['reply']

@pytest.mark.parametrize('message',['不要坐巴士','我坐轮椅','我用轮椅'])
def test_identity_or_negation_preserves_selected_mode(message):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':{**DRAFT,'travel_mode':'transit'}}).json()
        assert data['draft']['travel_mode']=='transit'
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':DRAFT}).json()
        assert data['draft']['travel_mode']=='walking'

@pytest.mark.parametrize('message',['怎么坐公交','怎么选公交','怎么切换成步行'])
def test_how_to_questions_do_not_execute_mode_change(message):
    with chat_app() as app:
        data=app.post('/api/chat',json={'message':message,'draft':DRAFT}).json()
        assert data['action']=='help'
        assert data['draft']['travel_mode']=='walking'
