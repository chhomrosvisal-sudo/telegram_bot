import ipaddress
import logging
import os
import re
import tempfile
from urllib.parse import urlparse

import telebot
import yt_dlp

logger = logging.getLogger(__name__)
if not logging.getLogger().handlers:
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')

# Configure BOT_TOKEN in Vercel Environment Variables or your local shell.
BOT_TOKEN = os.environ.get('BOT_TOKEN', '')
if not BOT_TOKEN:
    raise RuntimeError('Set the BOT_TOKEN environment variable before starting the bot.')
# Webhook work must complete inside the ASGI invocation, not a detached thread.
bot = telebot.TeleBot(BOT_TOKEN, threaded=False)

COOKIE_FILE = os.environ.get('COOKIE_FILE', 'cookies.txt')
if not os.path.isfile(COOKIE_FILE):
    COOKIE_FILE = None
FFMPEG_PATH = os.environ.get('FFMPEG_PATH', '')
IS_VERCEL = bool(os.environ.get('VERCEL'))

# Telegram's hosted Bot API accepts video uploads up to 50 MB.
MAX_VIDEO_BYTES = 50_000_000
_ANSI_RE = re.compile(r'\x1b\[[0-9;]*m')
_BLOCKED_HOSTS = {'localhost', 'localhost.localdomain'}


def _parse_allowed_users(raw):
    users = set()
    for part in raw.split(','):
        part = part.strip()
        if part.lstrip('-').isdigit():
            users.add(int(part))
    return users


def is_authorized(msg):
    """Allow all users unless ALLOWED_USERS is configured."""
    allowed = _parse_allowed_users(os.environ.get('ALLOWED_USERS', ''))
    if not allowed:
        return True
    user_id = getattr(getattr(msg, 'from_user', None), 'id', None)
    return user_id in allowed


def extract_url(text):
    """Extract the first HTTP(S) URL from message text, trimming trailing punctuation."""
    match = re.search(r'https?://[^\s<>]+', text or '')
    if not match:
        return None
    return match.group(0).rstrip('.,!?;:\'")')


def is_safe_url(url):
    """Reject non-HTTP(S) schemes and local/private network targets to prevent SSRF."""
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme not in ('http', 'https') or not parsed.hostname:
        return False
    host = parsed.hostname.lower().rstrip('.')
    if host in _BLOCKED_HOSTS or host.endswith(('.local', '.internal')):
        return False
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return True
    return not (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified)


def update_status(chat_id, message_id, text):
    """Best-effort status message update that never raises."""
    try:
        bot.edit_message_text(text, chat_id, message_id)
    except Exception:
        logger.debug('Failed to update status message %s in chat %s', message_id, chat_id, exc_info=True)


def format_error(exc):
    """Convert internal exceptions into clean, user-friendly messages."""
    clean = _ANSI_RE.sub('', str(exc)).strip()
    lower = clean.lower()
    if 'too large' in lower or 'file is larger than max-filesize' in lower:
        return 'This video is too large to send. Please try a shorter video (under 50 MB).'
    if 'unsupported url' in lower:
        return 'This link is not supported or does not contain a downloadable video.'
    if 'private' in lower or 'login' in lower or 'sign in' in lower or 'cookies' in lower:
        return 'This video requires login or is private, so it cannot be downloaded.'
    if 'timed out' in lower or 'timeout' in lower:
        return 'The download timed out. Please try again later.'
    if not clean:
        return 'An unexpected error occurred while processing the video.'
    return clean[:500]


def send_file(chat_id, filename, reply_to_message_id):
    if not os.path.isfile(filename):
        raise FileNotFoundError("The finished video file could not be found.")
    if os.path.getsize(filename) > MAX_VIDEO_BYTES:
        raise ValueError("This video is too large to send. Please try a shorter video (under 50 MB).")
    bot.send_chat_action(chat_id, 'upload_video')
    with open(filename, 'rb') as video:
        bot.send_video(
            chat_id, video, supports_streaming=True,
            reply_to_message_id=reply_to_message_id, timeout=120,
        )


@bot.message_handler(commands=['start', 'help'])
def start(msg):
    if not is_authorized(msg):
        bot.reply_to(msg, "You are not authorized to use this bot.")
        return
    bot.reply_to(
        msg,
        "Send me a public video link (https://...) and I will reply with the video.\n"
        "Note: Telegram limits bot uploads to 50 MB.",
    )


@bot.message_handler(content_types=['text'], func=lambda msg: True)
def download_video(msg):
    if not is_authorized(msg):
        bot.reply_to(msg, "You are not authorized to use this bot.")
        return

    text = (msg.text or '').strip()
    if text.startswith('/'):
        bot.reply_to(msg, "Unknown command. Send /help or paste a video link starting with https://")
        return

    url = extract_url(text)
    if not url:
        bot.reply_to(msg, "Please send a video link starting with https://")
        return
    if not is_safe_url(url):
        bot.reply_to(msg, "That URL is not allowed.")
        return

    chat_id = msg.chat.id
    status_msg = bot.reply_to(msg, "Downloading your video, please wait...")
    try:
        with tempfile.TemporaryDirectory(prefix='telegram-video-') as download_dir:
            downloaded_files = []
            ydl_opts = {
                # Vercel uses a ready-made MP4, requiring no FFmpeg binary.
                'format': ('best[ext=mp4][vcodec!=none][acodec!=none]' if IS_VERCEL else
                           'best[ext=mp4][vcodec!=none][acodec!=none]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best'),
                'merge_output_format': 'mp4',
                'outtmpl': os.path.join(download_dir, '%(id)s.%(ext)s'),
                'windowsfilenames': True,
                'noplaylist': True,
                'retries': 1,
                'socket_timeout': 20,
                'max_filesize': MAX_VIDEO_BYTES,
                'cachedir': False,
                'quiet': True,
                'no_color': True,
                'cookiefile': COOKIE_FILE,
                # Called after merging and moving the finished video.
                'post_hooks': [downloaded_files.append],
            }
            if os.path.isfile(FFMPEG_PATH):
                ydl_opts['ffmpeg_location'] = FFMPEG_PATH

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])

            if not downloaded_files:
                raise ValueError("No downloadable video found. The site may require login, block downloads, or exceed 50 MB.")
            update_status(chat_id, status_msg.message_id, "Uploading your video...")
            for filename in dict.fromkeys(downloaded_files):
                send_file(chat_id, filename, msg.message_id)
        update_status(chat_id, status_msg.message_id, "Video sent!")
    except Exception as exc:
        logger.exception("Video request failed for chat %s", chat_id)
        update_status(
            chat_id,
            status_msg.message_id,
            f"Could not send the video: {format_error(exc)}",
        )


if __name__ == '__main__':
    logger.info("Bot is starting...")
    bot.infinity_polling()
