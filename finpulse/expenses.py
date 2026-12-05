from datetime import date, datetime, timedelta
from calendar import monthrange
from decimal import Decimal
from collections import defaultdict
import json
import os
from .core import key, notify

ZERO=Decimal('0')


def parse_date(x):
    if isinstance(x,(int,float)) and not isinstance(x,bool): return date(1899,12,30)+timedelta(days=int(x))
    for fmt in ('%d/%m/%Y','%Y-%m-%d','%d-%m-%Y','%d %b %Y','%d %b %y','%d/%m/%y'):
        try: return datetime.strptime(str(x).strip(),fmt).date()
        except ValueError: pass
    raise ValueError('Unsupported transaction date')


def amount(x):
    if x is None or str(x).strip()=='': return ZERO
    v=Decimal(str(x).replace('₹','').replace(',','').strip())
    if not v.is_finite() or v<0: raise ValueError('Invalid transaction amount')
    return v


def parse_rows(rows):
    if not rows: raise ValueError('Empty sheet')
    header={str(v).strip().casefold():i for i,v in enumerate(rows[0])}
    for name in ('date','item','expenses','income','category'):
        if name not in header: raise ValueError('Missing required column: '+name)
    records=[]; bad=0
    for row in rows[1:]:
        def cell(n):
            i=header[n]; return row[i] if i<len(row) else ''
        if not str(cell('item')).strip(): continue
        if str(cell('item')).strip().casefold() in {'carryover','carry forward','opening balance','balance carryover'}: continue
        try: records.append((parse_date(cell('date')),amount(cell('expenses')),amount(cell('income')),str(cell('category')).strip() or 'Uncategorized'))
        except (ValueError,ArithmeticError,OverflowError): bad+=1
    return records,bad


def summary(records,start,end):
    spent=earned=ZERO; cats=defaultdict(lambda:ZERO)
    for day,e,i,c in records:
        if start<=day<end:
            spent+=e; earned+=i; cats[c]+=e
    return spent,earned,cats


def report(records,bad,start,end,prev_start,label,budget=None):
    spent,earned,cats=summary(records,start,end)
    previous,_,_=summary(records,prev_start,start)
    lines=[f'{label} spending report | {start:%d %b} to {end-timedelta(days=1):%d %b %Y}',f'Expenses: ₹{spent:,.2f}',f'Recorded income: ₹{earned:,.2f}',f'Net recorded cash flow: ₹{earned-spent:,.2f}',f'Previous period expenses: ₹{previous:,.2f}']
    if previous: lines.append(f'Change: {(spent-previous)/previous*100:+.1f}%')
    lines.append('Category breakdown:')
    lines.extend(f'{c}: ₹{v:,.2f}' for c,v in sorted(cats.items(),key=lambda x:-x[1])[:12] if v)
    if budget:
        lines.extend(f'Budget exceeded: {c} (₹{cats[c]:,.2f} / ₹{amount(cap):,.2f})' for c,cap in budget.items() if cats[c]>amount(cap))
    if bad: lines.append(f'Warning: {bad} invalid row(s) skipped across sheet; report may be incomplete.')
    lines.append('Recorded transactions only; not a verified bank balance.')
    return '\n'.join(lines)


def read_sheet():
    import gspread
    gc=gspread.service_account_from_dict(json.loads(os.environ['GOOGLE_CREDENTIALS']),scopes=['https://www.googleapis.com/auth/spreadsheets.readonly'])
    sheet=gc.open_by_key(os.environ['SPREADSHEET_ID']).worksheet(os.getenv('EXPENSE_TAB','Final'))
    return sheet.get_all_values(value_render_option='UNFORMATTED_VALUE')


def run(settings,state,telegram,today):
    records,bad=parse_rows(read_sheet())
    monday=today-timedelta(days=today.weekday()); first=today.replace(day=1); prev=(first-timedelta(days=1)).replace(day=1); prev2=(prev-timedelta(days=1)).replace(day=1)
    # Alert once per category each month; forecast is explicitly a simple run-rate.
    spent,_,cats=summary(records,first,today+timedelta(days=1))
    projected=spent*monthrange(today.year,today.month)[1]/today.day
    for cat,cap in settings.get('monthly_budgets',{}).items():
        limit=amount(cap)
        if not limit: continue
        for fraction in (Decimal('0.8'),Decimal('1')):
            if cats[cat]>=limit*fraction:
                notify(state,telegram,key('budget',today.strftime('%Y-%m'),cat,str(fraction)),f'Category budget alert: {cat}\n₹{cats[cat]:,.2f} of ₹{limit:,.2f} used ({cats[cat]/limit*100:.0f}%).')
    for start,end,prior,label in [(monday-timedelta(days=7),monday,monday-timedelta(days=14),'Weekly'),(prev,first,prev2,'Monthly')]:
        message=report(records,bad,start,end,prior,label,settings.get('monthly_budgets') if label=='Monthly' else None)
        if label=='Weekly':
            message+=f'\nCurrent month spending: ₹{spent:,.2f}\nEstimated month-end spending: ₹{projected:,.2f} (simple daily average, not a guarantee).'
        notify(state,telegram,key('expense',label,str(start)),message)
