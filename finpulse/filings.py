from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
import re
from urllib.parse import urlsplit, urljoin
from defusedxml import ElementTree as ET
from .core import key, notify, public_get

HOSTS={'nsearchives.nseindia.in','nsearchives.nseindia.com','archives.nseindia.com','www.nseindia.com','www.nseindia.in','www.bseindia.com','bseindia.com','beta.bseindia.com'}
FEEDS=[('NSE announcements','https://nsearchives.nseindia.com/content/RSS/Online_announcements.xml'),('NSE results','https://nsearchives.nseindia.com/content/RSS/Financial_Results.xml'),('BSE announcements','https://www.bseindia.com/data/xml/announcements.xml'),('BSE results','https://www.bseindia.com/Data/XML/FinancialResultsFeed.aspx')]
RESULTS=re.compile(r'financial results?|quarterly results?|audited results?|unaudited results?|integrated filing.{0,10}financial|financial statements?',re.I)
EVENTS=re.compile(r'dividend|buy.?back|stock split|sub.?division|bonus issue|merger|acquisition|annual report|investor presentation|earnings call|credit rating|board meeting|record date|demerger',re.I)

class HTML(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.links=[]; self.parts=[]
    def handle_starttag(self,tag,attrs):
        for k,v in attrs:
            if k in ('href','src') and v: self.links.append(v)
    def handle_data(self,data): self.parts.append(data)


def clean(s):
    h=HTML(); h.feed(unescape(s or '')); return ' '.join(' '.join(h.parts).split()),h.links


def valid(url):
    p=urlsplit(url); return p.scheme=='https' and p.hostname in HOSTS and not p.username and not p.password and p.port in (None,443)


def parse_time(s):
    if not s: return None
    for f in (parsedate_to_datetime,datetime.fromisoformat):
        try:
            d=f(s); return d if d.tzinfo else d.replace(tzinfo=timezone(timedelta(hours=5,minutes=30)))
        except (ValueError,TypeError,OverflowError): pass
    for fmt in ('%d-%b-%Y %H:%M:%S','%d/%m/%Y %H:%M:%S'):
        try: return datetime.strptime(s,fmt).replace(tzinfo=timezone(timedelta(hours=5,minutes=30)))
        except ValueError: pass
    return None


def parse_feed(raw,source,base):
    root=ET.fromstring(raw); result=[]
    def local(t): return t.rsplit('}',1)[-1].lower()
    if local(root.tag) not in ('rss','feed','rdf'): raise ValueError('Not RSS/Atom')
    for item in root.iter():
        if local(item.tag) not in ('item','entry'): continue
        fields={}; links=[]
        for e in item:
            tag=local(e.tag); val=''.join(e.itertext()).strip(); fields.setdefault(tag,val)
            if tag in ('link','enclosure','content','attachment','attachmenturl','pdfurl','guid','id'):
                if val.startswith(('https://','/')): links.append(val)
                for a in ('href','url','src'):
                    if e.get(a): links.append(e.get(a))
        title,_=clean(fields.get('title','')); desc,more=clean(fields.get('description',fields.get('summary',''))); links+=more
        links+=re.findall(r'https://[^\s<>"\']+?\.pdf(?:\?[^\s<>"\']*)?',unescape(fields.get('description','')),re.I)
        links=list(dict.fromkeys(urljoin(base,x) for x in links if x))
        links=[x for x in links if valid(x)]
        pdfs=[x for x in links if urlsplit(x).path.lower().endswith('.pdf')]
        link=next((x for x in links if x not in pdfs),pdfs[0] if pdfs else base)
        stamp=parse_time(fields.get('pubdate') or fields.get('published') or fields.get('updated') or fields.get('date'))
        result.append(dict(title=title,desc=desc,source=source,link=link,pdfs=pdfs,stamp=stamp,guid=fields.get('guid') or fields.get('id') or title))
    return result


def matches(item,watch):
    # Full company names in title/description; symbols/codes only as bounded title tokens.
    title=item['title']; text=title+' '+item['desc']; label=' '.join(text.lower().split())
    for w in watch:
        names=w.get('aliases',[])+[w.get('name','')]
        if any(n and re.search(r'(?<!\w)'+re.escape(n.lower())+r'(?!\w)',label) for n in names): return w
        for token in [w.get('symbol',''),w.get('bse_code','')]:
            if token and re.search(r'(?<![A-Za-z0-9])'+re.escape(str(token))+r'(?![A-Za-z0-9])',title,re.I): return w
    return None


def classify(item):
    text=item['title']+' '+item['desc']
    if RESULTS.search(text):
        if re.search(r'board meeting|intimation|to consider',text,re.I) and not re.search(r'outcome|approved|submitted|published',text,re.I): return 'Upcoming results / meeting'
        return 'Financial results'
    if EVENTS.search(text): return 'Corporate event'
    return None


def read_feed(source, url):
    try:
        return parse_feed(public_get(url, HOSTS), source, url)
    except Exception:
        if urlsplit(url).hostname != 'nsearchives.nseindia.com':
            raise
        alternate = urlsplit(url)._replace(netloc='nsearchives.nseindia.in').geturl()
        return parse_feed(public_get(alternate, HOSTS), source, alternate)


def run(watch,state,telegram,now):
    if not watch: return
    failures=0; successful=0
    for source,url in FEEDS:
        try: items=read_feed(source,url)
        except Exception:
            print(f'{source}: feed unavailable or invalid'); failures+=1; continue
        successful+=1
        baseline=key('baseline',source); initialized=state.get(baseline)
        for item in reversed(items):
            w=matches(item,watch); kind=classify(item)
            if not w or not kind: continue
            stamp=item['stamp']
            if stamp and (stamp<now-timedelta(days=7 if initialized else 1) or stamp>now+timedelta(hours=2)): continue
            # No timestamp: don't flood historical feed on first successful run.
            identity=key('filing',item['pdfs'][0] if item['pdfs'] else source+':'+item['guid'])
            if state.get(identity): continue
            if not stamp and not initialized:
                state.set(identity,True,180*86400); continue
            text=f'{kind}: {w["name"]}\n{item["title"][:300]}\n{item["desc"][:350]}\n{source}'+(f' | {stamp:%d %b %Y %H:%M %Z}' if stamp else '')
            pdf=None; attachment=item['pdfs'][0] if item['pdfs'] else None
            # Some feeds link to a filing landing page instead of the PDF.
            if not attachment and item['link']!=url and valid(item['link']):
                try:
                    page=public_get(item['link'],HOSTS).decode('utf-8','replace')
                    _,found=clean(page)
                    candidates=list(dict.fromkeys(urljoin(item['link'],x) for x in found))
                    candidates=[x for x in candidates if valid(x) and urlsplit(x).path.lower().endswith('.pdf') and re.search(r'corpfiling|corporate|attachlive',urlsplit(x).path,re.I)]
                    # Never select an arbitrary PDF from a page listing multiple documents.
                    if len(candidates)==1: attachment=candidates[0]
                except Exception: pass
            if attachment:
                try:
                    payload=public_get(attachment,HOSTS,45_000_000)
                    if payload.startswith(b'%PDF-'): pdf=payload
                except Exception: pass
            if not pdf:
                text+='\nPDF not available as an attachment. Official source:\n'+(attachment or item['link'])
            else: text+='\n'+attachment
            notify(state,telegram,identity,text,pdf,f'{w.get("symbol","company")}-filing.pdf')
        state.set(baseline,True)
    if failures: raise RuntimeError(f'{failures} of {len(FEEDS)} exchange feeds unavailable; successful feeds were processed')
