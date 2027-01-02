"""下関公式スマホ優先。未確認値は補完せず、時点と出典を保存する。芦屋基準。"""
import argparse, json, re, unicodedata, time, shutil
from datetime import datetime, timedelta, timezone
from itertools import permutations
from pathlib import Path
from urllib.parse import urlencode, urlparse, parse_qs
import extras, form, scratch, scoring, shimonoseki as sh, stats, wind

JST=timezone(timedelta(hours=9))
AJAX='https://www.boatrace-shimonoseki.jp/sp/ajax/ajax_yosou.php'
SP='https://www.boatrace-shimonoseki.jp/sp/index.php'
NATIONAL='https://www.boatrace.jp/owpc/pc/race/'
LANES=set(str(i) for i in range(1,7))
COMBOS={'-'.join(x) for x in permutations('123456',3)}
EARLY=('entry','racer_stats','motor_rate','comments','motor_history','motor_previous_evaluation','ability','meeting_results','reporter_prediction','course_last10','course_stats','score_rate','qualification_scenarios','recent_meetings','pre_inspection_time','score_ranking','leg_evaluation')
LATER=('meeting_st','exhibition_st','entry_order','exhibition_time','lap_time','turn_time','straight_time','tilt','parts','exhibition_weather','start_exhibition_evaluation','odds','result','payout','race_weather','expert_prediction','latest_comments','exhibition_rating')
FREEZE={'comments','score_rate','qualification_scenarios','score_ranking','leg_evaluation','qualification_battle'}
WIND=('venue_wind_stats','wind_match')
FORM=('period_stats',)  # 期間ごとのコース別成績
ALL=EARLY+LATER+extras.EXTRA+WIND+FORM+('scratched','qualification_battle')
EARLY_PHASES=('prefetch','morning')
DONE=('verified','derived','backup')

def now(): return datetime.now(JST).isoformat(timespec='seconds')
def clean(v): return unicodedata.normalize('NFKC',str(v or '')).strip()
def compact(v): return re.sub(r'\s+','',clean(v))
def number(v,low,high): return sh.number(v,low,high)
def st(v): return sh.st(v)
def ajax_url(day,race,req): return AJAX+'?'+urlencode({'targetday':day.replace('-',''),'race':race,'req':req,'run':0})
def sp_url(page,**q): return SP+'?'+urlencode({'page':page,**q})
def national_url(page,day,race): return NATIONAL+page+'?'+urlencode({'hd':day.replace('-',''),'jcd':'19','rno':race})

def field(d,name,value,url,phase,detail=None,status='verified'):
    d[name]={'status':status,'value':value,'source':url,'collected_at':now(),'phase':phase}
    if detail: d[name]['detail']=detail

def failure(d,names,url,phase,exc):
    for n in names:
        if n not in d: field(d,n,None,url,phase,str(exc)[:250],'missing')

def fetch(page,url):
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    return page.content()

def fetch_ajax(page,day,race,req):
    # 公式AJAXは X-Requested-With が無いと200で空応答を返す(2027-01-01実測)。
    # page.goto の直接遷移では付かないため、リクエストAPIでヘッダを明示する。
    url=ajax_url(day,race,req)
    response=page.request.get(url,headers={'X-Requested-With':'XMLHttpRequest','Referer':SP},timeout=30000)
    if not response.ok: raise ValueError(f'下関公式AJAX HTTP {response.status}')
    html=response.text()
    if not html.strip(): raise ValueError('下関公式AJAXが空応答')
    sh.check_ajax(html,day,race,req)
    return url,sh.soup(html)

def local_early(page,d,day,race,phase,day_src):
    url,s=fetch_ajax(page,day,race,'syussou')
    entry,racer_stats=sh.syussou(s)
    field(d,'entry',entry,url,phase);field(d,'racer_stats',racer_stats,url,phase,
        status='verified' if all(v is not None for r in racer_stats.values() for k,v in r.items() if k!='f_l') else 'partial')
    try:
        motors,boats,leg=sh.motor_boat(s)
        for k in LANES: motors[k]['boat_no']=boats[k]['no'];motors[k]['boat_2rate']=boats[k]['two_rate']
        field(d,'motor_rate',motors,url,phase,status='verified' if all(all(v is not None for v in x.values()) for x in motors.values()) else 'partial')
        hist=sh.motor_history(s)
        field(d,'motor_history',hist,url,phase)
        field(d,'motor_previous_evaluation',{k:{'leg_mark_codes':leg[k],'previous':hist[k][0] if hist[k] else None} for k in LANES},
              url,phase,detail='モーター評価の印は公式画像のコード(ico番号)のまま保存')
        field(d,'leg_evaluation',sh.leg_evaluation(leg),url,phase,
              detail='モーター評価の出足・伸足・回足。印画像ico_1=◎,2=○,3=×,4=△を2027-01-02に実画像で確認')
    except Exception as e: failure(d,['motor_rate','motor_history','motor_previous_evaluation','leg_evaluation'],url,phase,e)
    try:
        field(d,'meeting_results',sh.meeting_results(s,day_src.get('day_index'),race),url,phase,
              detail='対象レースより前の節間成績だけを残す')
    except Exception as e: failure(d,['meeting_results'],url,phase,e)
    try:
        field(d,'recent_meetings',{'national':sh.recent_meetings(s,'table.tbl_zenkoku'),
                                   'local':sh.recent_meetings(s,'table.tbl_touchi')},url,phase,
              detail='全国成績・当地成績の過去3節')
    except Exception as e: failure(d,['recent_meetings'],url,phase,e)
    try: field(d,'reporter_prediction',sh.reporter(s,entry),url,phase,
               detail='前日予想の進入・フォーカス・印コード。jlcは公式画面のもう一つの予想表(信頼度つき)')
    except Exception as e: failure(d,['reporter_prediction'],url,phase,e)
    try:
        url2,c=fetch_ajax(page,day,race,'cyokuzen');sh.players_info(c,entry)
        column,_=sh.comments(c,entry)
        field(d,'comments',column,url2,phase,detail='前日コメント欄',
              status='verified' if all(v not in ('','-','--') for v in column.values()) else 'partial')
        field(d,'ability',sh.ability(c,entry),url2,phase)
    except Exception as e: failure(d,['comments','ability'],ajax_url(day,race,'cyokuzen'),phase,e)
    try:
        url3,w=fetch_ajax(page,day,race,'waku10');sh.players_info(w,entry)
        value=sh.last10(w)
        field(d,'course_last10',value,url3,phase,status='verified' if all(v['count']==10 for v in value.values()) else 'partial')
    except Exception as e: failure(d,['course_last10'],ajax_url(day,race,'waku10'),phase,e)
    try:
        url4,t=fetch_ajax(page,day,race,'tokuhayami');sh.players_info(t,entry)
        scores,scenarios=sh.score(t)
        field(d,'score_rate',scores,url4,phase,status='verified' if all(x['rate'] is not None for x in scores.values()) else 'partial')
        field(d,'qualification_scenarios',scenarios,url4,phase,
              status='verified' if all(x['rate'] is not None for v in scenarios.values() for x in v) else 'partial')
    except Exception as e: failure(d,['score_rate','qualification_scenarios'],ajax_url(day,race,'tokuhayami'),phase,e)
    try:
        url5=sp_url('raceinfo-racecourse',race=race)
        value=sh.course_stats(sh.soup(fetch(page,url5)),day,race,entry)
        field(d,'course_stats',value,url5,phase,
              status='verified' if all(x['entry_rate'] is not None and x['average_st'] is not None and all(v is not None for v in x['finish_rates']) for a in value.values() for x in a) else 'partial')
    except Exception as e: failure(d,['course_stats'],sp_url('raceinfo-racecourse',race=race),phase,e)
    ranking=day_src.get('score_ranking')
    if ranking and all(entry[k]['registration'] in ranking['racers'] for k in LANES):
        field(d,'score_ranking',{'title':ranking['title'],'day_index':ranking['day_index'],'updated':ranking['updated'],
              'racers':{k:ranking['racers'][entry[k]['registration']] for k in LANES}},
              sp_url('raceinfo-tokutenrank'),phase,detail='得点率ランキング。条件欄(準優進出バトル等)は公式表示のまま')
    else: failure(d,['score_ranking'],sp_url('raceinfo-tokutenrank'),phase,day_src.get('score_ranking_error') or '対象選手がランキングにいない')
    pre=day_src.get('pre_inspection')
    if pre and all(entry[k]['registration'] in pre for k in LANES):
        field(d,'pre_inspection_time',{k:pre[entry[k]['registration']] for k in LANES},
              sp_url('raceinfo-timerank'),phase,detail='モーター抽選結果・前検タイムランキング')
    else: failure(d,['pre_inspection_time'],sp_url('raceinfo-timerank'),phase,day_src.get('pre_inspection_error') or '対象選手が前検表にいない')
    return entry

def weather_reference(label,race):
    label=compact(label)
    if re.search(r'展示(?:時点|時)(?!点不明|不明)',label): return 'verified','公式展示欄の気象'
    m=re.search(r'(\d{1,2})R(?:終了)?時点',label)
    if m and int(m.group(1))==race-1 and race>1:
        return 'verified','公式展示欄の直前レース時点の気象（実際の展示時刻の測定値とは区別）'
    return 'partial','観測時点が対象レースの展示前と確認できない'

def local_later(page,d,day,race,phase,entry):
    url,s=fetch_ajax(page,day,race,'cyokuzen');sh.players_info(s,entry)
    # 下関公式の直前情報・スタート展示・オリジナル展示に展示評価(1〜7)の欄はない(2027-01-02実測)。
    failure(d,['exhibition_rating'],url,phase,'下関公式に展示評価の欄がない')
    try:
        cy=sh.cyokuzen(s);ori=sh.oriten(s)
        for k in LANES:
            if cy[k]['exhibition_time'] is not None and ori[k]['exhibition_time'] is not None and cy[k]['exhibition_time']!=ori[k]['exhibition_time']:
                raise ValueError('展示タイムが直前情報とオリジナル展示で違う')
            if cy[k]['tilt'] is not None and ori[k]['tilt'] is not None and cy[k]['tilt']!=ori[k]['tilt']:
                raise ValueError('チルトが直前情報とオリジナル展示で違う')
        for name in ('exhibition_time','lap_time','turn_time','straight_time','tilt'):
            v={k:(cy[k]['exhibition_time'] if name=='exhibition_time' else ori[k][name]) for k in LANES}
            field(d,name,v,url,phase,status='verified' if all(x is not None for x in v.values()) else 'partial',
                  detail='一周タイムは公式欄が --.-- の日がある。その場合は欠損のまま' if name=='lap_time' else None)
        field(d,'parts',{k:cy[k]['parts'] or '公式欄空白' for k in LANES},url,phase)
    except Exception as e: failure(d,['exhibition_time','lap_time','turn_time','straight_time','tilt','parts'],url,phase,e)
    try:
        order,starts,meeting,sd=sh.tenji(s)
        field(d,'meeting_st',meeting,url,phase,status='verified' if all(x['average_st'] is not None for x in meeting.values()) else 'partial')
        field(d,'entry_order',order,url,phase);field(d,'exhibition_st',starts,url,phase)
        field(d,'start_exhibition_evaluation',{'order':order,'st':starts,'sd':sd,'method':'official measured data only; no invented grade'},url,phase,status='derived')
    except Exception as e: failure(d,['meeting_st','entry_order','exhibition_st','start_exhibition_evaluation'],url,phase,e)
    try:
        w,label=sh.exhibition_weather(s);status,description=weather_reference(label,race)
        field(d,'exhibition_weather',w,url,phase,detail=label+'；'+description,status=status)
        d['exhibition_weather']['observation_label']=label
        d['exhibition_weather']['reference_only']=('展示時' not in compact(label))
    except Exception as e: failure(d,['exhibition_weather'],url,phase,e)
    try: field(d,'expert_prediction',sh.expert(s),url,phase,detail='直前予想とピット解説情報(更新待ちの間はピット解説なし)')
    except Exception as e: failure(d,['expert_prediction'],url,phase,e)
    try:
        _,history=sh.comments(s,entry);latest={}
        for k in LANES:
            dates=sorted(x for x in history[k] if x<=day)
            latest[k]={'date':dates[-1],'comment':history[k][dates[-1]]} if dates else None
        field(d,'latest_comments',latest,url,phase,detail='コメント履歴のうち対象日以前で最も新しいもの',
              status='verified' if all(v and v['comment'] for v in latest.values()) else 'partial')
    except Exception as e: failure(d,['latest_comments'],url,phase,e)
    try:
        url2,o=fetch_ajax(page,day,race,'odds_result')
        result,payouts,weather=sh.result(o,entry)
        if not payouts: raise ValueError('三連単払戻が未発表')
        field(d,'result',result,url2,phase,status='local_only');field(d,'payout',payouts,url2,phase,status='local_only')
        if weather: field(d,'race_weather',weather,url2,phase)
        else: failure(d,['race_weather'],url2,phase,'レース気象が未発表')
    except Exception as e: failure(d,['result','payout','race_weather'],ajax_url(day,race,'odds_result'),phase,e)

def odds_rows(rows):
    if len(rows)!=20: raise ValueError('odds rows not 20')
    out={};second=[]
    for i,row in enumerate(rows):
        step=3 if i%4==0 else 2
        if len(row)!=step*6: raise ValueError('odds matrix shape')
        if step==3: second=[row[j*step] for j in range(6)]
        for j in range(6):
            third=row[j*step+step-2];raw=row[j*step+step-1]
            k=f'{j+1}-{second[j]}-{third}'
            if k not in COMBOS or k in out: raise ValueError('odds combination mismatch')
            out[k]=number(raw,1,100000000)
    if set(out)!=COMBOS: raise ValueError('odds 120 combinations mismatch')
    return out

def national_odds(page,d,day,race,phase,entry,tries=3):
    for attempt in range(tries):
        try: return read_national_odds(page,d,day,race,phase,entry)
        except Exception:
            if attempt==tries-1: raise
            time.sleep(2*(attempt+1))

def read_national_odds(page,d,day,race,phase,entry):
    url=national_url('odds3t',day,race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if parse_qs(urlparse(page.url).query)!={'hd':[day.replace('-','')],'jcd':['19'],'rno':[str(race)]}: raise ValueError('national odds date/race mismatch')
    page.locator('table').first.wait_for(state='attached',timeout=12000)
    candidates=page.locator('table').evaluate_all('''ts=>ts.map((t,i)=>({i,h:t.querySelector('thead')?.textContent.trim()||'',n:t.querySelectorAll('tbody tr').length}))''')
    matches=[x for x in candidates if x['n']==20 and all(compact(v['name']) in compact(x['h']) for v in entry.values())]
    if len(matches)!=1: raise ValueError('national odds roster/matrix not unique')
    rows=page.locator('table').nth(matches[0]['i']).evaluate('''t=>Array.from(t.querySelectorAll('tbody tr')).map(r=>Array.from(r.cells).map(c=>c.textContent.trim().normalize('NFKC').replace(/\\s+/g,' ').trim()))''')
    value=odds_rows(rows)
    closed=page.get_by_text('締切時オッズ',exact=True).count()>0
    field(d,'odds',{'type':'closing' if closed else 'snapshot','combinations':value},url,phase,detail='全国公式補助。取得時点を記録',
          status='verified' if all(v is not None for v in value.values()) else 'partial')

def national_tables(tables,entry):
    finish={};payouts=[]
    for table in tables:
        heads=[compact(x) for x in table['headers']]
        for row in table['rows']:
            r=[compact(x) for x in row]
            if {'着','枠','ボートレーサー','レースタイム'}.issubset(heads) and len(r)>=4 and r[1] in LANES:
                k=r[1];e=entry[k];ident=e['registration']+compact(e['name'])
                if k in finish or r[2]!=ident or not r[0]: raise ValueError('national result identity mismatch')
                finish[k]={'finish':r[0],'name_time':compact(e['name'])+r[3]}
            if {'勝式','組番','払戻金'}.issubset(heads) and len(r)>=3 and r[0]=='3連単':
                combo=r[1];amount=re.fullmatch(r'¥?([0-9,]+)円?',r[2])
                if combo not in COMBOS or amount is None: raise ValueError('national payout layout mismatch')
                payouts.append({'combination':combo,'yen':int(amount.group(1).replace(',',''))})
    return finish,payouts

def national_check(page,d,day,race,phase,entry):
    if not any(d.get(k,{}).get('value') for k in ('result','payout')): return
    url=national_url('raceresult',day,race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if parse_qs(urlparse(page.url).query)!={'hd':[day.replace('-','')],'jcd':['19'],'rno':[str(race)]}: raise ValueError('national result date/race mismatch')
    tables=page.locator('table').evaluate_all('''ts=>ts.map(t=>({headers:Array.from(t.querySelectorAll('thead th')).map(x=>x.innerText.trim()),rows:Array.from(t.querySelectorAll('tbody tr')).map(r=>Array.from(r.cells).map(c=>c.innerText.trim()))}))''')
    finishes,payouts=national_tables(tables,entry)
    local=d.get('result',{}).get('value') or {}
    if set(finishes)==LANES and set(local)==LANES and all(compact(local[k]['finish'])==finishes[k]['finish'] and compact(local[k]['name_time'])==finishes[k]['name_time'] for k in LANES):
        d['result'].update(status='verified',crosscheck=url,crosschecked_at=now(),detail='全6艇の艇番・登録番号・氏名・着順・タイムを全国公式と照合')
    elif 'result' in d: d['result']['crosscheck_note']='全国公式の全着順照合未完了'
    localp=d.get('payout',{}).get('value') or []
    if payouts and sorted((p['combination'],p['yen']) for p in payouts)==sorted((p['combination'],p['yen']) for p in localp):
        d['payout'].update(status='verified',crosscheck=url,crosschecked_at=now(),detail='全国公式の三連単組番・払戻金と一致')
    elif 'payout' in d: d['payout']['crosscheck_note']='全国公式の三連単払戻照合未完了'

def before_info(page,d,day,race,phase,entry):
    url=national_url('beforeinfo',day,race)
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    if parse_qs(urlparse(page.url).query)!={'hd':[day.replace('-','')],'jcd':['19'],'rno':[str(race)]}: raise ValueError('beforeinfo date/race mismatch')
    page.locator('a[href*="toban="]').first.wait_for(state='attached',timeout=12000)
    rows=page.locator('table tbody').evaluate_all('''bs=>bs.filter(b=>b.querySelector('a[href*="toban="]')).map(b=>({reg:(b.querySelector('a[href*="toban="]').href.match(/toban=(\\d{4})/)||[])[1],head:b.closest('table').querySelector('thead')?.textContent||'',cells:Array.from(b.querySelectorAll('td')).map(c=>c.textContent.trim())}))''')
    marks=propeller_marks(rows,entry)
    field(d,'stabilizer','安定板使用' in compact(page.locator('body').text_content()),url,phase,detail='全国公式の直前情報に「安定板使用」の表示があるか')
    if any(marks[k]['exhibition'] for k in LANES): field(d,'new_propeller',{k:v['mark']=='新' for k,v in marks.items()},url,phase)
    else: field(d,'new_propeller',None,url,phase,'展示前のため未確定','missing')

def propeller_marks(rows,entry):
    regs={e['registration']:k for k,e in entry.items()};out={}
    for r in rows:
        if r['reg'] in regs and 'プロペラ' in compact(r['head']) and len(r['cells'])>7:
            out[regs[r['reg']]]={'exhibition':clean(r['cells'][4]),'mark':clean(r['cells'][6])}
    if set(out)!=LANES or any(v['mark'] not in ('','新') for v in out.values()): raise ValueError('beforeinfo propeller layout mismatch')
    return out

def merge(old,new,phase):
    for key,v in new.items():
        existing=old.get(key,{})
        if key in FREEZE and existing.get('value') is not None and (existing.get('phase')=='morning' or (existing.get('phase')=='prefetch' and phase not in EARLY_PHASES)): continue
        if existing.get('status') in ('verified','derived') and v['status'] in ('missing','partial','local_only'): continue
        if phase=='morning' or v['status'] not in ('missing','partial') or existing.get('value') is None:
            old[key]=v
        elif existing.get('status')!='verified' and v.get('value') is not None: old[key]=v
    return old

def meeting_status(page,day):
    url=NATIONAL+'index?'+urlencode({'hd':day.replace('-','')})
    page.goto(url,wait_until='domcontentloaded',timeout=30000)
    expected=f'{int(day[5:7])}月{int(day[8:10])}日のレース情報'
    if not page.get_by_text(expected,exact=True).count(): return 'unknown'
    links=page.locator('a[href*="/race/racelist"]').evaluate_all('xs=>xs.map(x=>x.href)')
    dates=[parse_qs(urlparse(x).query) for x in links]
    venues={q['jcd'][0] for q in dates if q.get('hd')==[day.replace('-','')] and q.get('jcd')}
    return 'held' if '19' in venues else ('not_held' if venues else 'unknown')

def results_with_weather(day):
    text=stats.download('K',day)
    try: wind.add(text,day)
    except Exception as e: print('風と波の保存失敗:',day,str(e)[:100])
    return text

def set_wind(f,table,phase):
    if not table: failure(f,WIND,stats.OD2,phase,'風と波の記録がない');return
    field(f,'venue_wind_stats',table,stats.OD2,phase,detail='公式競走成績から自作集計。対象日より前の過去365日。風と波は各レースの公式記録',status='derived')
    w=f.get('exhibition_weather') or {}
    if not w.get('value'): failure(f,['wind_match'],stats.OD2,phase,'展示前のため未確定');return
    try: field(f,'wind_match',wind.match(table,w['value']),stats.OD2,phase,detail='展示時の風(レース中の風ではない)に合う過去の傾向。course1_range は1コース1着率の95%区間',status='derived')
    except (ValueError,KeyError) as e:
        f.pop('wind_match',None);failure(f,['wind_match'],stats.OD2,phase,e)

def set_scratched(f,phase):
    source=(f.get('odds') or {}).get('source') or ''
    try: boats,why=scratch.find(f)
    except ValueError as e:
        if (f.get('scratched') or {}).get('value') is None: f.pop('scratched',None);failure(f,['scratched'],source,phase,e)
        return
    field(f,'scratched',boats,source,phase,detail=f'根拠: {why}。空なら欠場なし',status='derived')

def set_battle(doc,race,ranking,phase):
    """勝負駆け。公式得点率ランキングと公式得点率早見から計算し、レース後は上書きしない。"""
    f=doc['races'][str(race)]['fields'];url=sp_url('raceinfo-tokutenrank')
    try:
        if not ranking: raise ValueError('得点率ランキング未取得')
        if ranking.get('qualifying_finished'): raise ValueError('予選終了後のため表示なし')
        if ranking.get('updated') and ranking['updated']>doc['date']: raise ValueError('ランキングの更新日が対象日より後')
        entries={int(n):{k:e['registration'] for k,e in x['fields']['entry']['value'].items()}
                 for n,x in doc['races'].items() if (x['fields'].get('entry') or {}).get('value')}
        if len(entries)!=12: raise ValueError('当日の全レースの出走表がそろっていない')
        scen=(f.get('qualification_scenarios') or {}).get('value')
        rates=(f.get('score_rate') or {}).get('value')
        if not scen or not rates: raise ValueError('得点率早見が未取得(予選最終日までの表示)')
        for k,reg in entries[race].items():
            a,b=rates[k]['rate'],(ranking['racers'].get(reg) or {}).get('rate')
            if a is None or b is None or abs(a-b)>0.005: raise ValueError('ランキングと得点率早見の時点が合わない')
        value=scoring.battle(race,entries,ranking['racers'],scen,ranking.get('final_day',False))
    except Exception as e:
        if (f.get('qualification_battle') or {}).get('value') is None:
            f.pop('qualification_battle',None);failure(f,['qualification_battle'],url,phase,e)
        return
    field(f,'qualification_battle',value,url,phase,
          detail='公式得点率ランキングと公式得点率早見から計算。18位を準優の線とみなす。線は他の選手の結果で動く',status='derived')

def unfinished(doc):
    return [r for r in range(1,13) if any((doc['races'].get(str(r),{}).get('fields',{}).get(k) or {}).get('status') not in DONE for k in ('result','payout'))]

def day_sources(page,day):
    src={}
    try:
        src['score_ranking']=sh.score_ranking(sh.soup(fetch(page,sp_url('raceinfo-tokutenrank'))),day)
        src['day_index']=src['score_ranking']['day_index']
    except Exception as e: src['score_ranking_error']=str(e)[:200]
    try: src['pre_inspection']=sh.pre_inspection(sh.soup(fetch(page,sp_url('raceinfo-timerank'))),day)
    except Exception as e: src['pre_inspection_error']=str(e)[:200]
    return src

def main():
    p=argparse.ArgumentParser();p.add_argument('--date',default=datetime.now(JST).date().isoformat())
    p.add_argument('--phase',choices=['prefetch','morning','archive','night','live'],default='live')
    p.add_argument('--race',type=int,choices=range(1,13));p.add_argument('--unfinished',action='store_true')
    p.add_argument('--check-unfinished',action='store_true');a=p.parse_args()
    datetime.strptime(a.date,'%Y-%m-%d');path=Path('data')/(a.date+'.json');path.parent.mkdir(exist_ok=True)
    doc=json.loads(path.read_text()) if path.exists() else {'schema':1,'venue':'下関','venue_code':'19','date':a.date,'races':{}}
    if a.check_unfinished:
        left=unfinished(doc);print('未完レース:',left or 'なし');raise SystemExit(1 if left else 0)
    from playwright.sync_api import sync_playwright
    races=[a.race] if a.race else (unfinished(doc) if a.unfinished else list(range(1,13)))
    if a.unfinished and not races: print('未完レースなし');return
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,**({'channel':'chrome'} if shutil.which('google-chrome') else {}))
        context=browser.new_context(viewport={'width':390,'height':844},locale='ja-JP',timezone_id='Asia/Tokyo')
        page=context.new_page();other=context.new_page()
        try: status=meeting_status(other,a.date)
        except Exception: status='unknown'
        doc['meeting_status']=status
        if status=='not_held' and not doc['races']:
            doc['updated_at']=now();path.write_text(json.dumps(doc,ensure_ascii=False,indent=2));print('非開催日: 欠損率の対象外');browser.close();return
        day_src=day_sources(other,a.date) if a.phase!='night' else {}
        local_ready=False
        if a.phase!='night':
            try:
                fetch_ajax(page,a.date,1,'syussou');local_ready=True
            except Exception as e: print('local init:',str(e)[:200])
        if a.phase=='prefetch' and not local_ready:
            print('先取り: 下関公式がまだ翌日分に切り替わっていないため保存しない');browser.close();return
        history=[];venue=None;src={'program':None,'fixed':{},'open_api':None}
        try: history=stats.update(datetime.now(JST).date().isoformat(),fetch=results_with_weather);venue=stats.venue_stats(history,a.date)
        except Exception as e: print('統計更新失敗:',str(e)[:200])
        breeze=None
        try: breeze=wind.table(history,wind.load(),a.date)
        except Exception as e: print('風の傾向の計算失敗:',str(e)[:200])
        try: src=extras.load_sources(a.date)
        except Exception as e: print('追加データ取得失敗:',str(e)[:200])
        for race in races:
            rec=doc['races'].setdefault(str(race),{'fields':{},'attempts':[]});old=rec['fields'];new={}
            entry=old.get('entry',{}).get('value')
            early_done=entry and all((old.get(k) or {}).get('status') in DONE for k in EARLY)
            if local_ready:
                if a.phase in EARLY_PHASES or not early_done:
                    try: entry=local_early(page,new,a.date,race,a.phase,day_src)
                    except Exception as e: failure(new,EARLY,ajax_url(a.date,race,'syussou'),a.phase,e)
                if a.phase not in EARLY_PHASES and entry:
                    try: local_later(page,new,a.date,race,a.phase,entry)
                    except Exception as e: failure(new,LATER,ajax_url(a.date,race,'cyokuzen'),a.phase,e)
            elif a.phase!='night': failure(new,EARLY+LATER,ajax_url(a.date,race,'syussou'),a.phase,'local current day differs or source unavailable; no substitution')
            if a.phase not in EARLY_PHASES and entry:
                try: national_odds(other,new,a.date,race,a.phase,entry)
                except Exception as e: failure(new,['odds'],national_url('odds3t',a.date,race),a.phase,e)
                try: before_info(other,new,a.date,race,a.phase,entry)
                except Exception as e: failure(new,['stabilizer','new_propeller'],national_url('beforeinfo',a.date,race),a.phase,e)
                try:
                    for k in ('result','payout'):
                        if k not in new and k in old: new[k]=old[k].copy()
                    national_check(other,new,a.date,race,a.phase,entry)
                except Exception as e: print(f'{race}R result crosscheck: {str(e)[:180]}')
            rec['fields']=merge(old,new,a.phase)
            if (new.get('odds',{}).get('value') or {}).get('type')=='snapshot': rec['fields']['odds_before']=new['odds'].copy()
            try:
                if a.phase not in EARLY_PHASES:
                    filled=extras.backup_exhibition(rec['fields'],src,race,a.phase,field,st)
                    if filled: print(f'{race}R Open APIで補完:',', '.join(filled))
            except Exception as e: print(f'{race}R 展示の予備: {str(e)[:180]}')
            try: extras.apply(rec['fields'],race,a.phase,src,venue,history,a.date,field)
            except Exception as e: print(f'{race}R 追加項目: {str(e)[:180]}')
            set_wind(rec['fields'],breeze,a.phase);form.apply(rec['fields'],history,a.date,'19',a.phase,field,failure);set_scratched(rec['fields'],a.phase)
            rec['attempts'].append({'at':now(),'phase':a.phase,'statuses':{k:v['status'] for k,v in new.items()}})
            rec['missing']=[k for k in ALL if rec['fields'].get(k,{}).get('status') not in DONE]
            rec['missing_rate']=round(len(rec['missing'])/len(ALL),4)
            print(f'{race}R: {len(ALL)-len(rec["missing"])}/{len(ALL)} verified; missing/partial: {", ".join(rec["missing"])}')
            doc['updated_at']=now();tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2));tmp.replace(path)
            time.sleep(.6)
        # 勝負駆けは、当日の全レースの出走表がそろってから計算する。
        if a.phase in EARLY_PHASES+('live',):
            for race in races:
                if str(race) not in doc['races']: continue
                set_battle(doc,race,day_src.get('score_ranking'),a.phase);rec=doc['races'][str(race)]
                rec['missing']=[k for k in ALL if rec['fields'].get(k,{}).get('status') not in DONE]
                rec['missing_rate']=round(len(rec['missing'])/len(ALL),4)
            tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(doc,ensure_ascii=False,indent=2));tmp.replace(path)
        browser.close()
    if not any(r.get('fields',{}).get('entry',{}).get('value') for r in doc['races'].values()):
        print('No verified roster; do not use this day for predictions.')
    print(path)

if __name__=='__main__': main()
