"""勝負駆け。公式の得点率ランキング(全選手)と公式の得点率早見から計算する。

大村版は点数表から早見も自作するが、唐津・下関は公式の得点率早見
(qualification_scenarios)がレースごとに公開されているため、それを使い、
18位の得点率を準優の線とみなして勝負駆けだけを足す。
線は他の選手の結果で動くため、条件は目安。
"""
import math

BORDER=18  # 準優勝戦3レース分。節によって変わることがある。

def border_rate(ranking, border=BORDER):
    r=sorted((x['rate'] for x in ranking.values() if x.get('rate') is not None),reverse=True)
    return r[border-1] if len(r)>=border else None

def battle(race, entries, ranking, scenarios, final):
    """entries: {レース: {艇番: 登録番号}} 当日全レース
    ranking: {登録番号: {rate, rank, starts, points}} 公式得点率ランキング
    scenarios: {艇番: [{finish, rate}]} 公式得点率早見
    final: 予選最終日と確認できたときだけ True
    """
    line=border_rate(ranking)
    if line is None: raise ValueError('得点率ランキングに18位までの得点率がない')
    boats={}
    for k,reg in entries[race].items():
        x=ranking.get(reg) or {}
        scen=scenarios.get(k) or []
        today=sorted(r for r,e in entries.items() if reg in e.values() and r>=race)
        b={'rate':x.get('rate'),'rank':x.get('rank'),'races_left_today':today,
           'border_rate':line,'needed_points':None,'label':'計算できない','condition':''}
        rates=[y.get('rate') for y in scen]
        if x.get('rate') is not None and x.get('starts') is not None and x.get('points') is not None and len(rates)==6 and all(v is not None for v in rates):
            n,total,m=int(x['starts']),x['points'],len(today)
            # 今日の残り全レースを終えた時点で線に届くのに要る合計点(線は固定とみなす目安)
            b['needed_points']=max(0,math.ceil(round(line*(n+m)-total,6)))
            ok=[y['finish'] for y in scen if y['rate']>=line]
            if len(ok)==6: b.update(label='安全圏',condition='このレース完走すれば線の上')
            elif not ok: b.update(label='届かない',condition='このレース1着でも線に届かない')
            else: b.update(label='勝負駆け',condition=f"{max(ok)}着以内")
            if m>1: b['condition']+=f"(今日あと{m}走で合計{b['needed_points']}点が目安)"
            # 最終日と確認できない日は翌日以降で挽回できるため、言い切らない。
            if not final:
                b['label']={'安全圏':'今日は線の上を保てる','勝負駆け':'今日の着順しだいで線の上',
                            '届かない':'今日中は線に届かない'}.get(b['label'],b['label'])
        boats[k]=b
    return {'stage':'予選最終日' if final else '予選の途中(目安)','border':BORDER,'boats':boats}
