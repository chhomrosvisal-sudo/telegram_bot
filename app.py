"""Vercel ASGI entrypoint: acknowledge Telegram before processing the video."""
import asyncio
import hmac
import json
import logging
import os
import time

from telebot.types import Update

from Video_bot import bot

logger = logging.getLogger(__name__)

# Best-effort replay protection within a warm instance; not a durable queue.
_seen = {}


async def respond(send, status, payload):
    body = json.dumps(payload).encode()
    await send({'type': 'http.response.start', 'status': status,
                'headers': [(b'content-type', b'application/json')]})
    await send({'type': 'http.response.body', 'body': body})


async def app(scope, receive, send):
    if scope['type'] == 'lifespan':
        while True:
            event = await receive()
            if event['type'] == 'lifespan.startup':
                await send({'type': 'lifespan.startup.complete'})
            elif event['type'] == 'lifespan.shutdown':
                await send({'type': 'lifespan.shutdown.complete'})
                return
    if scope['type'] != 'http':
        return
    if scope['path'] == '/' and scope['method'] == 'GET':
        return await respond(send, 200, {'status': 'ok', 'service': 'Telegram video bot'})
    if scope['path'] != '/api/webhook':
        return await respond(send, 404, {'error': 'Not found'})
    if scope['method'] != 'POST':
        return await respond(send, 405, {'error': 'POST required'})
    secret = os.environ.get('WEBHOOK_SECRET', '')
    if not secret:
        return await respond(send, 503, {'error': 'Webhook not configured'})
    headers = {k.lower(): v for k, v in scope.get('headers', [])}
    supplied = headers.get(b'x-telegram-bot-api-secret-token', b'')
    if not hmac.compare_digest(supplied, secret.encode()):
        return await respond(send, 403, {'error': 'Forbidden'})
    body = bytearray()
    while True:
        event = await receive()
        if event['type'] == 'http.disconnect':
            return
        body.extend(event.get('body', b''))
        if len(body) > 1_000_000:
            return await respond(send, 413, {'error': 'Update too large'})
        if not event.get('more_body', False):
            break
    try:
        data = json.loads(body)
        if not isinstance(data, dict) or type(data.get('update_id')) is not int:
            raise ValueError('Invalid update')
        update = Update.de_json(data)
    except (ValueError, TypeError, KeyError):
        return await respond(send, 400, {'error': 'Invalid Telegram update'})
    now = time.monotonic()
    for key, expiry in list(_seen.items()):
        if expiry < now:
            del _seen[key]
    update_id = data['update_id']
    if update_id in _seen:
        return await respond(send, 200, {'ok': True})
    if len(_seen) >= 4096:
        del _seen[next(iter(_seen))]
    _seen[update_id] = now + 600
    # Finish the HTTP response promptly to prevent Telegram timeout retries.
    # Await processing inside this invocation; never launch a detached worker.
    await respond(send, 200, {'ok': True})
    try:
        await asyncio.to_thread(bot.process_new_updates, [update])
    except Exception:
        logger.exception('Telegram update %s failed; request was already acknowledged', update_id)
