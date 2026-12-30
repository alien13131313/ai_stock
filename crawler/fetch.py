"""爬蟲：從證交所、櫃買中心抓公開資料，存到 cache/。已抓過的日期不會重抓。

用法：python crawler/fetch.py            （平常每天跑）
資料內容：
  cache/px/<市場>_<日期>.json   全市場開高低收與成交量（近 26 週每天，更早每週一天，共 156 週）
  cache/pe/<市場>_<年>.json     每年底的本益比、殖利率、淨值比（近 6 年）
  cache/day/*.json              當沖名單、處置股、營收、財報等，每次重抓
"""
import json
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
C = os.path.join(ROOT, "cache")
UA = {"User-Agent": "Mozilla/5.0"}
TW = "https://www.twse.com.tw/rwd/zh"
TWO = "https://openapi.twse.com.tw/v1"
TP = "https://www.tpex.org.tw"
TPO = TP + "/openapi/v1"
DAILY_WEEKS, TOTAL_WEEKS, PE_YEARS = 26, 156, 6
DIV_YEARS = 10
PAUSE = {"twse": 3.0, "tpex": 1.0}
WORKERS = {"twse": 1, "tpex": 3}
MARKETS = ("twse", "tpex")


def today():
    return datetime.now(timezone(timedelta(hours=8))).date()


def num(x):
    try:
        return float(str(x).replace(",", "").strip())
    except ValueError:
        return None


def keep(code):
    """只留普通股（四碼）和 ETF（00 開頭）。"""
    return (len(code) == 4 and code.isdigit()) or (code.startswith("00") and 4 <= len(code) <= 6)


def save(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(path + ".tmp", path)


def load(path, default=None):
    if not os.path.exists(path):
        return default
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_json(url, params=None, tries=5):
    for k in range(tries):
        try:
            r = requests.get(url, params=params, headers=UA, timeout=90)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError) as e:
            err = e
            print("  重試", url.split("/")[-1], params or "", str(e)[:90], flush=True)
            time.sleep(25 * (k + 1))
    raise RuntimeError(f"抓不到 {url}: {err}")


def quotes(mk, d):
    """某一天全市場行情 {代號: [開,高,低,收,股數,名稱]}；休市回傳 {}。"""
    if mk == "twse":
        j = get_json(TW + "/afterTrading/MI_INDEX", {"date": f"{d:%Y%m%d}", "type": "ALLBUT0999", "response": "json"})
        if j.get("stat") != "OK":
            if "沒有符合" in str(j.get("stat")):
                return {}
            raise RuntimeError(f"證交所回應：{j.get('stat')}")
        t = next((t for t in j["tables"] if "每日收盤行情" in (t.get("title") or "")), None)
        idx = (5, 6, 7, 8, 2)
    else:
        j = get_json(TP + "/www/zh-tw/afterTrading/otc", {"date": f"{d:%Y/%m/%d}", "type": "EW", "response": "json"})
        if j.get("date") != f"{d:%Y%m%d}":
            return {}
        t = j["tables"][0]
        idx = (4, 5, 6, 2, 7)
    if not t:
        return {}
    out = {}
    for r in t["data"]:
        code = r[0].strip()
        if keep(code):
            out[code] = [num(r[i]) for i in idx] + [r[1].strip()]
    return out


def px(mk, d):
    p = f"{C}/px/{mk}_{d}.json"
    x = load(p)
    if x is None:
        x = quotes(mk, d)
        if len(x) < 500:        # 休市，或正在公布、還不完整
            x = {}
        # 最近幾天的空資料可能只是還沒公布，不要記成休市
        if x or (today() - d).days > 4:
            save(p, x)
        time.sleep(PAUSE[mk])
    return x


def pe(mk, year):
    """年底本益比快照 {代號: [收盤,本益比,殖利率,淨值比,每股股利]}。"""
    p = f"{C}/pe/{mk}_{year}.json"
    if os.path.exists(p):
        return
    d, out = date(year, 12, 31), {}
    for _ in range(8):                      # 往前找到年底最後一個交易日
        if d.weekday() < 5:
            if mk == "twse":
                j = get_json(TW + "/afterTrading/BWIBBU_d", {"date": f"{d:%Y%m%d}", "selectType": "ALL", "response": "json"})
                for r in j.get("data") or []:
                    c, y = num(r[2]), num(r[3])
                    out[r[0].strip()] = [c, num(r[5]), y, num(r[6]), round(c * y / 100, 3) if c and y is not None else None]
            elif q := px(mk, d):            # 櫃買中心的表沒有收盤價，另外配上行情
                j = get_json(TP + "/www/zh-tw/afterTrading/peQryDate", {"date": f"{d:%Y/%m/%d}", "response": "json"})
                for r in j["tables"][0]["data"]:
                    code = r[0].strip()
                    out[code] = [(q.get(code) or [None] * 4)[3], num(r[2]), num(r[5]), num(r[6]), num(r[3])]
            if out:
                break
            time.sleep(PAUSE[mk])
        d -= timedelta(1)
    if len(out) < 300:
        raise RuntimeError(f"{mk} {year} 本益比資料太少：{len(out)}")
    save(p, out)
    time.sleep(PAUSE[mk])


def dividends(mk, year):
    """整年的除權息紀錄。過去的年份抓一次就不會再變。"""
    p = f"{C}/ex/{mk}_{year}.json"
    if os.path.exists(p):
        return
    if mk == "twse":
        j = get_json(TW + "/exRight/TWT49U", {"startDate": f"{year}0101", "endDate": f"{year}1231", "response": "json"})
        data = j.get("data") or []
    else:
        j = get_json(TP + "/www/zh-tw/bulletin/exDailyQ", {"startDate": f"{year}/01/01", "endDate": f"{year}/12/31", "response": "json"})
        data = j["tables"][0]["data"]
    if len(data) < 200:
        raise RuntimeError(f"{mk} {year} 除權息資料太少：{len(data)}")
    save(p, [[str(x).strip() for x in r[:9]] for r in data])
    time.sleep(PAUSE[mk])


def history(mk, end):
    monday = end - timedelta(end.weekday())

    def week(w):
        for k in (4, 3, 2, 1, 0):
            d = monday - timedelta(7 * w) + timedelta(k)
            if d <= end and px(mk, d) and w >= DAILY_WEEKS:
                break
        if w % 20 == 0:
            print(f"{mk} 第 {w}/{TOTAL_WEEKS} 週", flush=True)

    # 證交所限速，一次一個；櫃買中心傳得慢但沒限速，開 3 條
    with ThreadPoolExecutor(WORKERS[mk]) as ex:
        list(ex.map(week, range(TOTAL_WEEKS)))
    for y in range(end.year - PE_YEARS, end.year):
        pe(mk, y)
    for y in range(end.year - DIV_YEARS + 1, end.year):
        dividends(mk, y)
    print(mk, "歷史資料完成", flush=True)


def latest(end):
    """每天會變的資料。非必要的抓不到就沿用上次。"""
    ds, sl = f"{end:%Y%m%d}", f"{end:%Y/%m/%d}"
    jobs = {
        "twse": {
            "pe_twse": (TW + "/afterTrading/BWIBBU_d", {"date": ds, "selectType": "ALL", "response": "json"}),
            "dt_twse": (TW + "/dayTrading/TWTB4U", {"date": ds, "selectType": "All", "response": "json"}),
            "ex_twse": (TW + "/exRight/TWT49U", {"startDate": f"{end.year}0101", "endDate": ds, "response": "json"}),
            "red_twse": (TW + "/reducation/TWTAUU", {"startDate": f"{end.year - DIV_YEARS + 1}0101", "endDate": ds, "response": "json"}),
            "par_twse": (TW + "/change/TWTB8U", {"startDate": f"{end.year - DIV_YEARS + 1}0101", "endDate": ds, "response": "json"}),
            "etfsplit_twse": (TW + "/split/TWTCAU", {"startDate": f"{end.year - DIV_YEARS + 1}0101", "endDate": ds, "response": "json"}),
            "pre_twse": (TWO + "/exchangeReport/TWT48U_ALL", None),
            "punish_twse": (TWO + "/announcement/punish", None),
            "cmode_twse": (TWO + "/exchangeReport/TWT85U", None),
            "info_twse": (TWO + "/opendata/t187ap03_L", None),
            "rev_twse": (TWO + "/opendata/t187ap05_L", None),
            "eps_twse": (TWO + "/opendata/t187ap14_L", None),
            "bal_twse": (TWO + "/opendata/t187ap07_L_ci", None),
            "ann_twse": (TWO + "/opendata/t187ap04_L", None),
        },
        "tpex": {
            "dt_tpex": (TP + "/www/zh-tw/intraday/stat", {"date": sl, "type": "Daily", "response": "json"}),
            "pe_tpex": (TP + "/www/zh-tw/afterTrading/peQryDate", {"date": sl, "response": "json"}),
            "ex_tpex": (TP + "/www/zh-tw/bulletin/exDailyQ", {"startDate": f"{end.year}/01/01", "endDate": sl, "response": "json"}),
            "red_tpex": (TP + "/www/zh-tw/bulletin/revivt", {"startDate": f"{end.year - DIV_YEARS + 1}/01/01", "endDate": sl, "response": "json"}),
            "par_tpex": (TP + "/www/zh-tw/bulletin/pvChgRslt", {"startDate": f"{end.year - DIV_YEARS + 1}/01/01", "endDate": sl, "response": "json"}),
            "pre_tpex": (TPO + "/tpex_exright_prepost", None),
            "punish_tpex": (TPO + "/tpex_disposal_information", None),
            "cmode_tpex": (TPO + "/tpex_cmode", None),
            "info_tpex": (TPO + "/mopsfin_t187ap03_O", None),
            "rev_tpex": (TPO + "/mopsfin_t187ap05_O", None),
            "eps_tpex": (TPO + "/mopsfin_t187ap14_O", None),
            "bal_tpex": (TPO + "/mopsfin_t187ap07_O_ci", None),
            "ann_tpex": (TPO + "/mopsfin_t187ap04_O", None),
        },
    }

    def run(mk):
        for name, (url, params) in jobs[mk].items():
            # 財報、營收這些一天抓一次就夠，減少對官方網站的負擔
            if stamps.get(name) == f"{today()} {end}" and name.split("_")[0] not in ("pe", "dt", "punish", "cmode", "ann", "pre"):
                continue
            try:
                j = get_json(url, params, tries=4)
                if not complete(name, j):
                    print(name, "今天的還沒公布，先沿用前一天的", flush=True)
                    continue
                save(f"{C}/day/{name}.json", j)
                stamps[name] = f"{today()} {end}"
            except RuntimeError as e:
                print("警告：", name, e, flush=True)
            time.sleep(PAUSE[mk])

    stamps = load(f"{C}/day/_stamps.json", {})
    parallel(run)
    save(f"{C}/day/_stamps.json", stamps)


def complete(name, j):
    """本益比和當沖統計比股價晚公布。還沒公布齊全時回傳 False，就先沿用前一天的。"""
    if name.startswith("pe_"):
        t = j.get("data") or (j.get("tables") or [{}])[0].get("data") or []
        return len(t) > 300
    if name.startswith("dt_"):          # 第一張表是全市場合計，合計出來才算完成
        t = j.get("tables") or []
        return len(t) > 1 and bool(t[0].get("data")) and len(t[1].get("data") or []) > 300
    return True


def parallel(fn, *args):
    """兩個市場是不同網站，可以同時抓。"""
    errs = []

    def w(mk):
        try:
            fn(mk, *args)
        except Exception as e:  # 收集後一起丟出
            errs.append(e)

    ts = [threading.Thread(target=w, args=(m,)) for m in MARKETS]
    [t.start() for t in ts]
    [t.join() for t in ts]
    if errs:
        raise errs[0]


def main():
    d = today()
    for _ in range(15):
        if d.weekday() < 5 and px("twse", d) and px("tpex", d):
            break
        d -= timedelta(1)
    else:
        sys.exit("找不到最近的交易日")
    print("最近交易日", d, flush=True)
    parallel(history, d)
    latest(d)
    save(f"{C}/end.json", str(d))
    # 超過三年的行情用不到了，刪掉省空間
    first = d - timedelta(d.weekday() + 7 * TOTAL_WEEKS)
    for n in os.listdir(f"{C}/px"):
        if n.endswith(".json") and n[-15:-5] < str(first):
            os.remove(f"{C}/px/{n}")


if __name__ == "__main__":
    main()
