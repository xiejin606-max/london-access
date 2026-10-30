"""Explicit source templates and request-scoped presentation language."""
from contextvars import ContextVar
import json
from pathlib import Path

from starlette.datastructures import MutableHeaders

CATALOG = json.loads(Path(__file__).with_name('locale_en.json').read_text())
CATALOG.update({'。': '. ', '，': ', ', '、': ', ', '：': ': '})
language = ContextVar('language', default='zh-CN')
translations = ContextVar('translations', default=None)


class LocalizedText(str):
    def __new__(cls, zh, en):
        value = super().__new__(cls, en if language.get() == 'en' else zh)
        value.zh, value.en = zh, en
        pairs = translations.get()
        if pairs is not None and zh != en:
            pairs[zh] = en
        return value

    def __add__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return LocalizedText(self.zh + canonical(other), self.en + english(other))

    def __radd__(self, other):
        if not isinstance(other, str):
            return NotImplemented
        return LocalizedText(canonical(other) + self.zh, english(other) + self.en)


def canonical(value):
    return value.zh if isinstance(value, LocalizedText) else value


def english(value):
    return value.en if isinstance(value, LocalizedText) else value


def t(source, **values):
    """Translate an explicitly marked application template, never arbitrary user text."""
    if isinstance(source, LocalizedText):
        return LocalizedText(source.zh, source.en)
    translated = CATALOG.get(source, (translations.get() or {}).get(source, source))
    return LocalizedText(source.format(**{k: canonical(v) for k, v in values.items()}),
                         translated.format(**{k: english(v) for k, v in values.items()})) if values else LocalizedText(source, translated)


def join(separator, values):
    values = list(values)
    return LocalizedText(separator.join(canonical(v) for v in values),
                         CATALOG.get(separator, separator).join(english(v) for v in values))


def localized(value):
    if isinstance(value, str):
        return t(value)
    if isinstance(value, (tuple, list)):
        return type(value)(localized(v) for v in value)
    return value


class LocalizedLabels(dict):
    """Module-level label catalogues are evaluated in the current request."""
    def __getitem__(self, key):
        return localized(super().__getitem__(key))

    def get(self, key, default=None):
        return localized(super().get(key, default))


def canonical_data(value):
    if isinstance(value, str):
        return canonical(value)
    if isinstance(value, list):
        return [canonical_data(v) for v in value]
    if isinstance(value, dict):
        return {k: canonical_data(v) for k, v in value.items()}
    return value


class LanguageMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        requested = dict(scope.get('headers', [])).get(b'x-language', b'zh-CN').lower()
        selected = 'en' if requested == b'en' else 'zh-CN'
        token = language.set(selected)
        pairs_token = translations.set({})
        async def send_with_language(message):
            if message['type'] == 'http.response.start':
                headers = MutableHeaders(scope=message)
                headers['Content-Language'] = 'zh-CN' if headers.get('content-type', '').startswith('text/html') else selected
                headers.add_vary_header('X-Language')
            await send(message)
        try:
            await self.app(scope, receive, send_with_language)
        finally:
            translations.reset(pairs_token)
            language.reset(token)
