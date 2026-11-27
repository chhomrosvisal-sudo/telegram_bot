import telebot
import yt_dlp
import os
import re
import tempfile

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


def send_file(chat_id, filename, reply_to_message_id):
    if not os.path.isfile(filename):
        raise FileNotFoundError("The finished video file could not be found.")
    if os.path.getsize(filename) > MAX_VIDEO_BYTES:
        raise ValueError("This video is too large to send. Please try a shorter video (under 50 MB).")
    with open(filename, 'rb') as video:
        bot.send_video(
            chat_id, video, supports_streaming=True,
            reply_to_message_id=reply_to_message_id, timeout=120,
        )


@bot.message_handler(commands=['start'])
def start(msg):
    bot.reply_to(msg, "Send me a video link and I will reply with the video.")


@bot.message_handler(content_types=['text'], func=lambda msg: True)
def download_video(msg):
    match = re.search(r'https?://[^\s<>]+', msg.text or '')
    if not match:
        bot.reply_to(msg, "Please send a video link starting with https://")
        return

    url = match.group(0)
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
                'cookiefile': COOKIE_FILE,
                # Called after merging and moving the finished video.
                'post_hooks': [downloaded_files.append],
            }
            if os.path.isfile(FFMPEG_PATH):
                ydl_opts['ffmpeg_location'] = FFMPEG_PATH

            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                ydl.download([url])

            if not downloaded_files:
                raise ValueError("No downloadable video found. The site may require login or block downloads.")
            bot.edit_message_text("Uploading your video...", chat_id, status_msg.message_id)
            for filename in dict.fromkeys(downloaded_files):
                send_file(chat_id, filename, msg.message_id)
        bot.edit_message_text("Video sent!", chat_id, status_msg.message_id)
    except Exception as exc:
        print(f"Video request failed: {exc}")
        bot.edit_message_text(
            f"Could not send the video: {str(exc)[:3000]}",
            chat_id, status_msg.message_id,
        )


if __name__ == '__main__':
    print("Bot is starting...")
    bot.infinity_polling()
