from .localization import t, LanguageMiddleware, translations, canonical_data
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import asyncio
import json
import logging
import math
from pathlib import Path

import httpx
from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import Settings
from .dialogue import ChatRequest, DialogueService, CoachState
from .ors import OrsGateway, ProviderError
from .schemas import RouteRequest, TravelMode
from .transport import TransportPlanner
from .multimodal import compare_modes, transit_elapsed
from .journey_analysis import ContextStore, summarize, compare, parse_analysis
from .sns import VerificationError
from .deployment import protect_beta, RequestSizeLimit, MAX_REQUEST_BYTES
from .storage import make_store
from .compression import NegotiatedGZipMiddleware
from .street_manager import StreetManager
from .roadworks import Roadworks, coverage_note

STATIC = Path(__file__).parent / "static"


def create_app(settings: Settings | None = None, gateway: OrsGateway | None = None, dialogue: DialogueService | None = None, transport: TransportPlanner | None = None, street_client: httpx.AsyncClient | None = None):
    settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(app):
        app.state.gateway = gateway or OrsGateway(settings, httpx.AsyncClient())
        app.state.dialogue = dialogue or DialogueService(settings, httpx.AsyncClient())
        app.state.transport = transport or TransportPlanner(settings, httpx.AsyncClient(), app.state.gateway)
        app.state.store = None
        app.state.street_client = street_client or httpx.AsyncClient(trust_env=False)
        try:
            try:
                app.state.store = make_store(settings) if settings.street_manager_enabled or settings.app_environment == 'beta' else None
                if app.state.store:
                    key = ('meta', 'installation')
                    async with asyncio.timeout(15):
                        await app.state.store.transact([key], lambda before: (True, {} if before[key] else {
                            key: {'created_at': datetime.now(timezone.utc).isoformat()}}))
                app.state.street_manager = StreetManager(app.state.store, app.state.street_client, settings.street_manager_topics) if settings.street_manager_enabled else None
                app.state.roadworks = Roadworks(app.state.store) if settings.street_manager_enabled else None
            except Exception as exc:
                raise RuntimeError('Data store initialization failed: ' + type(exc).__name__) from None
            yield
        finally:
            await app.state.gateway.client.aclose()
            await app.state.dialogue.client.aclose()
            await app.state.transport.client.aclose()
            await app.state.street_client.aclose()
            if app.state.store:
                await app.state.store.close()

    app = FastAPI(title="London Access", lifespan=lifespan, docs_url=None, redoc_url=None)

    app.state.contexts = ContextStore()
    app.add_middleware(NegotiatedGZipMiddleware, minimum_size=1000, compresslevel=5)

    @app.middleware("http")
    async def local_security(request: Request, call_next):
        denied = await protect_beta(request, settings)
        if denied is not None:
            return denied
        origin = request.headers.get("origin")
        if request.url.path != '/api/street-manager/notifications' and request.method == "POST" and origin and origin != (settings.public_base_url or str(request.base_url)).rstrip("/"):
            return JSONResponse({"error": {"code": "origin_rejected", "message": t('请从本网站发起请求。')}}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers['X-Frame-Options'] = 'DENY'
        if request.url.path.startswith("/api/") or settings.app_environment == 'beta':
            response.headers["Cache-Control"] = "no-store"
        return response

    app.add_middleware(RequestSizeLimit)
    app.add_middleware(LanguageMiddleware)

    @app.exception_handler(ProviderError)
    async def provider_error(request, exc):
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        if request.url.path == "/api/chat":
            return JSONResponse({"error": {"code": "invalid_request", "message": t('请输入 1–1000 个字符的出行需求。')}}, status_code=422)
        return JSONResponse({"error": {"code": "invalid_request", "message": t('请确认起终点位于伦敦查询范围、位置不同，且通行条件有效。')}}, status_code=422)

    @app.get("/health")
    async def health():
        return {"status": "ok", "phase": 1}

    @app.post('/api/street-manager/notifications')
    async def street_notifications(request: Request):
        service = request.app.state.street_manager
        if service is None:
            return JSONResponse({'error': {'code': 'street_manager_disabled', 'message': t('数据接收尚未启用。')}}, status_code=503)
        try:
            async with asyncio.timeout(15):
                raw = bytearray()
                async for chunk in request.stream():
                    raw.extend(chunk)
                    if len(raw) > MAX_REQUEST_BYTES:
                        return JSONResponse({'error': {'code': 'body_too_large', 'message': t('请求过大。')}}, status_code=413)
                envelope = json.loads(raw)
                return await service.receive(envelope)
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError):
            return JSONResponse({'error': {'code': 'invalid_json', 'message': t('无效的通知格式。')}}, status_code=400)
        except VerificationError:
            return JSONResponse({'error': {'code': 'invalid_notification', 'message': t('通知验证失败。')}}, status_code=403)
        except Exception as exc:
            # Exception values can include signed URLs and tokens; log only the class.
            logging.getLogger(__name__).warning('street_manager_retryable_failure: %s', type(exc).__name__)
            return JSONResponse({'error': {'code': 'receiver_unavailable', 'message': t('暂时无法保存通知，请重试。')}}, status_code=503, headers={'Retry-After': '10'})

    @app.get('/api/street-manager/status')
    async def street_status(request: Request):
        if request.app.state.street_manager is None:
            return {'enabled': False, 'route_matching_enabled': False}
        try:
            async with asyncio.timeout(10):
                return await request.app.state.street_manager.status()
        except Exception:
            return JSONResponse({'error': {'code': 'storage_unavailable', 'message': t('暂时无法读取接收状态。')}}, status_code=503)

    @app.get("/api/status")
    async def status():
        return {"phase": 1, "ors_configured": settings.ors_configured, "tfl_configured": settings.tfl_configured,
                "dynamic_data_checked": False, "street_manager_enabled": settings.street_manager_enabled, "chat_available": True,
                "chat_models": settings.chat_models, "default_chat_model": settings.default_chat_model,
                "chat_provider": settings.chat_provider if settings.chat_model_configured else None,
                "chat_mode": "model" if settings.chat_model_configured else "local"}

    @app.get('/api/roadworks')
    async def roadworks(request: Request, bbox: str | None = Query(default=None, max_length=160)):
        bounds = None
        if bbox is not None:
            try:
                bounds = [float(x) for x in bbox.split(',')]
                west, south, east, north = bounds
                if not all(math.isfinite(x) for x in bounds) or not (-180 <= west < east <= 180 and -90 <= south < north <= 90):
                    raise ValueError
            except ValueError:
                return JSONResponse({'error': {'code':'invalid_bounds', 'message':t('地图范围无效。')}}, status_code=422)
        service = request.app.state.roadworks
        result = await service.map_data(bounds) if service else {'type':'FeatureCollection','features':[],
                  'status':'disabled','total':0,'truncated':False,'note':coverage_note('disabled')}
        return {**result, 'translations':dict(translations.get())}

    @app.post("/api/chat")
    async def chat(body: ChatRequest, request: Request):
        selected = body.model_id or settings.default_chat_model
        if selected not in {item['id'] for item in settings.chat_models}:
            return JSONResponse({"error": {"code": "model_unavailable", "message": t('此模型尚未配置，请选择其他模型。')}}, status_code=400)
        service = request.app.state.dialogue
        if body.model_id is not None:
            service = DialogueService(settings.for_chat_model(selected), service.client)
        context = request.app.state.contexts.get(body.route_context_id)
        if context:
            translations.get().update(context.get('translations', {}))
        if body.route_context_id:
            body = body.model_copy(update={'route_count': len(context['routes']) if context else 0})
        result = await service.respond(body, route_context=context)
        intent = parse_analysis(body.message, body.preferences)
        memory = body.coach_state.model_copy(deep=True)
        if intent and intent.action in ('preferences', 'select'):
            if intent.reset:
                memory = CoachState()
            elif intent.priority is not None:
                memory.priority = intent.priority
                memory.pending_question = None
        result.setdefault('coach_state', memory.model_dump())
        if intent and intent.reset:
            result['coach_state'] = CoachState().model_dump()
        if result.get('action') != 'decision':
            memory = CoachState.model_validate(result['coach_state'])
            preferences = result.get('preferences') or body.preferences.model_dump()
            if preferences['priority'] != body.preferences.priority:
                memory.priority = preferences['priority']
                memory.pending_question = None
            if preferences['max_walking_m'] is not None and memory.pending_question == 'maximum_distance':
                memory.pending_question = None
            draft = result.get('draft', {})
            if memory.pending_question in ('origin', 'destination') and draft.get(memory.pending_question + '_query'):
                memory.pending_question = None
            if memory.pending_question == 'endpoints' and draft.get('origin_query') and draft.get('destination_query'):
                memory.pending_question = None
            result['coach_state'] = memory.model_dump()
        result['selected_model'] = selected
        result['context_expired'] = bool(body.route_context_id and context is None)
        result['translations'] = dict(translations.get())
        return result

    @app.get("/api/places")
    async def places(request: Request, q: str = Query(min_length=2, max_length=200), travel_mode: TravelMode = 'wheelchair'):
        warnings = []
        if travel_mode == 'transit' and settings.tfl_configured:
            stations, mapped = await asyncio.gather(
                request.app.state.transport.search_stations(q.strip()),
                request.app.state.gateway.geocode(q.strip()), return_exceptions=True)
            if isinstance(stations, Exception) and isinstance(mapped, Exception):
                raise stations
            if isinstance(stations, Exception):
                stations = []
                warnings.append(t('车站搜索暂不可用，以下为地图地点。'))
            if isinstance(mapped, Exception):
                mapped = []
                warnings.append(t('地图地点搜索暂不可用，以下为 TfL 车站。'))
            results = stations + mapped
        else:
            results = await request.app.state.gateway.geocode(q.strip())
        return {"places": [p.model_dump() for p in results], "requires_selection": True, "warnings": warnings, "translations": dict(translations.get())}

    @app.post("/api/routes/compare")
    async def multimodal(body: RouteRequest, request: Request):
        result = await compare_modes(request.app.state.transport, body)
        return await route_context(result, body, request)

    async def route_context(result, body, request):
        if request.app.state.roadworks:
            for route in result['routes']:
                if route.get('travel_mode') == 'taxi':
                    route['access_points'] = [{'type':'Point','coordinates':[place.lon,place.lat]} for place in (body.origin,body.destination)]
            await request.app.state.roadworks.assess(result['routes'])
            result['roadworks_checked'] = all(r['roadworks']['status'] in ('ok', 'partial') for r in result['routes'])
            # Replace superseded provider scope copy, retaining other measurement limitations.
            for owner in [result, *result['routes']]:
                owner['limitations'] = [note for note in owner.get('limitations', []) if not any(
                    phrase in canonical_data(note) for phrase in ('尚未检查实时施工', '未核验实时施工', '尚未接入 Street Manager'))]
            result['limitations'].append(t('实时人流、路面宽度和无障碍入口仍需确认。'))
        facts = summarize(canonical_data(result['routes']))
        result['analysis'] = compare(facts, body.preferences)
        result['context_id'] = request.app.state.contexts.put(facts, result['analysis']['recommended_index'], result['queried_at'])
        request.app.state.contexts.get(result['context_id'])['translations'] = dict(translations.get())
        result['translations'] = dict(translations.get())
        result['context_expires_at'] = request.app.state.contexts.get(result['context_id'])['expires_at']
        return result

    @app.post("/api/routes")
    async def routes(body: RouteRequest, request: Request):
        started = datetime.now(timezone.utc)
        result = await request.app.state.transport.directions(body)
        if body.travel_mode == 'transit':
            for route in result['routes']:
                route['comparison_duration_s'] = transit_elapsed(route.get('departure_time'), route.get('duration_s'), started)
                route['time_basis'] = t('含出发前等待的估算') if route['comparison_duration_s'] is not None else t('行程时间；出发等待待确认')
        return await route_context(result, body, request)

    @app.get("/")
    async def home():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC, check_dir=False), name="static")
    return app


app = create_app()
