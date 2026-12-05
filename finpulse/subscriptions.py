from calendar import monthrange
from datetime import date
from decimal import Decimal
import re
from urllib.parse import urlsplit
from .core import key, notify, public_get


def money(value):
    n = Decimal(str(value).replace('₹','').replace(',','').strip())
    if not n.is_finite() or n < 0: raise ValueError('Invalid amount')
    return n


def add_months(d, months):
    y,m = divmod(d.year*12+d.month-1+months,12)
    return date(y,m+1,min(d.day,monthrange(y,m+1)[1]))


def next_due(anchor, cycle, today):
    if cycle == 'once': return anchor if anchor>=today else None
    step = {'monthly':1,'quarterly':3,'yearly':12}[cycle]
    offset = max(0, ((today.year-anchor.year)*12+today.month-anchor.month)//step)
    due = add_months(anchor,offset*step)
    return due if due>=today else add_months(anchor,(offset+1)*step)


def run(config, state, telegram, today):
    upcoming=[]; annual=Decimal(0); failures=0
    for s in config:
        try:
            if not s.get('active',True): continue
            ident=s['id']; name=s['name']; cycle=s['cycle']; anchor=date.fromisoformat(s['due'])
            reminder_only = s.get('reminder_only', False)
            amount = Decimal(0) if reminder_only else money(s['amount'])
            detail = 'Reminder only' if reminder_only else f'₹{amount:,.2f}'
            if cycle not in ('monthly','quarterly','yearly','once'): raise ValueError()
            annual += amount*{'monthly':12,'quarterly':4,'yearly':1,'once':0}[cycle]
            due=next_due(anchor,cycle,today)
            if due:
                days=(due-today).days; upcoming.append((due,name,detail))
                if days<=7:
                    band=0 if days==0 else 1 if days<=1 else 3 if days<=3 else 7
                    label='Trial ends' if s.get('trial') else 'Payment due'
                    if reminder_only:
                        label = 'Reminder'
                    notify(state,telegram,key('renewal',ident,str(due),band),f'{label}: {name}\n{detail} | {due:%d %b %Y}\n{days} day(s) remaining')
            if reminder_only:
                continue
            # Monitor optional provider price page with an explicit capture group. Never guesses a price.
            observed=amount; source='configured amount'
            if s.get('price_url') and s.get('price_pattern'):
                u=s['price_url']; host=urlsplit(u).hostname
                if not host or host not in s.get('price_hosts',[]): raise ValueError('Price host must be explicitly approved')
                raw=public_get(u,set(s['price_hosts'])).decode('utf-8','replace')
                matches=re.findall(s['price_pattern'],raw)
                if len(matches)!=1 or not isinstance(matches[0],str): raise ValueError('Price selector ambiguous')
                observed=money(matches[0]); source='provider page: '+u
            k=key('price',ident); old=state.get(k)
            if old is not None and money(old)!=observed:
                telegram.send(f'Subscription price changed: {name}\n₹{money(old):,.2f} → ₹{observed:,.2f}\nSource: {source}\nVerify plan, currency and billing period before acting.')
            state.set(k,str(observed))
        except Exception:
            failures+=1
    # Monthly summary, sent on first successful run of a new month.
    lines=['Subscription overview',f'Estimated recurring annual cost: ₹{annual:,.2f}',f'Monthly equivalent: ₹{annual/12:,.2f}']
    if any(s.get('reminder_only') for s in config):
        lines.append('Reminder-only entries are excluded from costs.')
    lines += [f'{d:%d %b}: {name} — {detail}' for d,name,detail in sorted(upcoming) if 0<=(d-today).days<=30]
    if failures: raise RuntimeError('One or more subscription checks failed; review private configuration')
    notify(state,telegram,key('subscriptions-month',today.strftime('%Y-%m'),config),'\n'.join(lines))
