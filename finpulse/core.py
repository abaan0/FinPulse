import hashlib
import json
import os
import time
from urllib.parse import urlsplit
import requests


def key(*parts):
    return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()


class State:
    """Private durable state; never fall back to ephemeral state in production."""
    def __init__(self):
        self.url = os.environ['UPSTASH_REDIS_REST_URL'].rstrip('/')
        self.token = os.environ['UPSTASH_REDIS_REST_TOKEN']
        if urlsplit(self.url).scheme != 'https':
            raise ValueError('Redis URL must use HTTPS')

    def call(self, *args):
        try:
            r = requests.post(self.url, headers={'Authorization': 'Bearer '+self.token}, json=list(args), timeout=20, allow_redirects=False)
            if r.status_code != 200: raise ValueError()
            data = r.json()
            if 'error' in data: raise ValueError()
            return data['result']
        except Exception:
            raise RuntimeError('Private state unavailable') from None

    def get(self, k):
        value = self.call('GET', 'finpulse:v2:'+k)
        return json.loads(value) if value is not None else None

    def set(self, k, value, ttl=None):
        args = ['SET', 'finpulse:v2:'+k, json.dumps(value)]
        if ttl: args += ['EX', ttl]
        self.call(*args)


class Telegram:
    def __init__(self):
        self.token = os.environ['BOT_TOKEN']
        self.chat = os.environ['TELEGRAM_CHAT_ID']
        if not self.chat.isdecimal(): raise ValueError('Use your private numeric chat ID')
        self.last_send = 0

    def send(self, message, pdf=None, filename='filing.pdf'):
        method = 'sendDocument' if pdf else 'sendMessage'
        data = {'chat_id':self.chat, 'caption':message[:1024]} if pdf else {'chat_id':self.chat,'text':message[:4096],'disable_web_page_preview':'true'}
        files = {'document': (filename, pdf, 'application/pdf')} if pdf else None
        time.sleep(max(0, 1.1 - (time.monotonic()-self.last_send)))
        try:
            r = requests.post(f'https://api.telegram.org/bot{self.token}/{method}', data=data, files=files, timeout=(10,90), allow_redirects=False)
            if r.status_code != 200 or not r.json().get('ok'): raise ValueError()
        except Exception:
            raise RuntimeError('Telegram delivery failed; check bot token/chat ID or Telegram availability') from None
        finally:
            self.last_send = time.monotonic()


def notify(state, telegram, event_id, message, pdf=None, filename='filing.pdf'):
    if state.get(event_id): return False
    telegram.send(message, pdf, filename)
    state.set(event_id, True, 180*86400)
    return True


def public_get(url, allowed_hosts, limit=4_000_000):
    """Bounded HTTPS download, never forwards credentials or follows redirects."""
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname not in allowed_hosts or p.username or p.password or p.port not in (None,443):
        raise ValueError('Unapproved URL')
    with requests.get(url, headers={'User-Agent':'FinPulse/2.0 (personal RSS reader)', 'Accept':'application/rss+xml, application/xml, application/pdf, text/html, */*'}, timeout=(10,35), stream=True, allow_redirects=False) as r:
        if r.status_code != 200: raise RuntimeError('Source returned non-200 response')
        buf = bytearray()
        for chunk in r.iter_content(65536):
            buf.extend(chunk)
            if len(buf)>limit: raise ValueError('Source response exceeds size limit')
        return bytes(buf)
