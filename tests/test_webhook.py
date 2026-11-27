import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault('BOT_TOKEN', '123456:TEST_TOKEN_FOR_LOCAL_TESTS')
import app as webhook
import Video_bot as video_bot


class WebhookTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        webhook._seen.clear()
        self.env = patch.dict(os.environ, {'WEBHOOK_SECRET': 'test-secret'})
        self.env.start()
        self.addCleanup(self.env.stop)

    async def request(self, body=b'{}', secret=b'test-secret', path='/api/webhook', method='POST'):
        sent = []
        async def receive():
            return {'type': 'http.request', 'body': body}
        async def send(event):
            sent.append(event)
        scope = {'type': 'http', 'path': path, 'method': method,
                 'headers': [(b'x-telegram-bot-api-secret-token', secret)]}
        await webhook.app(scope, receive, send)
        return sent

    async def test_rejects_wrong_secret_without_processing(self):
        with patch.object(webhook.bot, 'process_new_updates') as process:
            events = await self.request(secret=b'wrong')
        self.assertEqual(events[0]['status'], 403)
        process.assert_not_called()

    async def test_missing_secret_fails_closed(self):
        with patch.dict(os.environ, {'WEBHOOK_SECRET': ''}):
            events = await self.request()
        self.assertEqual(events[0]['status'], 503)

    async def test_invalid_update(self):
        for payload in [b'bad-json', b'[]', b'{}']:
            events = await self.request(body=payload)
            self.assertEqual(events[0]['status'], 400)

    async def test_acknowledges_before_processing_and_awaits_completion(self):
        events = []
        finished = []
        async def receive():
            return {'type': 'http.request', 'body': b'{"update_id": 1}'}
        async def send(event):
            events.append(event)
        def process(updates):
            self.assertEqual(events[-1]['type'], 'http.response.body')
            self.assertEqual(updates[0].update_id, 1)
            finished.append(True)
        with patch.object(webhook.bot, 'process_new_updates', side_effect=process) as mocked:
            await webhook.app({'type': 'http', 'path': '/api/webhook', 'method': 'POST',
                'headers': [(b'x-telegram-bot-api-secret-token', b'test-secret')]}, receive, send)
            self.assertEqual(finished, [True])
            duplicate = await self.request(body=b'{"update_id": 1}')
            self.assertEqual(duplicate[0]['status'], 200)
            mocked.assert_called_once()

    async def test_health_and_unknown_routes(self):
        self.assertEqual((await self.request(path='/', method='GET'))[0]['status'], 200)
        self.assertEqual((await self.request(path='/missing'))[0]['status'], 404)


class VideoTests(unittest.TestCase):
    def test_sends_final_video_and_removes_temporary_files(self):
        fake_bot = Mock()
        fake_bot.reply_to.return_value = SimpleNamespace(message_id=2)
        paths = []
        class Downloader:
            def __init__(self, opts):
                self.opts = opts
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def download(self, urls):
                self_path = Path(self.opts['outtmpl']).parent / 'final.mp4'
                self_path.write_bytes(b'test-video')
                paths.append(self_path)
                self.opts['post_hooks'][0](str(self_path))
        msg = SimpleNamespace(text='https://example.com/video', chat=SimpleNamespace(id=10), message_id=1)
        with patch.object(video_bot, 'bot', fake_bot), patch.object(video_bot.yt_dlp, 'YoutubeDL', Downloader):
            video_bot.download_video(msg)
        fake_bot.send_video.assert_called_once()
        self.assertEqual(fake_bot.send_video.call_args.kwargs['reply_to_message_id'], 1)
        self.assertFalse(paths[0].exists())
        self.assertEqual(fake_bot.edit_message_text.call_args.args[0], 'Video sent!')

    def test_oversized_video_is_not_uploaded(self):
        with tempfile.NamedTemporaryFile() as file, patch.object(video_bot, 'bot') as bot:
            with patch.object(video_bot.os.path, 'getsize', return_value=50_000_001):
                with self.assertRaisesRegex(ValueError, 'too large'):
                    video_bot.send_file(10, file.name, 1)
            bot.send_video.assert_not_called()


if __name__ == '__main__':
    unittest.main()
