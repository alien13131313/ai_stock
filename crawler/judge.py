"""判斷規則。想改標準，改最上面的數字就好。

每個判斷回傳 {"verdict","title","why","checks"}：
  verdict: "yes" 適合 / "watch" 先觀察 / "no" 不適合
  checks:  [條件名稱, True/False/None(資料不足), 實際數字, 白話說明, 是否為必要條件]
"""
# ── 存股標準 ──────────────────────────────
LT_YEARS = 5            # 看最近幾年
LT_YIELD = 3.0          # 殖利率至少 %
LT_YIELD_TRAP = 9.0     # 高於這個 % 反而要小心
LT_ROE = 8.0            # 股東權益報酬率至少 %
LT_DEBT = 60.0          # 負債比最多 %（金融業不看）
LT_SWING = 50.0         # 單一年度獲利最多可以掉幾 %
LT_CAPITAL = 50.0       # 股本至少幾億（林恩如規則六）
# ── 當沖標準 ──────────────────────────────
DT_LOTS = 5000          # 近 5 日平均成交張數
DT_VALUE = 5.0          # 近 5 日平均成交金額（億）
DT_RANGE = 3.0          # 近 10 日平均每天高低震幅 %
DT_RATIO = 20.0         # 當沖佔成交量 %
DT_VOL = 1.0            # 近 5 日量 ÷ 前 20 日量
# ── 零股短線標準（林恩如）──────────────────
ST_VOL = 1.5            # 近 5 日量是前 20 日的幾倍才算爆量

FEE = 0.001425


def f(x, n=2):
    s = f"{x:,.{n}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def count(checks):
    return sum(c[1] is True for c in checks), sum(c[1] is not None for c in checks)


def names(checks, state):
    return "、".join(c[0] for c in checks if c[1] is state)


def finish(checks, yes_need, yes_title, watch_title, no_title, watch_need=0.5):
    ok, known = count(checks)
    key_bad = [c for c in checks if c[4] and c[1] is False]
    key_unknown = [c for c in checks if c[4] and c[1] is None]
    share = ok / known if known else 0
    if key_bad:
        v, t = "no", no_title
        why = "卡在必要條件：" + "；".join(f"{c[0]}（{c[2]}）" for c in key_bad) + "。必要條件沒過，其他條件再好也不建議。"
    elif known < len(checks) * 0.6 or key_unknown:
        v, t = "watch", "資料不足，先不要下結論"
        why = "缺少的資料：" + names(checks, None) + "。可能是剛上市，或官方資料沒有提供。"
    elif share >= yes_need:
        v, t = "yes", yes_title
        bad = names(checks, False)
        why = f"{known} 個條件過了 {ok} 個，必要條件全過。" + (f"還沒過的是：{bad}。" if bad else "")
    elif share >= watch_need:
        v, t = "watch", watch_title
        why = f"{known} 個條件過了 {ok} 個，還不夠好。沒過的是：{names(checks, False)}。"
    else:
        v, t = "no", no_title
        why = f"{known} 個條件只過了 {ok} 個。沒過的是：{names(checks, False)}。"
    return {"verdict": v, "title": t, "why": why, "ok": ok, "n": known, "checks": checks}


def long_stock(s):
    """s: build.py 整理好的單檔資料"""
    ck = []
    eps = [(y, e) for y, e in s["eps_hist"] if e is not None or y in s["loss_years"]]
    yrs = eps[-LT_YEARS:]
    bad = [y for y, e in yrs if e is None or e <= 0]
    txt = "、".join(f"{y} 年 {'虧損' if e is None else f(e) + ' 元'}" for y, e in yrs) or "沒有資料"
    ck.append(["連續賺錢", (not bad) if len(yrs) >= LT_YEARS else (False if bad else None), txt,
               f"存股是要抱很多年，所以最近 {LT_YEARS} 年每一年都要賺錢。" + (f"它在 {'、'.join(map(str, bad))} 年虧損。" if bad else ""), True])
    div = s["div_hist"][-LT_YEARS:]
    miss = [y for y, d in div if not d]
    txt = "、".join(f"{y} 年底 {f(d or 0)} 元" for y, d in div) or "沒有資料"
    ck.append(["年年配息", (not miss) if len(div) >= LT_YEARS else (False if miss else None), txt,
               f"存股靠領股息，中斷過就代表不穩。這裡看近 {LT_YEARS} 年年底時的最近年度現金股利。", True])
    y = s["yield"]
    ck.append(["殖利率夠", None if y is None else LT_YIELD <= y <= LT_YIELD_TRAP, "沒有資料" if y is None else f"{f(y)}%",
               f"殖利率是「一年股息 ÷ 股價」。至少 {f(LT_YIELD)}% 才比定存有意義；超過 {f(LT_YIELD_TRAP)}% 常常是股價大跌或一次性配息造成的，要小心。", False])
    pay = [(d / e) for (yy, d), (yy2, e) in zip(s["div_hist"][-3:], s["eps_hist"][-3:]) if yy == yy2 and d and e and e > 0]
    p = sum(pay) / len(pay) * 100 if pay else None
    ck.append(["配息沒有超過獲利", None if p is None else p <= 105, "沒有資料" if p is None else f"近 3 年平均配出獲利的 {f(p, 0)}%",
               "配出去的錢如果比賺的還多，等於在吃老本，股息很難維持。", False])
    seq = [e for _, e in yrs if e]
    drops = [(b / a - 1) * 100 for a, b in zip(seq, seq[1:]) if a > 0]
    w = min(drops) if len(drops) >= 3 else None
    ck.append(["獲利沒有大起大落", None if w is None else w >= -LT_SWING, "沒有資料" if w is None else f"最慘的一年比前一年少賺 {f(-w, 0)}%" if w < 0 else "每年都比前一年多",
               f"某一年獲利腰斬超過 {f(LT_SWING, 0)}% 的，多半是景氣循環股（像記憶體、航運），賺很多時看起來便宜，其實可能在高點。", False])
    good = [e for _, e in s["eps_hist"][-3:] if e is not None]
    now = s["eps_ttm"]
    loss_now = s["loss_now"]
    avg = sum(good) / len(good) if len(good) == 3 else None
    ck.append(["獲利沒有衰退", False if loss_now else None if now is None or avg is None else now >= avg * 0.95,
               "近四季虧損" if loss_now else "沒有資料" if now is None or avg is None else f"近四季每股賺 {f(now)} 元，前三年平均 {f(avg)} 元",
               "近四季賺的錢，不能比前三年平均明顯變少。", False])
    r = s["roe"]
    ck.append(["公司很會賺（ROE）", None if r is None else r >= LT_ROE, "沒有資料" if r is None else f"{f(r, 1)}%",
               f"ROE 是公司拿股東的錢一年能賺幾 %，至少要 {f(LT_ROE)}%。這裡用淨值比 ÷ 本益比估算。", False])
    d = s["debt"]
    ck.append(["負債不高", None if d is None else d <= LT_DEBT, ("金融業本來就高負債，不看這項" if s["fin"] else "沒有資料") if d is None else f"{f(d, 0)}%",
               f"負債佔資產的比例在 {f(LT_DEBT, 0)}% 以下，景氣差時比較撐得住。", False])
    pe, med = s["pe"], s["pe_med"]
    ck.append(["價格沒有太貴", None if pe is None or med is None else pe <= med * 1.2,
               "沒有資料" if pe is None or med is None else f"本益比 {f(pe, 1)} 倍，自己過去的中位數 {f(med, 1)} 倍",
               "本益比是「用幾年的獲利買回本」。好公司買太貴也會賠，所以拿它跟自己過去比，不超過 1.2 倍。", False])
    c = s["capital"]
    ck.append(["公司夠大", None if c is None else c >= LT_CAPITAL, "沒有資料" if c is None else f"股本 {f(c, 0)} 億",
               f"你的規則六：股本沒超過 {f(LT_CAPITAL, 0)} 億不要碰。", False])
    v = s["rev_yoy"]
    ck.append(["營收沒有衰退", None if v is None else v >= 0, "沒有資料" if v is None else f"{s['rev_ym']} 累計年增 {f(v, 1)}%",
               "今年到目前為止的營收，要比去年同期多。", False])
    ck.append(lt_trend(s))
    if s["punish"] or s["altered"]:
        ck.insert(0, ["沒有被官方警示", False, s["punish"] or s["altered"], "被處置或變更交易方法，代表交易異常或財務有狀況，不適合長抱。", True])
    return finish(ck, 0.83, "符合存股條件", "還不夠格，先觀察", "不適合存股")


def lt_trend(s):
    m = s["w100"] or s["w20"]
    nm = "100 週均線" if s["w100"] else "20 週均線（上市未滿 100 週）"
    return ["長期趨勢往上", None if m is None else s["close"] >= m, "沒有資料" if m is None else f"股價 {f(s['close'])}，{nm} {f(m)}",
            "圖上的紫色線。股價在線上，代表近兩年買的人平均是賺錢的。", False]


def long_etf(s):
    kind = s["etf_kind"]
    ck = [["不是槓桿、反向或期貨型", kind == "", kind or "一般型 ETF",
           "正 2、反 1、期貨型每天調整部位，放越久損耗越多，不能存。", True]]
    if s["code"][-1] == "B":
        ck.append(["是股票型", False, "債券型 ETF", "債券 ETF 漲跌主要看利率和匯率，靠領息為主，長期成長性比股票型低。", False])
    w = s["weeks"]
    ck.append(["上市夠久", w >= 150, "超過 3 年" if w >= 150 else f"約 {w / 52:.1f} 年", "至少看 3 年，才知道它遇到大跌時的樣子。", False])
    v = s["val5"]
    ck.append(["買賣的人夠多", v >= 0.3, f"近 5 日平均每天成交 {f(v, 2)} 億元", "成交太少的 ETF 價差大，規模太小還可能下市。至少每天 0.3 億。", True])
    r = s["ret3"]
    ck.append(["三年下來是賺的", None if r is None else r > 0, "上市未滿 3 年" if r is None else f"近 3 年股價加配息約 {f(r, 0)}%",
               "把股價漲跌和領到的配息加起來算，沒有算配息再投入。", False])
    a = s["div12"]
    ck.append(["有在配息", a > 0, f"近一年配 {f(a, 3)} 元，約 {f(a / s['close'] * 100, 1)}%" if a else "近一年沒有配息",
               "想領股息就要看這項；不配息的 ETF 會把錢留在裡面繼續投資，也不算壞事。", False])
    ck.append(lt_trend(s))
    if s["dd"] is not None:
        ck.append(["目前不在大跌中", s["dd"] > -25, f"離近 3 年最高點 {f(s['dd'], 0)}%", "跌超過 25% 時要先弄清楚原因，再決定是撿便宜還是避開。", False])
    return finish(ck, 0.8, "符合存股條件", "還不夠格，先觀察", "不適合存股")


def day_trade(s):
    ck = [["官方允許當沖", s["dt_ok"], "在當沖名單上" + ("，但暫停「先賣後買」" if s["dt_note"] else "") if s["dt_ok"] else "不在當沖名單上",
           "證交所或櫃買中心每天公布可以當沖的股票，不在名單上就不能當天買賣沖銷。", True]]
    lim = s["punish"] or s["altered"]
    ck.append(["沒有被處置", not lim, lim or "正常交易", "處置股好幾分鐘才撮合一次，還要先付全額，想跑也跑不掉。", True])
    ck.append(["成交量夠大", s["lots5"] >= DT_LOTS and s["val5"] >= DT_VALUE, f"近 5 日平均 {f(s['lots5'], 0)} 張、{f(s['val5'], 1)} 億元",
               f"當沖當天一定要賣掉，量太小會賣不到好價錢。標準是 {f(DT_LOTS, 0)} 張且 {f(DT_VALUE)} 億元以上。", True])
    cost = (FEE * 2 + s["dt_tax"]) * 100
    ck.append(["每天震幅夠大", s["range10"] >= DT_RANGE, f"近 10 日平均一天上下 {f(s['range10'], 1)}%",
               f"買賣一趟的手續費加稅約 {f(cost, 3)}%，震幅太小賺的不夠付成本。標準是 {f(DT_RANGE)}% 以上。", False])
    r = s["dt_ratio"]
    ck.append(["有其他當沖的人", None if r is None else r >= DT_RATIO, "沒有資料" if r is None else f"當沖佔成交量 {f(r, 0)}%",
               f"超過 {f(DT_RATIO, 0)}% 代表短線的人多，買賣容易成交；但也代表當天容易急拉急殺。", False])
    ck.append(["量沒有縮", s["v5"] >= DT_VOL, f"近 5 日量是前 20 日的 {f(s['v5'], 1)} 倍", "量在放大，代表市場正在注意它。", False])
    ck.append(["短線方向明確", s["close"] > s["m5"] > s["m20"], f"股價 {f(s['close'])}、5 日線 {f(s['m5'])}、20 日線 {f(s['m20'])}",
               "股價 > 5 日線 > 20 日線，表示短線偏多，先買後賣比較順。", False])
    up = s["close"] >= s["limit_ref"] * 1.095
    ck.append(["沒有漲跌停鎖死", not (up or s["close"] <= s["limit_ref"] * 0.905), f"最近一天漲跌 {f(s['chg'], 1)}%",
               "漲停或跌停時可能買不到或賣不掉，隔天也容易大開大跌。", False])
    x = finish(ck, 0.85, "適合當沖的股票類型", "條件普通，先觀察", "不適合當沖")
    x["cost_pct"] = round(cost, 4)
    return x


def short_term(s):
    ck = [["規則一：站上 20 週均線", None if s["w20"] is None else s["close"] > s["w20"],
           "沒有資料" if s["w20"] is None else f"股價 {f(s['close'])}，20 週均線 {f(s['w20'])}",
           "圖上的黃色線。在下方代表近 20 週買的人平均賠錢，一漲就容易有人賣，趨勢偏弱。", True]]
    ln = s["line_now"]
    ck.append(["規則二：突破高點連線", s["line_ok"], "近半年最高點就在最近幾天，上面沒有壓力線" if ln is None and s["line_ok"] else "畫不出連線" if ln is None else f"連線現在約 {f(ln)} 元",
               "從最高點連到最近的高點，往下斜就是壓力。股價站上去，才算有機會轉強。", False])
    ck.append(["規則三：W 底低點墊高", s["w_ok"], "找不到兩個低點" if s["w_ok"] is None else f"前低 {f(s['l1'])}，後低 {f(s['l2'])}" + ("，但之後又跌破" if s["w_broken"] else ""),
               "第二個低點比第一個高，代表有人願意用更高的價格接。", False])
    ck.append(["規則四：五日爆量且上漲", s["v5"] >= ST_VOL and s["chg5"] > 0, f"量是前 20 日的 {f(s['v5'], 1)} 倍，5 日漲跌 {f(s['chg5'], 1)}%",
               f"量要到 {f(ST_VOL)} 倍以上，而且股價是漲的，之後才賣得掉。", False])
    lim = s["punish"] or s["altered"]
    ck.append(["沒有被處置", not lim, lim or "正常交易", "處置期間撮合很慢、要先付全額，短線不要碰。", True])
    ck.append(["不會太冷門", s["val5"] >= 0.3, f"近 5 日平均每天 {f(s['val5'], 2)} 億元", "零股成交量比整張更少，太冷門會賣不掉。至少每天 0.3 億。", True])
    st = s["stops"][0] if s["stops"] else None
    risk = (st[1] / s["close"] - 1) * 100 if st else None
    ck.append(["規則五：停損不會太遠", False if st is None else risk >= -10, "已經跌破所有停損線" if st is None else f"最近的停損是{st[0]} {f(st[1])} 元，距離 {f(risk, 1)}%",
               "停損離現價超過 10%，賠一次就很傷。", False])
    return finish(ck, 0.95, "可以考慮零股短線", "還沒到時候，先觀察", "短線先不要買")
