# 台股判斷小幫手

輸入股票代號，告訴你適不適合 **長期存股**、**當天沖銷**、**零股短線**，以及為什麼。
附趨勢圖講解、最近新聞與可能影響的推測。每個交易日晚上約 6 點半和 9 點半各更新一次。

## 放上 GitHub（只要做一次）

1. 登入 GitHub，建立一個 **Public** 儲存庫（免費帳號要 Public 才能開網站）。
2. 到儲存庫的 **Settings → Pages**，把 **Source** 改成 **GitHub Actions**。
3. 把這個資料夾的全部檔案放進去，分支名稱用 `main`。`.github` 資料夾一定要包含。
4. 到 **Actions** 分頁，等「每日更新股票資料」出現綠色勾勾。
5. 網址是 `https://alien13131313.github.io/ai_stock/`，用手機打開後可以「加到主畫面」。

Public 代表別人有網址也看得到，但裡面只有公開的股市資料。你的預算和收藏只存在你自己的裝置。

## 想自己改

| 想改什麼 | 改哪裡 |
|---|---|
| 每天固定抓哪幾檔的新聞 | `watchlist.txt` |
| 判斷標準（殖利率、成交量…） | `crawler/judge.py` 最上面的數字 |
| 新聞影響的推測規則 | `crawler/news.py` 的 `RULES` |
| 更新時間 | `.github/workflows/update.yml` 的 `cron` |

## 判斷標準從哪來

- **零股短線**：林恩如六條規則（20 週均線、高點連線、W 底、五日爆量、停損、股本）。短線不看股本，股本放在存股判斷裡。
- **存股、當沖**：常見的篩選標準，數字是人訂的，不是保證有效的公式，也還沒有回測過。

## 資料說明

- 來源是證交所、櫃買中心公開資料，加上 Yahoo 股市的新聞 RSS。只有收盤資料，不是即時價。
- 股價有調整分割、減資、面額變更和配股，沒有調整現金股利。
- 每股盈餘由股價 ÷ 本益比反推；ROE 由淨值比 ÷ 本益比估算。
- 新聞影響是比對關鍵字推測的，會猜錯，請看原文。

## 在自己電腦跑

```
pip install -r requirements.txt
tar -xf seed.tar.xz
python crawler/fetch.py
python crawler/build.py
python -m http.server -d public
```
