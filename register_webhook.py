"""Run locally after deployment. Never put credentials in a URL or source file."""
import getpass
import os
import re
from urllib.parse import urlparse

import telebot


def main():
    url = input('Production URL (https://your-project.vercel.app): ').strip().rstrip('/')
    parsed = urlparse(url)
    if parsed.scheme != 'https' or not parsed.hostname or parsed.path or parsed.query or parsed.fragment or parsed.username:
        raise SystemExit('Enter only your HTTPS production origin, without a path.')
    token = os.environ.get('BOT_TOKEN') or getpass.getpass('BOT_TOKEN (hidden): ')
    secret = os.environ.get('WEBHOOK_SECRET') or getpass.getpass('WEBHOOK_SECRET from Vercel (hidden): ')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,256}', secret):
        raise SystemExit('WEBHOOK_SECRET must contain 1-256 letters, digits, underscores or hyphens.')
    bot = telebot.TeleBot(token, threaded=False)
    try:
        success = bot.set_webhook(url=url + '/api/webhook', secret_token=secret,
                                  allowed_updates=['message'], max_connections=1)
        if not success:
            raise SystemExit('Telegram did not accept the webhook.')
        info = bot.get_webhook_info()
    except Exception:
        raise SystemExit('Webhook registration failed. Check your token, public URL and network access.') from None
    print('Webhook registered:', info.url)
    print('Stop any local polling bot. Send /start and a video link in Telegram.')


if __name__ == '__main__':
    main()
