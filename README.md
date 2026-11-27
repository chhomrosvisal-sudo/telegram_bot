# Telegram video bot on Vercel

Telegram sends updates to `/api/webhook`. Vercel starts the Python ASGI function
on demand, so your laptop can be off. No polling process or Windows task is needed.

## Deploy

1. Regenerate the previously exposed bot token with @BotFather. The old token has
   been removed from the current source, but remains in earlier Git history.
2. Push these changes to your GitHub repository. In your Vercel team dashboard,
   choose **Add New > Project** and import `Shido-Yukito/Video_Bot_donwload`.
3. Use the folder containing `app.py`, `pyproject.toml` and `vercel.json` as the
   Root Directory. Leave build and output commands at their defaults. Enable
   Fluid Compute for the 300-second function duration.
4. Add production Environment Variables:
   - `BOT_TOKEN`: your new BotFather token.
   - `WEBHOOK_SECRET`: a random secret of 1-256 letters, digits, `_` or `-`.
     Generate one locally with `py -c "import secrets; print(secrets.token_urlsafe(32))"`.
   - `ALLOWED_USERS` (optional): comma-separated Telegram user IDs allowed to use
     the bot. If omitted, any user who messages the bot can use it.
5. Deploy. Open the production `.vercel.app` URL and check it returns status `ok`.
   The production webhook must be reachable without Vercel login protection.
6. Stop any local bot and disable the Windows auto-start task if you installed it.
7. From this project folder run:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install --upgrade -r requirements.txt
   .\.venv\Scripts\python.exe register_webhook.py
   ```

   Enter the production URL, new token, and the same webhook secret. Credentials
   are hidden prompts; do not paste them into chat. Re-register if your domain changes.
8. Send `/start` and then a small public video link. Check Vercel runtime logs if
   the video does not arrive. Redeploy after changing environment variables.

## Limits

- The Vercel variant requests a video with audio already included in MP4 format,
  so it does not depend on Windows FFmpeg or download a binary during a request.
  Links offering only separate audio/video streams are unsupported on this setup.
- Files are downloaded to a separate temporary directory and uploaded directly
  to Telegram. Files above 50 MB are rejected. No video passes through the HTTP response.
- Each invocation has a 300-second limit. Network requests have timeouts, but the
  entire download is not guaranteed to finish in that time. Vercel usage charges
  and account quotas still apply.
- The ASGI handler acknowledges the webhook before awaiting video processing in
  the same invocation. This is best-effort delivery, not a durable queue: a timeout
  or platform restart can lose a job. Replay protection only covers a warm instance;
  duplicates across instances remain possible. For guaranteed retries add a durable queue.
- TikTok and other sites may block cloud IP addresses, require login, or change
  extraction behavior. Webhook deployment alone does not fix these restrictions.

## Local polling

Set `BOT_TOKEN` in your shell, remove the webhook with Telegram's `deleteWebhook`
API, then run `python Video_bot.py`. Do not poll while the webhook is active.

## Tests

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

References: [Vercel Python runtime](https://vercel.com/docs/functions/runtimes/python),
[function duration](https://vercel.com/docs/functions/configuring-functions/duration),
[Telegram webhooks](https://core.telegram.org/bots/api#setwebhook).
