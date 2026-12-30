"""把 cache/ 的資料算成指標與判斷，輸出網站要用的 public/。

用法：python crawler/build.py [--no-news]
"""
import glob
import os
import re
import shutil
import statistics
import sys
from datetime import date, datetime, timedelta, timezone

import judge
import news
from fetch import C, PE_YEARS, ROOT, TOTAL_WEEKS, load, num, save

OUT = os.path.join(ROOT, "public")
NEWS_TOP = 300          # 每天抓新聞的檔數（成交金額最大的前幾名，加上名單與自選）


def roc(s):
    """1151230、115/12/30、115年12月30日 → date"""
    m = re.fullmatch(r"(\d{2,3})\D?(\d{2})\D?(\d{2})\D?", str(s).strip())
    return date(int(m[1]) + 1911, int(m[2]), int(m[3])) if m else None


def roc_or_ad(s):
    """20261229 → date"""
    return date(int(s[:4]), int(s[4:6]), int(s[6:8])) if s and len(s) == 8 else None


def rows(name, i=0):
    """rwd 格式 → 列表"""
    j = load(f"{C}/day/{name}.json", {})
    if isinstance(j, dict) and "tables" in j:
        return j["tables"][i]["data"] if len(j["tables"]) > i else []
    return j.get("data", []) if isinstance(j, dict) else j


def dicts(name):
    j = load(f"{C}/day/{name}.json", [])
    return [{k.strip(): v for k, v in r.items()} for r in j] if isinstance(j, list) else []


def g(r, *keys):
    for k in keys:
        if r.get(k) not in (None, ""):
            return r[k]


CODE = ("公司代號", "SecuritiesCompanyCode", "Code")


def adjustments():
    """分割、減資、面額變更、配股：讓前後股價可以比較。現金股利不調整（和一般看盤軟體的預設相同）。"""
    adj, divs, split = {}, {}, {}
    ex = {m: [r for p in sorted(glob.glob(f"{C}/ex/{m}_*.json")) for r in load(p)] + rows(f"ex_{m}") for m in ("twse", "tpex")}
    ex = {m: list({(r[0].strip(), r[1].strip()): r for r in v}.values()) for m, v in ex.items()}     # 同一筆只算一次
    for n in ("red_twse", "par_twse", "red_tpex", "par_tpex"):
        for r in rows(n):
            d, p, q = roc(r[0]), num(r[3]), num(r[4])
            if d and p and q:
                adj.setdefault(r[1].strip(), {})[d] = q / p
                if n.startswith("par"):
                    split.setdefault(r[1].strip(), {})[d] = q / p
    for r in rows("etfsplit_twse"):
        d, p, q = roc(r[0]), num(r[4]), num(r[5])
        if d and p and q:
            adj.setdefault(r[1].strip(), {})[d] = split.setdefault(r[1].strip(), {})[d] = q / p
    for r in ex["twse"]:
        c, d, p, q, v = r[1].strip(), roc(r[0]), num(r[3]), num(r[4]), num(r[5])
        if d and p and q:
            if "權" in r[6]:
                adj.setdefault(c, {}).setdefault(d, q / p)
            if v:       # 證交所的「權息」只給合計，拆不出現金和配股
                divs.setdefault(c, []).append((d, v, {"息": "現金", "權": "除權"}.get(r[6].strip(), "權息合計"), p))
    for r in ex["tpex"]:
        c, d, p, q = r[1].strip(), roc(r[0]), num(r[3]), num(r[4])
        if d and p and q:
            if (num(r[5]) or 0) > 0:
                adj.setdefault(c, {}).setdefault(d, q / p)
                divs.setdefault(c, []).append((d, num(r[5]), "除權", p))
            if (num(r[6]) or 0) > 0:
                divs.setdefault(c, []).append((d, num(r[6]), "現金", p))
    return adj, {c: sorted(v, key=lambda x: x[0]) for c, v in divs.items()}, split


def dividend_table(ev, sp, a, adj):
    """[除息日, 每股金額(換算成現在的股數), 種類, 除息前股價, 填息天數]。填息天數：None 太久以前算不出來，-1 還沒填息"""
    out = []
    for d, v, kind, p in ev:
        k = _prod(x for e, x in sp.items() if e > d)
        fill = None
        if a[0][0] <= d and kind == "現金":
            goal = p * _prod(x for e, x in adj.items() if e > d)
            fill = next(((r[0] - d).days for r in a if r[0] >= d and r[4] >= goal * 0.9999), -1)
        out.append([str(d), round(v * k, 4), kind, r2(p * k), fill])
    return out[::-1]


def upcoming(end):
    up = {}
    for r in dicts("pre_twse"):
        up[g(r, "Code")] = (roc(r["Date"]), num(r.get("CashDividend")), r["Exdividend"])
    for r in dicts("pre_tpex"):
        up[g(r, *CODE)] = (roc(r["ExRrightsExDividendDate"]), num(r.get("CashDividend")), r["ExRrightsExDividend"])
    return {c: [str(d), v or None, k] for c, (d, v, k) in up.items() if d and d > end}


def pivots(a, k, high):
    out = []
    for i in range(k, len(a) - 2):
        w = a[max(0, i - k): i + k + 1]
        if a[i] == (max(w) if high else min(w)) and (not out or i - out[-1] > k):
            out.append(i)
    return out


def mean(x):
    return sum(x) / len(x)


def restrict(end):
    """處置股、變更交易方法"""
    pun, alt = {}, {}
    for n in ("punish_twse", "punish_tpex"):
        for r in dicts(n):
            c, p = g(r, *CODE), g(r, "DispositionPeriod") or ""
            ds = [roc(x) for x in re.split(r"[~～]", p)]
            if c and len(ds) == 2 and ds[1] and ds[1] > end:
                pun[c] = f"處置期間 {ds[0]:%m/%d} 到 {ds[1]:%m/%d}"
    for r in dicts("cmode_twse") + dicts("cmode_tpex"):
        c = g(r, *CODE)
        if c and c not in pun:
            alt[c] = "變更交易方法（要先付全額）"
    return pun, alt


def etf_kind(code, name):
    if code[-1] == "L" or "正2" in name:
        return "槓桿型（正 2）"
    if code[-1] == "R" or "反1" in name:
        return "反向型（反 1）"
    if code[-1] == "U" or name.startswith("期") or "VIX" in name:
        return "期貨型"
    return ""


def load_prices(adj, end):
    px, nm, mk = {}, {}, {}
    start = end - timedelta(end.weekday() + 7 * (TOTAL_WEEKS - 1))
    for m in ("twse", "tpex"):
        for p in sorted(glob.glob(f"{C}/px/{m}_*.json")):
            d = date.fromisoformat(p[-15:-5])
            if not start <= d <= end:   # 太舊的、還沒抓齊的都不用
                continue
            for c, r in load(p).items():
                nm[c], mk[c] = r[5], m
                if None not in r[:4] and r[3] > 0:
                    px.setdefault(c, []).append([d, *r[:4], (r[4] or 0) / 1000])
    for c, ev in adj.items():
        for d, k in ev.items():
            for r in px.get(c, []):
                if r[0] < d:
                    r[1:5] = [x * k for x in r[1:5]]
                    r[5] /= k
    return px, nm, mk


def technical(a, end):
    """a: [[日期,開,高,低,收,張數]]（已調整）"""
    first_daily = end - timedelta(end.weekday() + 7 * 25)
    day = [r for r in a if r[0] >= first_daily]
    if len(day) < 25 or day[-1][0] != end:
        return None
    wk = {}
    for r in a:
        wk[r[0] - timedelta(r[0].weekday())] = r[4]
    ks, weeks, d, last = sorted(wk), [], None, None
    d = ks[0]
    while d <= ks[-1]:                       # 停牌的週沿用前一週
        last = wk.get(d, last)
        weeks.append((d, last))
        d += timedelta(7)
    wc = [x[1] for x in weeks]
    O, H, L, K, V = ([r[i] for r in day] for i in range(1, 6))
    n, cl = len(day), K[-1]
    s = {"day": day, "wk": weeks, "close": cl, "weeks": len(wc),
         "w20": mean(wc[-20:]) if len(wc) >= 20 else None, "w100": mean(wc[-100:]) if len(wc) >= 100 else None,
         "m5": mean(K[-5:]), "m20": mean(K[-20:]), "chg": (cl / K[-2] - 1) * 100, "limit_ref": K[-2],
         "chg5": (cl / K[-6] - 1) * 100, "lots5": mean(V[-5:]), "val5": mean([v * k for v, k in zip(V[-5:], K[-5:])]) / 1e5}
    base = mean(V[-25:-5])
    s["v5"] = s["lots5"] / base if base else 0
    s["range10"] = mean([(H[i] - L[i]) / K[i - 1] * 100 for i in range(n - 10, n)])
    # 規則二：最高點 → 最近的高點
    p = max(range(n), key=H.__getitem__)
    s.update(line=None, line_now=None, line_ok=False)
    if p >= n - 5:
        s["line_ok"] = True
    else:
        q = [i for i in pivots(H, 3, True) if i > p + 3]
        q = q[-1] if q else max(range(p + 4, n - 1), key=H.__getitem__) if p + 4 < n - 1 else None
        if q:
            k = (H[q] - H[p]) / (q - p)
            s["line"], s["line_now"] = [p, H[p], q, H[q]], H[p] + k * (n - 1 - p)
            s["line_ok"] = cl > s["line_now"]
    # 規則三：最近兩個低點
    lo = pivots(L, 4, False)
    s.update(w_ok=None, w_broken=False, l1=None, l2=None, lows=None)
    if len(lo) >= 2:
        i, j = lo[-2:]
        s["l1"], s["l2"], s["lows"] = L[i], L[j], [i, j]
        s["w_broken"] = min(L[j:]) < L[j]
        s["w_ok"] = L[j] > L[i] and not s["w_broken"]
    # 規則五：停損（只留現價下方的，近的在前）
    grn = next((r for r in reversed(day[:-1]) if r[4] < r[1]), None)
    st = [("前一根綠 K 低點", grn[3] if grn else None), ("日 20 均線", s["m20"]), ("20 週均線", s["w20"])]
    s["stops"] = sorted(([a_, b] for a_, b in st if b and b < cl), key=lambda x: -x[1])
    full = [r[4] for r in a]
    s["dd"] = (cl / max(full) - 1) * 100 if len(wc) >= 100 else None
    s["ret_px"] = full[0] if len(wc) >= 150 else None
    return s


def explain(s):
    """趨勢圖白話講解"""
    f, out, cl = judge.f, [], s["close"]
    if s["w20"]:
        w = [x[1] for x in s["wk"]]
        prev = mean(w[-23:-3]) if len(w) >= 23 else None
        up = "" if prev is None else ("，而且" if cl > s["w20"] else "，不過") + "線正在往上" if s["w20"] > prev * 1.002 else ("，但" if cl > s["w20"] else "，而且") + "線正在往下" if s["w20"] < prev * 0.998 else "，線走平"
        out.append(["黃線（20 週均線）", f"股價 {f(cl)} 在黃線 {f(s['w20'])} 的{'上' if cl > s['w20'] else '下'}方{up}。" +
                    ("近 20 週買的人平均賺錢，趨勢偏強。" if cl > s["w20"] else "近 20 週買的人平均賠錢，漲上去容易遇到想解套的人賣出。")])
    if s["w100"]:
        out.append(["紫線（100 週均線）", f"紫線在 {f(s['w100'])}。" + ("股價在上方，長期趨勢還是往上。" if cl > s["w100"] else "股價在下方，長期趨勢偏弱，存股的人要更小心。")])
    if s["line"]:
        p, hp, q, hq = s["line"]
        dd = [s["day"][i][0] for i in (p, q)]
        if s["line_ok"]:
            t = f"股價已站上這條線（約 {f(s['line_now'])}），壓力變小，有機會轉強。如果又跌回線下，就是假突破。"
        else:
            t = f"股價還在線下（約 {f(s['line_now'])}），每次漲到這附近容易被賣下來，等站上去再說。"
        out.append(["虛線（高點連線）", f"從 {dd[0]:%m/%d} 的 {f(hp)} 連到 {dd[1]:%m/%d} 的 {f(hq)}。{t}"])
    elif s["line_ok"]:
        out.append(["高點連線", "近半年最高點就在最近五天內，上面暫時沒有壓力線。但創新高後追買，拉回的風險也比較大。"])
    if s["lows"]:
        d1, d2 = (s["day"][i][0] for i in s["lows"])
        t = "低點墊高，像爬升的 W 底。" if s["w_ok"] else "但之後又跌破第二個低點，W 底失敗。" if s["w_broken"] else "低點沒有墊高，還不是爬升的 W 底。"
        out.append(["兩個圈圈（W 底）", f"{d1:%m/%d} 低點 {f(s['l1'])}，{d2:%m/%d} 低點 {f(s['l2'])}，{t}"])
    v = s["v5"]
    out.append(["下方柱子（成交量）", f"近 5 日平均量是之前 20 日的 {f(v, 1)} 倍，" +
                ("爆量" if v >= judge.ST_VOL else "量縮" if v < 0.8 else "和平常差不多") + f"，5 日漲跌 {f(s['chg5'], 1)}%。" +
                ("有量又上漲，買盤積極。" if v >= judge.ST_VOL and s["chg5"] > 0 else "爆量卻下跌，代表很多人在賣。" if v >= judge.ST_VOL else "")])
    return out


def main():
    end = date.fromisoformat(load(f"{C}/end.json"))
    adj, divs, split = adjustments()
    up = upcoming(end)
    px, nm, mk = load_prices(adj, end)
    pun, alt = restrict(end)

    info = {}
    for r in dicts("info_twse"):
        info[g(r, *CODE)] = (r["公司簡稱"], r["產業別"], num(r["實收資本額"]))
    for r in dicts("info_tpex"):
        info[g(r, *CODE)] = (r["CompanyAbbreviation"], r["SecuritiesIndustryCode"], num(r["Paidin.Capital.NTDollars"]))
    rev, debt = {}, {}
    for r in dicts("rev_twse") + dicts("rev_tpex"):
        ym = r["資料年月"]
        rev[g(r, *CODE)] = (num(r["累計營業收入-前期比較增減(%)"]), f"{int(ym[:-2]) + 1911} 年 1～{int(ym[-2:])} 月")
    for r in dicts("bal_twse") + dicts("bal_tpex"):
        a, b = num(g(r, "資產總計", "資產總額")), num(g(r, "負債總計", "負債總額"))
        if a and b is not None:
            debt[g(r, *CODE)] = b / a * 100
    dt, dt_day = {}, {}
    for n in ("dt_twse", "dt_tpex"):
        dt_day[n[3:]] = roc_or_ad(load(f"{C}/day/{n}.json", {}).get("date"))
        for r in rows(n, 1):
            dt[r[0].strip()] = (r[2].strip(), (num(r[3]) or 0) / 1000)

    years = list(range(end.year - PE_YEARS, end.year))
    snap = {y: {**load(f"{C}/pe/twse_{y}.json", {}), **load(f"{C}/pe/tpex_{y}.json", {})} for y in years}
    now = {}
    for r in rows("pe_twse"):
        c, y = num(r[2]), num(r[3])
        now[r[0].strip()] = [c, num(r[5]), y, num(r[6]), c * y / 100 if c and y is not None else None]
    pe_day = roc(((load(f"{C}/day/pe_tpex.json", {}).get("tables") or [{}])[0]).get("date") or "")
    for r in rows("pe_tpex"):
        now[r[0].strip()] = [None, num(r[2]), num(r[5]), num(r[6]), num(r[3])]
    if len(now) < 1000 or len(dt) < 1000 or len(info) < 1000:
        sys.exit(f"資料不完整（本益比 {len(now)}、當沖 {len(dt)}、公司 {len(info)}），不更新網站")

    ann = load(f"{C}/ann.json", {})
    for r in dicts("ann_twse") + dicts("ann_tpex"):
        c, d, t = g(r, *CODE), roc(g(r, "發言日期", "Date") or ""), g(r, "主旨", "Subject")
        if c and d and t:
            t = re.sub(r"\s+", "", t)
            L_ = ann.setdefault(c, [])
            if not any(x["t"] == t and x["d"] == str(d) for x in L_):
                L_.append({"t": t, "d": str(d)})
    old = str(end - timedelta(news.KEEP_DAYS))
    ann = {c: v for c, v in ((c, sorted((x for x in v if x["d"] >= old), key=lambda x: x["d"], reverse=True)[:12]) for c, v in ann.items()) if v}
    save(f"{C}/ann.json", ann)

    res = {}
    for c, a in px.items():
        etf = c.startswith("00")
        if not etf and c not in info:
            continue
        s = technical(a, end)
        if not s:
            continue
        name = nm[c] if etf else info[c][0]
        s.update(code=c, name=name, etf=etf, market="上市" if mk[c] == "twse" else "上櫃",
                 punish=pun.get(c), altered=alt.get(c), dt_ok=c in dt, dt_note=dt.get(c, ("", 0))[0],
                 dt_ratio=None, dt_tax=0.001 if etf else 0.0015)
        # 當沖統計可能還是前一天的，要除以同一天的成交量
        vol = next((r[5] for r in s["day"] if r[0] == dt_day[mk[c]]), 0)
        if c in dt and vol:
            s["dt_ratio"] = min(100, dt[c][1] / vol * 100)
        if etf:
            dv = [x[:2] for x in divs.get(c, []) if x[2] == "現金"]
            ev = adj.get(c, {})
            # 分割前配的息要換算成現在的單位
            dv = [(d, v * _prod(k for e, k in ev.items() if e > d)) for d, v in dv]
            s["etf_kind"] = etf_kind(c, name)
            s["div12"] = sum(v for d, v in dv if d > end - timedelta(365))
            p0 = s["ret_px"]
            s["ret3"] = ((s["close"] + sum(v for d, v in dv if d > a[0][0])) / p0 - 1) * 100 if p0 else None
            lt = judge.long_etf(s)
        else:
            eh, dh, loss, pes = [], [], [], []
            for y in years:
                r = snap[y].get(c)
                if not r:
                    continue
                e = r[0] / r[1] if r[0] and r[1] else None
                eh.append((y, e))
                if e is None:
                    loss.append(y)
                else:
                    pes.append(r[1])
                dh.append((y, r[4]))
            n_ = now.get(c)
            if n_:      # 本益比等數字若是前一天的，用今天的股價換算
                was = n_[0] or next((r[4] for r in s["day"] if r[0] == pe_day), None)
                k = s["close"] / was if was else 1
                n_ = [s["close"], n_[1] and n_[1] * k, n_[2] and n_[2] / k, n_[3] and n_[3] * k, n_[4]]
            s.update(eps_hist=eh, div_hist=dh, loss_years=loss, fin=info[c][1] == "17",
                     pe=n_ and n_[1], pb=n_ and n_[3], loss_now=bool(n_ and n_[1] is None),
                     pe_med=statistics.median(pes[-5:]) if len(pes) >= 3 else None,
                     eps_ttm=s["close"] / n_[1] if n_ and n_[1] else None, debt=None if info[c][1] == "17" else debt.get(c),
                     capital=info[c][2] / 1e8 if info[c][2] else None, rev_yoy=rev.get(c, (None,))[0], rev_ym=rev.get(c, (0, ""))[1])
            s["yield"] = n_ and n_[2]
            s["roe"] = s["pb"] / s["pe"] * 100 if s["pe"] and s["pb"] else None
            lt = judge.long_stock(s)
        s["divs"], s["up"] = dividend_table(divs.get(c, []), split.get(c, {}), a, adj.get(c, {})), up.get(c)
        s["J"] = {"lt": lt, "dt": judge.day_trade(s), "st": judge.short_term(s)}
        res[c] = s
    if len(res) < 1500:
        sys.exit(f"只算出 {len(res)} 檔，太少，不更新網站")

    # 新聞
    names_ = {c: s["name"] for c, s in res.items()}
    N = load(f"{C}/news.json", {})
    if "--no-news" not in sys.argv:
        mine = []
        w = os.path.join(ROOT, "watchlist.txt")
        if os.path.exists(w):
            mine = [x.split("#")[0].strip() for x in open(w, encoding="utf-8")]
        top = sorted(res, key=lambda c: -res[c]["val5"])[:NEWS_TOP]
        pick = [c for c, s in res.items() if any(s["J"][k]["verdict"] == "yes" for k in ("lt", "dt", "st"))]
        order = [c for c in dict.fromkeys(mine + pick + top) if c in res]
        N, _ = news.fetch_news(order, names_, N)
        save(f"{C}/news.json", N)

    write(res, N, ann, end)


def _prod(it):
    p = 1.0
    for x in it:
        p *= x
    return p


def r2(x):
    return None if x is None else round(x, 2)


def write(res, N, ann, end):
    shutil.rmtree(OUT, ignore_errors=True)
    shutil.copytree(os.path.join(ROOT, "site"), OUT)
    shards, index = {}, []
    for c, s in sorted(res.items()):
        J = s["J"]
        w = [x[1] for x in s["wk"]]
        items = [{**n, "g": news.guess(n["t"], n["s"], s["name"])} for n in N.get(c, [])]
        items.sort(key=lambda n: (n["in"], n["d"]), reverse=True)
        shards.setdefault(c[-2:], {})[c] = {
            "name": s["name"], "market": s["market"], "etf": s["etf"], "close": r2(s["close"]), "chg": r2(s["chg"]),
            "J": J, "stops": [[a, r2(b)] for a, b in s["stops"]], "talk": explain(s), "divs": s["divs"], "up": s["up"],
            "d": [[f"{r[0]:%y%m%d}", *(r2(x) for x in r[1:5]), round(r[5])] for r in s["day"]],
            "line": s["line"] and [s["line"][0], r2(s["line"][1]), s["line"][2], r2(s["line"][3])], "lows": s["lows"],
            "w": [f"{s['wk'][0][0]:%Y-%m-%d}", [r2(x) for x in w]],
            "news": items, "newsOk": c in N, "ann": [{**x, "g": news.guess(x["t"])} for x in ann.get(c, [])],
        }
        index.append([c, s["name"], r2(s["close"]), r2(s["chg"]), *("ywn"[("yes", "watch", "no").index(J[k]["verdict"])] for k in ("lt", "dt", "st")),
                      *(round(J[k]["ok"] / max(1, J[k]["n"]) * 100) for k in ("lt", "dt", "st")), round(s["val5"], 1), int(s["etf"])])
    for k, v in shards.items():
        save(f"{OUT}/data/{k}.json", v)
    save(f"{OUT}/data/index.json", {"date": str(end), "updated": f"{datetime.now(timezone(timedelta(hours=8))):%m/%d %H:%M}", "stocks": index})
    cnt = {k: sum(r[i] == "y" for r in index) for k, i in (("存股", 4), ("當沖", 5), ("短線", 6))}
    print(f"完成：{len(index)} 檔，資料日期 {end}，適合：{cnt}，有新聞 {len(N)} 檔、有公告 {len(ann)} 檔")


if __name__ == "__main__":
    main()
