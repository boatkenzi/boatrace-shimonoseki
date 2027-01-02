import unittest
from itertools import permutations
from collector import number,st,odds_rows,merge,COMBOS,national_tables,weather_reference,ALL,fetch_ajax
import shimonoseki as sh

def c(text='',cls=''): return {'text':str(text),'cls':cls}

class Validation(unittest.TestCase):
    def test_numbers(self):
        self.assertIsNone(number('--',0,100)); self.assertIsNone(number('101',0,100)); self.assertEqual(number('０.０',0,10),0)
        self.assertEqual(st('F.02'),'F.02'); self.assertIsNone(st('未定'))
    def test_ability_segments(self):
        def racer(k): return f"<td><span class='par-ico_kyubetu'>B1</span><span class='com-toban'>山口/{4000+k}</span><span class='com-rname'><a>選手{k}</a></span><span class='com-subinfo'>山口/山口/30</span></td>"
        rows=''
        for k in range(1,7):
            cp=''.join(f"<span class='cpLevel {c}_color {'colored' if i<3 else 'non-colored'}'></span>" for i,c in enumerate(['blue','blue','blue','yellow','pink']))
            sp=''.join(f"<span class='spLevel blue_color {'colored' if i<4 else 'non-colored'}'></span>" for i in range(8))
            rows+=f"<tr><td>{k}</td>{racer(k)}<td>55</td><td>{cp}</td><td>{sp}</td></tr>"
        entry={str(k):{'registration':str(4000+k)} for k in range(1,7)}
        x=sh.ability(sh.soup(f"<table class='tbl_nouryoku'>{rows}</table>"),entry)
        self.assertEqual(x['1']['lane_compatibility']['filled'],3);self.assertEqual(x['1']['start_power']['filled'],4)
        bad=rows.replace('cpLevel blue_color colored','cpLevel blue_color',1)
        self.assertRaises(ValueError,sh.ability,sh.soup(f"<table class='tbl_nouryoku'>{bad}</table>"),entry)
    def test_short_history_no_fabrication(self):
        rows=''
        for k in range(1,7):
            rows+="<tr><td>"+str(k)+"</td>"+"<td></td>"*10+"<td>5.00</td><td>.15</td><td>3.0</td></tr>"
            rows+="<tr>"+"<td>-</td>"*8+"<td>1</td><td>欠</td></tr>"
        x=sh.last10(sh.soup(f"<div class='category-waku10'><table>{rows}</table></div>"))
        self.assertEqual(x['5']['count'],2);self.assertEqual(x['5']['runs'][0]['course'],5);self.assertIsNone(x['5']['runs'][1]['course'])
    def test_odds_complete(self):
        rows=[]
        for i in range(20):
            r=[]
            for j in range(1,7):
                s=[k for k in range(1,7) if k!=j][i//4]; t=[k for k in range(1,7) if k not in (j,s)][i%4]
                if i%4==0:r.append(str(s))
                r.extend([str(t),'10.1'])
            rows.append(r)
        self.assertEqual(set(odds_rows(rows)),COMBOS);self.assertRaises(ValueError,odds_rows,rows[:-1])
    def test_freeze_and_missing(self):
        old={'comments':{'phase':'morning','value':'first','status':'verified'},'tilt':{'phase':'archive','value':0,'status':'verified'}}
        merge(old,{'comments':{'phase':'archive','value':'later','status':'verified'},'tilt':{'phase':'night','value':None,'status':'missing'}},'night')
        self.assertEqual(old['comments']['value'],'first');self.assertEqual(old['tilt']['value'],0)
        old={'payout':{'value':[4110],'status':'verified'}}
        merge(old,{'payout':{'value':[4110],'status':'local_only'}},'night')
        self.assertEqual(old['payout']['status'],'verified')
    def test_ajax_identity_and_field_count(self):
        html="<script>class='tab_race done selected' data-day='20270101' data-race='1' data-req='syussou'</script>"
        sh.check_ajax(html,'2027-01-01',1,'syussou')
        self.assertRaises(ValueError,sh.check_ajax,html,'2027-01-01',2,'syussou')
        self.assertEqual(len(ALL),47);self.assertNotIn('pit_report',ALL)
        self.assertIn('score_ranking',ALL);self.assertIn('expert_prediction',ALL)
    def test_ajax_sends_xhr_header_and_rejects_empty(self):
        # 公式AJAXは X-Requested-With 無しだと200で空応答になるため、ヘッダ必須。
        calls={}
        class Resp:
            ok=True;status=200
            def __init__(self,body): self.body=body
            def text(self): return self.body
        class Req:
            def __init__(self,body): self.body=body
            def get(self,url,headers=None,timeout=None):
                calls.update(url=url,headers=headers);return Resp(self.body)
        class Page:
            def __init__(self,body): self.request=Req(body)
        html="<script>class='tab_race done selected' data-day='20270101' data-race='10' data-req='syussou'</script>"
        url,_=fetch_ajax(Page(html),'2027-01-01',10,'syussou')
        self.assertIn('race=10',url)
        self.assertEqual(calls['headers']['X-Requested-With'],'XMLHttpRequest')
        self.assertRaises(ValueError,fetch_ajax,Page(''),'2027-01-01',10,'syussou')
    def test_weather_reference(self):
        self.assertEqual(weather_reference('水面気象状況（11R終了時点）',12)[0],'verified')
        self.assertEqual(weather_reference('水面気象状況（12R終了時点）',12)[0],'partial')
        self.assertEqual(weather_reference('水面気象状況（展示時点）',12)[0],'verified')
        self.assertEqual(weather_reference('展示時点不明',12)[0],'partial')
    def test_national_yen_and_finish(self):
        entry={'1':{'registration':'4544','name':'松田 大志郎'}}
        t=[{'headers':['着','枠','ボートレーサー','レースタイム'],'rows':[['１','1','4544　松田　大志郎',"1'47\"8"]]}, {'headers':['勝式','組番','払戻金','人気'],'rows':[['3連単','1-4-5','¥4,110','13'],['3連複','1=4=5','¥1,240','5']]}]
        a,b=national_tables(t,entry);self.assertEqual(a['1']['finish'],'1');self.assertEqual(b,[{'combination':'1-4-5','yen':4110}])
        t[0]['rows'][0][2]='4545 松田 大志郎';self.assertRaises(ValueError,national_tables,t,entry)

class ReliabilityTests(unittest.TestCase):
    def test_odds_retry_then_success(self):
        from unittest import mock
        import collector as c
        with mock.patch.object(c,'read_national_odds',side_effect=[ValueError('odds rows not 20'),None]) as m, mock.patch.object(c.time,'sleep'):
            c.national_odds(None,{},'2026-12-31',1,'live',{})
        self.assertEqual(m.call_count,2)

    def test_odds_retry_gives_up(self):
        from unittest import mock
        import collector as c
        with mock.patch.object(c,'read_national_odds',side_effect=ValueError('x')) as m, mock.patch.object(c.time,'sleep'):
            with self.assertRaises(ValueError): c.national_odds(None,{},'2026-12-31',1,'live',{})
        self.assertEqual(m.call_count,3)

    def test_prefetch_is_frozen_against_after_race_values(self):
        import collector as c
        v=lambda x,ph,s='verified':{'status':s,'value':x,'phase':ph}
        old=c.merge({'score_rate':v('前日','prefetch')},{'score_rate':v('レース後','archive')},'archive')
        self.assertEqual(old['score_rate']['value'],'前日')
        old=c.merge({'score_rate':v(None,'prefetch','missing')},{'score_rate':v('当日','archive')},'archive')
        self.assertEqual(old['score_rate']['value'],'当日')

    def test_morning_replaces_prefetch_but_stays_frozen(self):
        import collector as c
        v=lambda x,ph:{'status':'verified','value':x,'phase':ph}
        old=c.merge({'comments':v('先取り','prefetch')},{'comments':v('朝','morning')},'morning')
        self.assertEqual(old['comments']['value'],'朝')
        old=c.merge(old,{'comments':v('夕方','archive')},'archive')
        self.assertEqual(old['comments']['value'],'朝')


K="""19KBGN
   1R       サンライズＶ                 H1800m  雨　  風  無風　 0m  波　  1cm
  着 艇 登番 　選　手　名　　ﾓｰﾀｰ ﾎﾞｰﾄ 展示 進入 ｽﾀｰﾄﾀｲﾐﾝｸ ﾚｰｽﾀｲﾑ 差し　　　
  01  2 4709 岡　村　　将　也 23  120  6.72   2    0.10     1.47.0
  02  1 5382 山　下　　心　一 51  114  6.82   1    0.18     1.49.2
  F   3 5271 杉　山　　太　陽 56  125  6.75   3   F0.01      .  . 
19KEND
"""

class ExtraItemTests(unittest.TestCase):
    def test_parse_results_and_techniques(self):
        import stats
        rows=stats.parse_results(K,'2026-12-30')
        self.assertEqual(rows,[['2026-12-30','19','1','差し','5382:2:0.18','4709:1:0.10','5271:F:F0.01','','','']])
        v=stats.venue_stats(rows,'2026-12-31')
        self.assertEqual(v['courses']['2']['winning_techniques'],{'差し':1}); self.assertEqual(v['courses']['3']['starts'],0)
        r=stats.racer_stats(rows,'2026-12-31',['5382','5271'])
        self.assertEqual(r['5382']['1']['lost_to'],{'差し':1}); self.assertEqual(r['5271']['3']['fl'],1)
    def test_no_result_lookahead(self):
        import stats
        rows=stats.parse_results(K,'2026-12-31')
        self.assertEqual(stats.venue_stats(rows,'2026-12-31')['races'],0)
        self.assertEqual(stats.racer_stats(rows,'2026-12-31',['5382']),{'5382':{}})
    def test_history_round_trip(self):
        import stats,tempfile
        rows=stats.parse_results(K,'2026-12-30')
        with tempfile.TemporaryDirectory() as d:
            stats.save(rows,d); self.assertEqual(stats.load(d),rows)
    def test_program_line(self):
        import extras
        t='19BBGN\n　１Ｒ  サンライズＶ          Ｈ１８００ｍ\n1 4566塩田北斗39福岡54A1 6.69 43.10 6.77 47.89 40 25.60151 31.33 1 5522      10\n19BEND'
        self.assertEqual(extras.parse_program(t)['1']['1'],{'registration':'4566','weight':54.0,'motor_no':40,'boat_no':151,'boat_2rate':31.33})
    def test_rank_ties_and_missing(self):
        import extras
        self.assertEqual(extras.rank({'1':6.7,'2':6.6,'3':6.7,'4':None},False),{'1':2,'2':1,'3':2})
    def test_roster_mismatch_rejected(self):
        import extras
        with self.assertRaises(ValueError): extras.extra_rates({'program':{'1':{'1':{'registration':'1'}}},'open_api':None},1,{'1':{'registration':'2'}})


def api_doc(course=None):
    ks='123456'
    return {'programs':{'stadiums':{'19':{'races':{'1':{'racers':{k:{'number':4000+int(k)} for k in ks},'preview':{'racers':{k:{'course_number':int(k),'start_timing_source':'F.01' if k=='2' else '.1'+k,'exhibition_time':6.7,'tilt_adjustment':0,'parts':[]} for k in ks}}}}}}}}

class BackupTests(unittest.TestCase):
    entry={k:{'registration':str(4000+int(k)),'name':'x'} for k in '123456'}
    def run_backup(self,f):
        import collector as c,extras
        return extras.backup_exhibition(f,{'open_api':api_doc()},1,'archive',c.field,st)
    def test_fills_only_gaps(self):
        f={'entry':{'value':self.entry},'exhibition_time':{'status':'verified','value':'公式'},'tilt':{'status':'missing','value':None}}
        done=self.run_backup(f)
        self.assertNotIn('exhibition_time',done);self.assertEqual(f['exhibition_time']['value'],'公式')
        self.assertEqual(f['tilt']['status'],'backup');self.assertEqual(f['exhibition_st']['value']['2'],st('F.01'));self.assertIn('Open API',f['tilt']['detail'])
    def test_official_value_replaces_backup(self):
        f={'entry':{'value':self.entry}};self.run_backup(f)
        merge(f,{'tilt':{'status':'verified','value':'公式','phase':'archive'}},'archive');self.assertEqual(f['tilt']['value'],'公式')
        merge(f,{'exhibition_time':{'status':'missing','value':None,'phase':'archive'}},'archive');self.assertEqual(f['exhibition_time']['status'],'backup')
    def test_roster_mismatch_not_used(self):
        e=dict(self.entry,**{'1':{'registration':'9999','name':'x'}});self.assertEqual(self.run_backup({'entry':{'value':e}}),[])
    def test_fixed_races(self):
        import extras
        t='19BBGN\n　３Ｒ  サンライズＸ          Ｈ１８００ｍ\n　４Ｒ  サンライズＹ 進入固定 Ｈ１８００ｍ\n19BEND'
        self.assertEqual(extras.fixed_races(t),{'3':False,'4':True})
    def test_propeller_marks(self):
        import collector as c
        rows=[{'reg':str(4000+int(k)),'head':'枠 プロペラ','cells':[k,'','名','52.0kg','6.70','0.0','新' if k=='3' else ' ','','']} for k in '123456']
        m=c.propeller_marks(rows,self.entry);self.assertEqual([k for k in m if m[k]['mark']=='新'],['3'])
        with self.assertRaises(ValueError): c.propeller_marks(rows[:5],self.entry)


class WindTests(unittest.TestCase):
    def test_relation_matches_official_labels(self):
        import wind
        self.assertEqual([wind.RELATION[k] for k in ('北西','東','南')],['右横風','追い風','向い風']);self.assertEqual(len(wind.RELATION),9)
    def test_parse(self):
        import wind
        t="19KBGN\n   1R       予選　　　　                 H1800m  晴　  風  北西　 6m  波　  6cm\n  12R       優勝戦　　　                 H1200m  曇り  風  無風　 0m  波　  0cm\n19KEND"
        self.assertEqual(wind.parse(t,'2026-12-31'),[['2026-12-31','1','晴','北西','6','6'],['2026-12-31','12','曇り','無風','0','0']])
    def test_label_mismatch_rejected(self):
        import wind
        t=wind.table([['2026-12-01','19',str(i),'逃げ']+[f'{4000+c}:{c}:0.10' for c in range(1,7)] for i in range(1,13)],[['2026-12-01',str(i),'晴','北西','6','3'] for i in range(1,13)],'2027-01-01')
        self.assertEqual(wind.match(t,{'direction':'北西(右横風)','wind':'6m'})['relation'],'右横風');self.assertEqual(wind.match(t,{'direction':'無風(無 風)','wind':'0m'})['relation'],'無風')
        with self.assertRaises(ValueError): wind.match(t,{'direction':'北西(追い風)','wind':'6m'})

class ScratchTests(unittest.TestCase):
    def f(self,blank='',empty='',hole=None):
        c={k:(None if set(k.split('-'))&set(empty) else 10.0) for k in COMBOS}
        if hole: c[hole]=None
        return {'exhibition_time':{'value':{k:None if k in blank else 6.8 for k in '123456'}},'odds':{'value':{'combinations':c}}}
    def test_found_and_none(self):
        import scratch
        self.assertEqual(scratch.find(self.f('6','6'))[0],['6']);self.assertEqual(scratch.find(self.f())[0],[])
    def test_unclear_is_not_guessed(self):
        import scratch
        for x in (self.f('123456'),self.f('2',''),self.f('','2'),self.f('','','1-2-3'),{}):
            with self.assertRaises(ValueError): scratch.find(x)
    def test_result_wins(self):
        import scratch,collector as c
        f=self.f('2','');f['result']={'value':{k:{'finish':'欠' if k=='2' else k} for k in '123456'}};c.set_scratched(f,'archive');self.assertEqual((f['scratched']['value'],f['scratched']['status']),(['2'],'derived'))

class LegTests(unittest.TestCase):
    def test_mark_conversion(self):
        # ico_1=◎ 2=○ 3=× 4=△ (唐津とは3・4が逆)
        leg={k:{'dash_mark_code':1,'stretch_mark_code':3,'turn_mark_code':4} for k in '123456'}
        self.assertEqual(sh.leg_evaluation(leg)['1'],{'出足':'◎','伸足':'×','回足':'△'})
        leg['1']['dash_mark_code']=9
        with self.assertRaises(ValueError): sh.leg_evaluation(leg)
    def test_exhibition_rating_is_missing_with_reason(self):
        import collector as c
        self.assertIn('exhibition_rating',ALL)
        d={};c.failure(d,['exhibition_rating'],'url','archive','下関公式に展示評価の欄がない')
        self.assertEqual((d['exhibition_rating']['status'],d['exhibition_rating']['value']),('missing',None))

def ranking_doc():
    ranking={str(5000+i):{'rate':round(9.0-0.2*i,2),'rank':i+1,'starts':5,'points':round((9.0-0.2*i)*5,1)} for i in range(30)}
    ranking['4001']={'rate':7.0,'rank':10,'starts':5,'points':35}
    ranking['4002']={'rate':5.8,'rank':20,'starts':5,'points':29}
    ranking['4003']={'rate':3.0,'rank':40,'starts':5,'points':15}
    for k in '456': ranking['400'+k]={'rate':6.0,'rank':18,'starts':5,'points':30}
    scen={'1':[{'finish':i,'rate':r} for i,r in enumerate([8,7.6,7.3,7.0,6.7,6.4],1)],
          '2':[{'finish':i,'rate':r} for i,r in enumerate([7,6.6,6.2,5.9,5.6,5.3],1)],
          '3':[{'finish':i,'rate':r} for i,r in enumerate([4.2,3.9,3.6,3.3,3.0,2.8],1)]}
    for k in '456': scen[k]=[{'finish':i,'rate':r} for i,r in enumerate([7.5,7.1,6.8,6.5,6.2,6.0],1)]
    entries={r:{k:str(4000+int(k)) if r==1 else str(6000+r*10+int(k)) for k in '123456'} for r in range(1,13)}
    entries[10]['1']='4002'
    return entries,ranking,scen

class ScoringTests(unittest.TestCase):
    def test_battle_labels_final_day(self):
        import scoring
        entries,ranking,scen=ranking_doc()
        v=scoring.battle(1,entries,ranking,scen,True)
        self.assertEqual(v['stage'],'予選最終日');self.assertEqual(v['boats']['1']['border_rate'],6.0)
        self.assertEqual(v['boats']['1']['label'],'安全圏')
        self.assertEqual((v['boats']['2']['label'],v['boats']['2']['races_left_today'],v['boats']['2']['needed_points']),('勝負駆け',[1,10],13))
        self.assertEqual(v['boats']['3']['label'],'届かない')
    def test_battle_labels_not_final(self):
        import scoring
        entries,ranking,scen=ranking_doc()
        v=scoring.battle(1,entries,ranking,scen,False)
        self.assertEqual(v['boats']['2']['label'],'今日の着順しだいで線の上')
    def test_set_battle_crosscheck(self):
        import collector as c
        entries,ranking,scen=ranking_doc()
        doc={'date':'2027-01-01','races':{str(r):{'fields':{'entry':{'value':{k:{'registration':v} for k,v in e.items()}}}} for r,e in entries.items()}}
        f=doc['races']['1']['fields']
        f['qualification_scenarios']={'value':scen}
        f['score_rate']={'value':{k:{'rate':ranking[entries[1][k]]['rate']} for k in '123456'}}
        rank={'racers':ranking,'qualifying_finished':False,'final_day':True,'updated':'2026-12-31'}
        c.set_battle(doc,1,rank,'morning')
        self.assertEqual(f['qualification_battle']['status'],'derived')
        f2=dict(f);f2.pop('qualification_battle');doc['races']['1']['fields']=f2
        f2['score_rate']={'value':{k:{'rate':1.0} for k in '123456'}}
        c.set_battle(doc,1,rank,'morning')
        self.assertEqual(f2['qualification_battle']['status'],'missing')

class FormTests(unittest.TestCase):
    def test_period_stats_no_lookahead(self):
        import collector as c,form,stats
        k="19KBGN\n   1R       サンライズＶ                 H1800m  雨　  風  無風　 0m  波　  1cm\n  着 艇 登番 　選　手　名　　ﾓｰﾀｰ ﾎﾞｰﾄ 展示 進入 ｽﾀｰﾄﾀｲﾐﾝｸ ﾚｰｽﾀｲﾐﾝｸ ﾚｰｽﾀｲﾑ 差し\n  01  1 5382 山　下　　心　一 51  114  6.82   1    0.18     1.49.2\n  02  2 4709 岡　村　　将　也 23  120  6.72   2    0.10     1.47.0\n19KEND\n"
        rows=stats.parse_results(k,'2026-12-30')+stats.parse_results(k,'2027-01-01')
        f={'entry':{'value':{x:{'registration':r} for x,r in zip('123456',['5382','4709','4003','4004','4005','4006'])}}}
        form.apply(f,rows,'2027-01-01','19','morning',c.field,c.failure)
        v=f['period_stats'];self.assertEqual(v['status'],'derived')
        self.assertEqual(v['value']['1']['1か月']['starts'],1);self.assertEqual(v['value']['1']['当地1年']['win_rate'],100.0)

if __name__=='__main__': unittest.main()
