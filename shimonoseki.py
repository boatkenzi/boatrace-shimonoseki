"""下関公式スマホサイトの読み取り。HTML文字列を受け取り、値だけを返す(通信はしない)。

出走表まわりはトップページの簡易出走表と同じ AJAX 断片
(sp/ajax/ajax_yosou.php?targetday=YYYYMMDD&race=R&req=...) を読む。
2027-01-01に実画面で確認した構造だけを使う。
"""
import re, unicodedata
from bs4 import BeautifulSoup

LANES=set('123456')
# モーター評価の印画像 ico_1〜4.png を2027-01-02に実画像で確認した対応。
# 唐津(ico-mark-03=△,04=×)とは3と4が逆なので注意。
MARKS={1:'◎',2:'○',3:'×',4:'△'}

def soup(html): return BeautifulSoup(html,'html.parser')
def clean(v): return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',str(v or ''))).strip()
def compact(v): return re.sub(r'\s+','',clean(v))
def text(node): return clean(node.get_text(' ',strip=True)) if node else ''
def number(v,low,high):
    s=compact(v).replace(',','').rstrip('%')
    if not re.fullmatch(r'[+-]?(?:\d+(?:\.\d+)?|\.\d+)',s): return None
    n=float(s);return n if low<=n<=high else None
def st(v):
    s=compact(v)
    return s if re.fullmatch(r'[FL]\.\d{2}',s) else number(s,0,1)
def cells(row): return row.find_all(['td','th'],recursive=False)
def lines(node): return [clean(x) for x in node.stripped_strings] if node else []
def table(s,sel):
    t=s.select_one(sel)
    if t is None: raise ValueError('更新待ち' if '更新まで' in s.get_text() else '表が見つからない: '+sel)
    return t
def need(d,what):
    if set(d)!=LANES: raise ValueError(what+': 6艇そろわない')
    return dict(sorted(d.items()))
def mark_code(cell):
    img=cell.find('img') if cell else None
    m=re.search(r'ico_(\d+)\.png',(img or {}).get('src','')) if img else None
    return int(m.group(1)) if m else None

def check_ajax(html,day,race,req):
    """AJAX断片の先頭スクリプトにある選択中タブで日付・レース・タブを照合する。"""
    m=re.search(r"class='tab_race[^']*selected' data-day='(\d+)' data-race='(\d+)' data-req='(\w+)'",html)
    if not m or m.groups()!=(day.replace('-',''),str(race),req):
        raise ValueError('日付・レース・タブが違う断片: '+str(m.groups() if m else None))

def racer(cell):
    reg=re.search(r'/(\d{4})',text(cell.select_one('.com-toban')))
    name=text(cell.select_one('.com-rname'))
    grade=text(cell.select_one('.par-ico_kyubetu'))
    sub=[compact(x) for x in text(cell.select_one('.com-subinfo')).split('/')]
    if not reg or not name: raise ValueError('登録番号または選手名が読めない')
    return {'registration':reg.group(1),'name':name,'grade':grade,
            'branch':sub[0] if len(sub)>0 else '','origin':sub[1] if len(sub)>1 else '',
            'age':number(sub[2],15,90) if len(sub)>2 else None}

def players_info(s,entry):
    """断片内の選手一覧で艇番・登録番号・氏名を照合する。"""
    t=s.select_one('table.players_info_tbl')
    if t is None: return
    seen={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)==7 and compact(c[0].get_text()) in LANES:
            seen[compact(c[0].get_text())]=(compact(c[2].get_text()),compact(c[3].get_text()))
    if set(seen)!=LANES or any(seen[k]!=(entry[k]['registration'],compact(entry[k]['name'])) for k in LANES):
        raise ValueError('選手一覧が出走表と違う')

def paired(t):
    """本行と続き行が交互に並ぶ表を {艇番: (本行セル, 続き行セル)} にする。"""
    out={};rows=[r for r in t.find_all('tr') if r.find('td')]
    for i in range(0,len(rows)-1,2):
        main,sub=cells(rows[i]),cells(rows[i+1])
        lane=next((compact(c.get_text()) for c in main if 'waku' in (c.get('class') or [])),None)
        if lane not in LANES: raise ValueError('枠番が読めない行')
        if lane in out: raise ValueError('同じ枠が2回出た')
        out[lane]=(main,sub)
    return need(out,'枠')

def syussou(s):
    entry={};stats={}
    for k,(main,sub) in paired(table(s,'table.tbl_syussou')).items():
        if len(main)!=8 or len(sub)!=2: raise ValueError('出走表の列数が違う')
        e=racer(main[2]);e['early_race']=text(main[7]);e['mark_code']=mark_code(main[0])
        entry[k]=e
        stats[k]={'average_st':st(main[4].get_text()),'national_win':number(main[5].get_text(),0,10),
                  'local_win':number(main[6].get_text(),0,10),'national_2rate':number(sub[0].get_text(),0,100),
                  'local_2rate':number(sub[1].get_text(),0,100),'f_l':text(main[3])}
    if len({e['registration'] for e in entry.values()})!=6: raise ValueError('登録番号の重複')
    return entry,stats

def motor_boat(s):
    motors={};boats={};leg={}
    for k,(main,sub) in paired(table(s,'table.tbl_motor_boat')).items():
        if len(main)!=8 or len(sub)!=2: raise ValueError('モーター・ボート表の列数が違う')
        boats[k]={'no':number(main[1].get_text(),1,999),'two_rate':number(sub[0].get_text(),0,100)}
        # 優出・優勝は本行の4・5列目(見出しの並びは優出回数・優勝回数)
        motors[k]={'no':number(main[2].get_text(),1,999),'two_rate':number(sub[1].get_text(),0,100),
                   'final_appearances':number(main[3].get_text(),0,99),'wins':number(main[4].get_text(),0,99)}
        leg[k]={'dash_mark_code':mark_code(main[5]),'stretch_mark_code':mark_code(main[6]),'turn_mark_code':mark_code(main[7])}
    return motors,boats,leg

def leg_evaluation(leg):
    """モーター評価の印コード -> 出足・伸足・回足の記号。未知のコードは推測しない。"""
    out={}
    for k,v in leg.items():
        codes=(v['dash_mark_code'],v['stretch_mark_code'],v['turn_mark_code'])
        if any(x not in MARKS for x in codes): raise ValueError('モーター評価の印コードが未確認: '+str(codes))
        out[k]={'出足':MARKS[codes[0]],'伸足':MARKS[codes[1]],'回足':MARKS[codes[2]]}
    return need(out,'モーター評価')

def meeting_results(s,day_index=None,race=None):
    """節間成績。対象日・対象レースより前の結果だけを残す(先読み防止)。"""
    t=table(s,'table.tbl_setsukan.table1')
    heads=[compact(x.get_text()) for x in t.select('th.nichime')]
    if not heads: raise ValueError('節間成績の日付見出しがない')
    out={};rows=[r for r in t.find_all('tr') if r.find('td')]
    for i in range(0,len(rows)-3,4):
        group=[cells(r) for r in rows[i:i+4]]
        lane=compact(group[0][0].get_text())
        if lane not in LANES or len(group[0])!=2+2*len(heads): raise ValueError('節間成績の形が違う')
        runs=[]
        for d,label in enumerate(heads):
            for j in range(2):
                col=2+2*d+j
                rno=compact(group[0][col].get_text());finish=compact(group[3][col-1].get_text())
                if rno in ('','—','-') or finish in ('','—','-'): continue
                if day_index is not None and (d+1>day_index or (d+1==day_index and race and int(rno)>=race)): continue
                runs.append({'day_label':label,'race':int(rno),'course':number(group[1][col-1].get_text(),1,6),
                             'st':st(group[2][col-1].get_text()),'finish':finish})
        out[lane]=runs
    return need(out,'節間成績')

def motor_history(s):
    out={}
    # 1艇3行(前節・2節前・3節前)なので paired は使わず行を走査する
    rows=[r for r in table(s,'table.tbl_motor_history').find_all('tr') if r.find('td')]
    lane=None
    for r in rows:
        c=cells(r)
        if len(c)==5 and compact(c[0].get_text()) in LANES:
            lane=compact(c[0].get_text());out[lane]=[]
            no_rate=lines(c[1]);item={'period':text(c[2]),'racer':text(c[3]),'results':compact(c[4].get_text()),
                                      'motor_no':number(no_rate[0],1,999) if no_rate else None,
                                      'two_rate':number(no_rate[1],0,100) if len(no_rate)>1 else None}
        elif len(c)==3 and lane:
            item={'period':text(c[0]),'racer':text(c[1]),'results':compact(c[2].get_text())}
        else: continue
        out[lane].append(item)
    return need(out,'モーター履歴')

def recent_meetings(s,sel):
    out={}
    for k,(main,sub) in paired(table(s,sel)).items():
        if len(main)!=4 or len(sub)!=3: raise ValueError('近況表の列数が違う')
        items=[]
        for head,result in zip(main[1:],sub):
            m=re.match(r'\[(.+?)\]\s*(?:(.+?)\s+)?(\d\d/\d\d/\d\d)[～~](\d\d/\d\d/\d\d)',text(head))
            if not m: raise ValueError('近況の見出しが読めない: '+text(head))
            items.append({'grade':m.group(1),'venue':compact(m.group(2)) if m.group(2) else '下関','from':m.group(3),'to':m.group(4),
                          'results':compact(result.get_text())})
        out[k]=items
    return out

def focus_list(node):
    return [compact(li.get_text()) for li in node.select('li')] if node else []

def reporter(s,entry):
    t=table(s,'table.tbl_zyosou');marks={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)>=3 and compact(c[1].get_text()) in LANES:
            lane=compact(c[1].get_text())
            if racer(c[2])['registration']!=entry[lane]['registration']: raise ValueError('前日予想の選手が違う')
            marks[lane]=mark_code(c[0])
    need(marks,'前日予想の印')
    entry_text=compact(t.select_one('.z_sinnyu').get_text()) if t.select_one('.z_sinnyu') else ''
    if sorted(re.findall(r'[1-6]',entry_text))!=list('123456'): raise ValueError('前日予想の進入が読めない')
    value={'entry':entry_text,'focus_2ren':focus_list(t.select_one('.z_focus_2ren')),
           'focus_3ren':focus_list(t.select_one('.z_focus_3ren')),'mark_codes':marks}
    j=s.select_one('table.tbl_jyosou')
    if j:
        value['jlc']={'entry':compact(j.select_one('.j_sinnyu').get_text()) if j.select_one('.j_sinnyu') else '',
                      'confidence':number(j.select_one('.j_reliability').get_text(),0,100) if j.select_one('.j_reliability') else None,
                      'focus':focus_list(j.select_one('.j_focus'))}
    if not value['focus_2ren'] or not value['focus_3ren']: raise ValueError('前日予想のフォーカスがない')
    return value

def cyokuzen(s):
    out={}
    for k,(main,sub) in paired(table(s,'table.tbl_cyokuzen')).items():
        if len(main)!=8: raise ValueError('直前情報の列数が違う')
        weight=lines(main[2])
        out[k]={'exhibition_time':number(main[1].get_text(),5,9),
                'weight':number(weight[0],30,90) if weight else None,
                'weight_adjustment':number(weight[1],0,10) if len(weight)>1 else None,
                'tilt':number(main[3].get_text(),-2,4),
                'previous':{'race':text(main[4]),'course':text(main[5]),'st':st(main[6].get_text()),'finish':text(main[7])},
                'parts':text(sub[0]) if sub else ''}
    return out

def expert(s):
    t=table(s,'table.tbl_cyokuzen_yosou')
    title=text(t.select_one('.cyosou_title'));focus=compact(t.select_one('.cyosou_focus').get_text()) if t.select_one('.cyosou_focus') else ''
    comment=text(t.select_one('.cyosou_cmt'))
    if not title and not focus: raise ValueError('更新待ち: 直前予想')
    pit=s.select_one('table.tbl_pit_kaisetsu_info')
    pit_text=text(pit.select_one('tbody')) if pit else ''
    return {'title':title,'focus':focus,'comment':comment,
            'pit_info':None if '更新までお待ちください' in pit_text else pit_text}

def tenji(s):
    t=table(s,'table.tbl_tenji');order=[];meeting={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)>=4 and compact(c[0].get_text()) in LANES and compact(c[1].get_text()) in LANES:
            lane=compact(c[1].get_text());order.append(lane)
            meeting[lane]={'average_st':st(c[2].get_text()),'start_rank':number(c[3].get_text(),1,6)}
    if len(order)!=6 or set(order)!=LANES: raise ValueError('スタート展示の進入が読めない')
    starts={};sd={}
    for div in t.select('.suimen_div'):
        img=div.select_one('img.boat');m=re.search(r'icon_boat_([1-6])\.png',(img or {}).get('src','')) if img else None
        if m:
            starts[m.group(1)]=st(div.select_one('.st_area').get_text())
            sd[m.group(1)]=text(div.select_one('.sd_area'))
    if list(starts)!=order or any(v is None for v in starts.values()): raise ValueError('展示STが進入と合わない')
    return order,starts,meeting,sd

def weather_table(t):
    rows=[cells(r) for r in t.find_all('tr') if r.find('td')]
    if len(rows)!=1 or len(rows[0])!=6: raise ValueError('気象表の形が違う')
    out=dict(zip(('weather','direction','wind','wave','air_temp','water_temp'),[text(c) for c in rows[0]]))
    if any(v in ('','-','--','―') for v in out.values()): raise ValueError('気象が未発表')
    return out

def exhibition_weather(s):
    label=text(s.select_one('.suimen_ttl'))
    return weather_table(table(s,'table.tbl_suimen')),label or '時点不明'

def oriten(s):
    out={k:{} for k in LANES}
    for k,(main,sub) in paired(table(s,'table.tbl_oriten')).items():
        if len(main)!=7: raise ValueError('オリジナル展示の列数が違う')
        out[k]={'exhibition_time':number(main[3].get_text(),5,9),'lap_time':number(main[4].get_text(),20,60),
                'turn_time':number(main[5].get_text(),3,15),'straight_time':number(main[6].get_text(),3,15),
                'tilt':number(main[2].get_text(),-2,4)}
    return out

def comments(s,entry):
    t=table(s,'table.tbl_comment');column={};history={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)!=4 or compact(c[0].get_text()) not in LANES: continue
        lane=compact(c[0].get_text())
        if racer(c[1])['registration']!=entry[lane]['registration']: raise ValueError('コメントの選手が違う')
        column[lane]=text(c[2]);hist={}
        hist_table=c[3].select_one('table.history')
        if hist_table:
            date=None
            for hr in hist_table.find_all('tr'):
                hc=cells(hr)
                if len(hc)==1 and re.fullmatch(r'\d{4}/\d{2}/\d{2}',compact(hc[0].get_text())):
                    date=compact(hc[0].get_text()).replace('/','-')
                elif len(hc)==1 and date:
                    hist[date]=text(hc[0]);date=None
        history[lane]=hist
    return need(column,'コメント'),need(history,'コメント履歴')

def ability(s,entry):
    t=table(s,'table.tbl_nouryoku');out={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)!=5 or compact(c[0].get_text()) not in LANES: continue
        lane=compact(c[0].get_text())
        if racer(c[1])['registration']!=entry[lane]['registration']: raise ValueError('能力指数の選手が違う')
        bars={}
        for key,cls,n in [('lane_compatibility','cpLevel',5),('start_power','spLevel',8)]:
            seg=c[3 if key=='lane_compatibility' else 4].select('.'+cls)
            if len(seg)!=n: raise ValueError('能力バーの長さが違う')
            items=[]
            for x in seg:
                classes=x.get('class') or []
                if ('colored' in classes)==('non-colored' in classes): raise ValueError('能力バーの塗りが読めない')
                color=next((y for y in classes if y.endswith('_color')),None)
                if color is None: raise ValueError('能力バーの色が読めない')
                items.append({'color':color,'filled':'colored' in classes})
            bars[key]={'filled':sum(x['filled'] for x in items),'max':n,'segments':items}
        out[lane]={'index':number(c[2].get_text(),0,100),**bars}
    return need(out,'能力指数')

def last10(s):
    t=s.select_one('.category-waku10 table')
    if t is None: raise ValueError('枠番別過去10走の表がない')
    out={};rows=[r for r in t.find_all('tr') if r.find('td')]
    for i in range(0,len(rows)-1,2):
        a,b=cells(rows[i]),cells(rows[i+1]);lane=compact(a[0].get_text())
        if lane not in LANES or len(a)!=14 or len(b)!=10: raise ValueError('過去10走の形が違う')
        runs=[]
        for j in range(10):
            finish=compact(b[j].get_text());raw=compact(a[j+1].get_text())
            if finish in ('','-','--','―','—'): continue
            if not re.fullmatch(r'[1-6FL欠妨転落沈不失エ]+',finish): raise ValueError('着順記号が読めない: '+finish)
            course=int(raw) if raw in LANES else (int(lane) if not raw and finish!='欠' else None)
            runs.append({'runs_ago':10-j,'course':course,'finish':finish})
        out[lane]={'runs':runs,'count':len(runs),
                   'reason':None if len(runs)==10 else 'official table lists fewer than ten; reason for short history unverified',
                   'win_rate':number(a[11].get_text(),0,10),'average_st':st(a[12].get_text()),
                   'start_rank':number(a[13].get_text(),1,6)}
    return need(out,'過去10走')

def score(s):
    t=s.select_one('.tokutenhayami table') or s.select_one('table.normal')
    if t is None: raise ValueError('得点率早見の表がない')
    scores={};scenarios={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)!=10 or compact(c[0].get_text()) not in LANES: continue
        lane=compact(c[0].get_text())
        scores[lane]={'rate':number(c[1].get_text(),0,15),'rank':number(c[2].get_text(),1,100),'early_race':text(c[9])}
        scenarios[lane]=[{'finish':i,'rate':number(c[i+2].get_text(),0,15),
                          'official_class':' '.join(c[i+2].get('class') or [])} for i in range(1,7)]
    return need(scores,'得点率'),need(scenarios,'得点率早見')

def result(s,entry):
    t=table(s,'table.table_seiseki');out={}
    for r in t.find_all('tr'):
        c=cells(r)
        if len(c)>=3 and compact(c[1].get_text()) in LANES:
            lane=compact(c[1].get_text())
            out[lane]={'finish':text(c[0]),'name_time':text(c[2])}
    if set(out)!=LANES or any(compact(entry[k]['name']) not in compact(v['name_time']) for k,v in out.items()):
        raise ValueError('結果の選手名が出走表と違う')
    payouts=[]
    harai=s.select_one('.harai_area table')
    if harai:
        for r in harai.find_all('tr'):
            c=cells(r)
            if len(c)>=3 and compact(c[0].get_text())=='3連勝単式':
                combo=compact(c[1].get_text()).replace('－','-')
                amount=number(c[2].get_text().replace('円',''),0,100000000)
                if re.fullmatch(r'[1-6]-[1-6]-[1-6]',combo) and amount is not None:
                    payouts.append({'combination':combo,'yen':int(amount)})
    weather=None
    suimen=s.select_one('.suimen_area table')
    if suimen:
        try: weather=weather_table(suimen)
        except ValueError: weather=None
    return out,payouts,weather

def current_day(s,day):
    """開催日一覧の current が対象日か。合えば節の日目(1始まり)を返す。"""
    days=s.select('dd.day')
    for i,dd in enumerate(days):
        if 'current' in (dd.get('class') or []):
            month=dd.select_one('.month');item=dd.select_one('.item_day')
            if item and int(compact(item.get_text()))==int(day[8:10]) and (not month or int(compact(month.get_text()))==int(day[5:7])):
                return i+1
            return None
    return None

def course_stats(s,day,race,entry):
    if current_day(s,day) is None: raise ValueError('進入コース別成績の日付が違う')
    sel=s.select_one('select.par-select01_box')
    chosen=sel.select_one('option[selected]') if sel else None
    if not chosen or chosen.get('value')!=str(race): raise ValueError('進入コース別成績のレースが違う')
    names={}
    for box in s.select('.racer-name_box'):
        m=re.match(r'([1-6])\s*(.+)',text(box))
        if m: names[m.group(1)]=compact(m.group(2))
    if set(names)!=LANES or any(names[k]!=compact(entry[k]['name']) for k in LANES):
        raise ValueError('進入コース別成績の選手名が違う')
    out={};lane=None
    for r in table(s,'.category_shinnyu table').find_all('tr'):
        c=cells(r)
        if len(c)==10 and compact(c[0].get_text()) in LANES:
            lane=compact(c[0].get_text());out[lane]=[];c=c[1:]
        if not lane or len(c)!=9 or compact(c[0].get_text()) not in LANES: continue
        out[lane].append({'course':compact(c[0].get_text()),'entry_rate':number(c[1].get_text(),0,100),
                          'average_st':st(c[2].get_text()),
                          'finish_rates':[number(c[i].get_text(),0,100) for i in range(3,9)]})
    if set(out)!=LANES or any(len(v)!=6 for v in out.values()): raise ValueError('進入コース別成績がそろわない')
    return out

def score_ranking(s,day):
    """得点率ランキング(準優進出バトルの条件つき)。対象日が current のときだけ返す。"""
    idx=current_day(s,day)
    if idx is None: raise ValueError('得点率ランキングの日付が違う')
    title=text(s.select_one('.par-racetitle'))
    updated=re.search(r'更新日[:：]\s*(\d{4})年(\d{2})月(\d{2})日',s.get_text())
    rows=[r for r in table(s,'table.group').find_all('tr') if r.find('td')]
    out={}
    for i in range(0,len(rows)-1,2):
        main,sub=cells(rows[i]),cells(rows[i+1])
        if len(main)!=6 or len(sub)!=2: continue
        m=re.match(r'([AB][12])/(\d{4})/(\S+)\s+(.+)',text(main[1]))
        if not m: continue
        out[m.group(2)]={'rank':number(main[0].get_text(),1,100),'grade':m.group(1),'branch':compact(m.group(3)),
                         'name':clean(m.group(4)),'rate':number(main[2].get_text(),0,15),
                         'points':number(main[3].get_text(),-100,200),'deduction':number(main[4].get_text(),0,100),
                         'starts':number(main[5].get_text(),0,30),'meeting_results':compact(sub[0].get_text()),
                         'condition':text(sub[1])}
    if not out: raise ValueError('得点率ランキングが読めない')
    body=compact(s.get_text())
    return {'title':title,'day_index':idx,
            'updated':'-'.join(updated.groups()) if updated else None,'racers':out,
            'qualifying_finished':'予選最終日終了時点' in body,
            'final_day':'準優進出バトル' in title and '予選最終日終了時点' not in body}

def meet_contains(s,day):
    month=None
    for dd in s.select('dd.day'):
        m=dd.select_one('.month');item=dd.select_one('.item_day')
        if m: month=int(compact(m.get_text()))
        if item and month==int(day[5:7]) and int(compact(item.get_text()))==int(day[8:10]): return True
    return False

def pre_inspection(s,day):
    # 前検タイムのページには current 表示がないため、開催期間に対象日が含まれるかで照合する
    if not meet_contains(s,day): raise ValueError('前検タイムの開催期間に対象日がない')
    out={}
    for r in table(s,'table.group').find_all('tr'):
        c=cells(r)
        if len(c)!=7: continue
        m=re.match(r'(\d{4})/([AB][12])/(\S+)\s+(.+)',text(c[1]))
        if not m: continue
        out[m.group(1)]={'rank':number(c[0].get_text(),1,100),'name':clean(m.group(4)),
                         'motor_no':number(c[2].get_text(),1,999),'motor_2rate':number(c[3].get_text(),0,100),
                         'boat_no':number(c[4].get_text(),1,999),'boat_2rate':number(c[5].get_text(),0,100),
                         'time':number(c[6].get_text(),5,9)}
    if not out: raise ValueError('前検タイムが読めない')
    return out
