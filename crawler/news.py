"""新聞與公告：抓最近新聞，並用關鍵字規則「推測」可能的影響。

新聞來源：Yahoo 股市個股 RSS（標題、摘要、原文連結）
公告來源：證交所、櫃買中心每日重大訊息
推測只看標題與摘要裡的關鍵字，不是預測，也不保證正確。
"""
import html
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

import requests

KEEP_DAYS = 45
UA = {"User-Agent": "tw-stock-judge/1.0 (personal RSS reader)"}
RSS = "https://tw.stock.yahoo.com/rss"

# 由上往下比對，第一個符合的就採用。特殊情況（轉虧為盈、澄清）要放在一般情況前面。
# (關鍵字, 方向, 短線可能影響, 長期可能影響)
RULES = [
    (r"ADR.{0,14}(下跌|重挫|收黑|跌)", "偏空", "在美國掛牌的股票下跌，台股隔天開盤可能跟著弱。", "單日漲跌不影響長期。"),
    (r"ADR.{0,14}(上漲|大漲|收紅|漲)", "偏多", "在美國掛牌的股票上漲，台股隔天開盤可能跟著強。", "單日漲跌不影響長期。"),
    (r"澄清|不實|媒體報導之說明|本公司股票.{0,8}(達|標準)|公布注意", "中性",
     "公司出面說明傳聞或股價異常，短線容易上下震盪，先等消息確定。", "通常不影響長期，除非說明內容承認有問題。"),
    (r"轉虧為盈|由虧轉盈|虧轉盈|虧損(收斂|縮小|大減)", "偏多", "獲利好轉，市場常會先反應，股價可能轉強。", "要再看接下來幾季是不是真的持續賺錢。"),
    (r"處置|分盤|全額交割|變更交易|暫停交易|終止上[市櫃]|下市|下櫃", "偏空",
     "買賣會變慢或受限，短線資金常會退出，不適合當沖。", "若是財務原因要避開；只是漲太快被處置則影響較小。"),
    (r"跳票|違約交割|掏空|內線|搜索|起訴|假帳|財報不實|退票|重整|破產", "偏空", "屬於誠信或財務風險，容易出現急跌。", "對長抱傷害很大，事情沒釐清前不適合存股。"),
    (r"火災|爆炸|停工|駭客|遭駭|資安(事件|事故|漏洞|攻擊|危機)|勒索|罷工|召回", "偏空", "營運可能中斷，股價短線容易先跌。", "看多久恢復、有沒有保險理賠，多半是一次性影響。"),
    (r"調降.{0,8}(目標價|評等)|(目標價|評等).{0,6}(調降|下修|遭降)|降評|看壞|看淡", "偏空", "法人看法轉弱，可能引發賣壓。", "法人意見常常改變，仍要回頭看公司獲利。"),
    (r"(調升|上調|調高|喊上|上看).{0,8}(目標價|評等|\d)|目標價.{0,6}(調升|上調|調高|上看)|升評|看好|按讚", "偏多",
     "法人看好，短線可能吸引買盤；但也可能已經先漲了。", "目標價只是意見，不能當成存股理由。"),
    (r"(營收|獲利|EPS|淨利|毛利率?|業績|盈餘).{0,14}(衰退|年減|下滑|月減|探底|不如預期|低於預期|雙減|腰斬)|年增率?為?[-−]|虧損|由盈轉虧|砍單|庫存調整|下修", "偏空",
     "數字變差，短線容易有賣壓。", "若連續好幾個月都這樣，存股要重新評估；單月下滑不必過度反應。"),
    (r"(營收|獲利|EPS|淨利|毛利率?|業績|盈餘).{0,14}(新高|成長|年增|月增|大增|雙增|倍增|優於預期|亮眼|攻頂|回升|暴增)|創.{0,4}新高|旺季|賺贏", "偏多",
     "數字變好，短線可能吸引買盤；若股價已先漲，也可能利多出盡。", "成長若能持續，對長期股息和股價都有幫助。"),
    (r"庫藏股", "偏多", "公司自己買回股票，短線有支撐作用。", "買回後註銷會讓每股獲利變高；要看是否真的買滿。"),
    (r"轉換(公司債)?.{0,4}價格調整", "中性", "例行調整，通常不太影響股價。", "可轉債之後可能換成股票，會稍微稀釋。"),
    (r"(取得|斥資|認購|應募).{0,24}(私募|股權|普通股)", "中性", "出錢投資別家公司，短線影響通常不大。", "要看投資的公司之後有沒有賺錢。"),
    (r"現金增資|私募|可轉(換)?(公司)?債|發行新股", "偏空", "新股票或轉換價會稀釋持股，短線常有壓力。", "要看錢拿去做什麼；拿去擴產可能是好事，拿去還債就要小心。"),
    (r"減資", "中性", "減資期間會暫停交易，恢復後股價會重新計算，不是真的大漲。", "退還現金的減資較正面；彌補虧損的減資代表過去賠很多。"),
    (r"併購|收購|合併案|吸收合併|簡易合併|入股|策略聯盟|合資", "中性", "被買的公司常會漲，出錢買的公司不一定。", "要看買得貴不貴、之後有沒有真的帶來獲利。"),
    (r"(取得|接獲|拿下|獲|大|搶|奪).{0,8}(訂單|標案|認證|大單)|得標|打入.{0,10}供應鏈|急單|訂單.{0,6}(滿|旺|能見度)|量產|擴產|建廠|擴廠|新廠|漲價|調漲", "偏多",
     "有新生意或擴大產能的想像，短線題材性強。", "要等營收真的反映出來，擴產初期也會先花大錢。"),
    (r"股利|配息|除息|股息|填息", "偏多", "除息前可能有人搶著買，除息當天股價會扣掉股息。", "配息穩定是存股的重要條件，注意是不是比往年少。"),
    (r"關稅|出口管制|制裁|禁令|反傾銷|地緣", "偏空", "政策不確定，出口類股短線容易受影響。", "看公司能不能轉移產地或把成本轉給客戶。"),
    (r"外資.{0,8}(賣超|砍|倒貨|提款)|投信.{0,6}賣超|三大法人.{0,8}賣超|爆量下跌|跌停|重挫|跌破|挫低|走跌|崩|暴跌|領跌|殺低", "偏空",
     "賣壓正在出現，短線容易續弱，急跌後也可能反彈。", "只是資金進出，不代表公司變差，回頭看獲利。"),
    (r"外資.{0,8}(買超|敲進|加碼)|投信.{0,6}(買超|加碼|認養)|三大法人.{0,8}買超|漲停|飆漲|大漲|噴出|領漲|強攻|攻上|勁揚|喊買", "偏多",
     "買盤正強，短線有動能；但追高風險也變大。", "股價熱度不等於公司變好，存股不必因此追價。"),
    (r"財務報告|財報", "中性", "財報公布後股價容易波動，好壞要看內容。", "點進去看每股盈餘有沒有比去年同期多。"),
    (r"法說|法人說明會|展望|財測", "中性", "法說會前後股價容易波動，好壞要看公司說了什麼。", "重點看公司對下一季和明年的說法。"),
    (r"董事長|總經理|財務長|會計師|辭任|異動|改選|經營權", "中性", "人事變動短線影響通常不大；經營權之爭則會讓股價大震盪。", "財務長或會計師突然換人要多留意。"),
    (r"背書保證|資金貸與|取得或處分|處分.{0,10}(資產|不動產|有價證券)|公告.{0,20}(董事會|股東會|子公司)", "中性",
     "例行公告，通常不太影響股價。", "金額如果佔公司淨值很大，才需要細看。"),
]
RULES = [(re.compile(p), *r) for p, *r in RULES]


MARKET = re.compile(r"(?<!折)台股|大盤|加權指數|盤中焦點|熱門股|三大法人買賣超")
NONE = "看不出來"


def guess(title, summary="", name=None):
    """回傳 [方向, 短線, 長期, 判斷依據]。寧可說看不出來，也不要硬猜。

    name 有給時（新聞），標題沒提到公司、或是大盤新聞，都不推測。
    """
    raw, title = title, re.sub(r"^【[^】]*】", "", title)
    if name:
        nm = name.replace("*", "").replace("-KY", "")
        if nm not in title:
            return [NONE, "標題沒有提到這家公司，可能只是順帶講到。", "", ""]
        if MARKET.search(raw):
            return ["中性", "這是大盤整體消息，不是單獨講這家公司。大盤強弱會影響短線氣氛。", "通常不影響長期。", ""]
        summary = "" if raw.startswith("【公告】") else "。".join(x for x in re.split(r"[。；！？]", summary) if nm in x)
    for text, where in ((title, "標題"), (summary, "摘要")):
        for rx, side, short, long_ in RULES:
            m = rx.search(text or "")
            if m:
                return [side, short, long_, f"{where}提到「{m.group(0)[:16]}」"]
    return [NONE, "標題沒有明顯線索，請點進原文看。", "", ""]


def clean(x):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", x or ""))).strip()


def parse_rss(xml, code, name):
    out = []
    for it in ET.fromstring(xml).iter("item"):
        title, link = clean(it.findtext("title")), (it.findtext("link") or "").strip()
        desc = clean(it.findtext("description"))
        if not title or not link.startswith("http"):
            continue
        # Yahoo 會混進大盤或別家公司的新聞，只留有提到這檔的
        nm = name.replace("*", "").replace("-KY", "")
        if nm not in title + desc and code not in title + desc:
            continue
        try:
            d = parsedate_to_datetime(it.findtext("pubDate")).astimezone(timezone(timedelta(hours=8)))
        except (TypeError, ValueError):
            continue
        out.append({"t": title, "u": link, "d": f"{d:%Y-%m-%d}", "s": desc[:120], "in": nm in title or code in title})
    return out


def fetch_news(codes, names, old):
    """codes: 要抓的代號；old: 之前累積的 {代號: [新聞]}。回傳合併結果與成功檔數。"""
    limit = f"{datetime.now(timezone(timedelta(hours=8))) - timedelta(KEEP_DAYS):%Y-%m-%d}"
    ok = fail = 0
    for c in codes:
        try:
            r = requests.get(RSS, params={"s": c}, headers=UA, timeout=20)
            r.raise_for_status()
            new = parse_rss(r.content, c, names[c])
            ok += 1
            seen = {n["u"] for n in new} | {n["t"] for n in new}
            old[c] = new + [n for n in old.get(c, []) if n["u"] not in seen and n["t"] not in seen]
        except (requests.RequestException, ET.ParseError) as e:
            fail += 1
            if fail <= 3:
                print("  新聞抓不到", c, str(e)[:100], flush=True)
            if fail >= 15 and ok == 0:
                print("  新聞來源連不上，這次先跳過", flush=True)
                break
        time.sleep(0.6)
    for c in list(old):
        ns = sorted((n for n in old[c] if n["d"] >= limit), key=lambda n: n["d"], reverse=True)
        old[c] = [n for n in ns if n["in"]][:12] + [n for n in ns if not n["in"]][:3]
        if not old[c]:
            del old[c]
    print(f"新聞：成功 {ok} 檔、失敗 {fail} 檔", flush=True)
    return old, ok
