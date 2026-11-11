"""Negotiate response compression without overriding an explicit refusal."""
from starlette.datastructures import Headers
from starlette.middleware.gzip import GZipMiddleware


class NegotiatedGZipMiddleware(GZipMiddleware):
    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http':
            allowed = False
            for header in Headers(scope=scope).getlist('accept-encoding'):
                for entry in header.split(','):
                    coding, *parameters = entry.split(';')
                    if coding.strip().lower() != 'gzip':
                        continue
                    quality = 1.0
                    for parameter in parameters:
                        name, _, value = parameter.partition('=')
                        if name.strip().lower() == 'q':
                            try:
                                quality = float(value.strip())
                            except ValueError:
                                quality = 0.0
                    allowed |= 0 < quality <= 1
            if not allowed:
                return await self.app(scope, receive, send)
        return await super().__call__(scope, receive, send)
