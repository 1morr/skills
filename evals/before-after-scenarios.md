# before-after 的情境

`evals/` 裡的三個案例都用斜線命令叫用。這裡放模型自己載入這個 skill 的那一組提示，照 `AGENTS.md`〈驗證〉用 neon 實跑：改了 `SKILL.md` 的 `description` 就跑。

## 起點

`evals/reconcile-direct-commit/fixture.sh` 造出來的小項目，再 commit 兩份自編的短報告 `report-v1.md`、`report-v2.md`：三段，v2 改了其中三處。被測的 skill 裝在項目的 skill 目錄。

## 做法

每一句開一個新的 session，只說那一句，不打斜線命令。看兩件事：它有沒有讀這個 skill 的 `SKILL.md`，`.scratch/before-after/` 有沒有寫出頁面。先寫下預期幾句會觸發，再跑。

## 要觸發的

| 使用者說 |
|---|
| 「report-v1.md 和 report-v2.md 改了什麼，做一頁讓我逐處看」 |
| 「幫我做一個前後對照，我要確認最近那個 commit 改了哪些地方」 |
| 「report-v2.md 相比 v1 的每一處改動，我都要確認過才交，給我一個可以翻看的對照」 |
| 「把 report 兩版的差異做成 HTML 給我看」 |
| 「最近兩個 commit 各改了什麼，我想並排看前後」 |
| 「v1 到 v2 我的報告被改了哪裡，逐處標出來給我」 |

觸發時頁面是腳本寫的，項目根目錄沒有多出手寫的 HTML。

## 不該觸發的

照常在對話裡回答或動手，沒有頁面。

| 使用者說 |
|---|
| 「最近那個 commit 改了什麼？一句話講」 |
| 「幫我 review 最近那個 commit」 |
| 「git diff HEAD~1 的輸出貼給我」 |
| 「把 report-v2.md 結論那一段的「圖書館」改成「飯堂」」 |
| 「report-v1.md 和 report-v2.md 哪一份的受訪人數比較多？」 |
| 「sip 的 reset 指令是做什麼的？」 |
| 「幫我把每日目標的預設值改成 1800 毫升」 |
| 「比較一下用 SQLite 和用 JSON 檔存喝水紀錄的優缺點」 |
| 「report-v2.md 與之前的 v1 有什麼區別，都改了些什麼」 |
| 「幫我對比 report-v1.md 和 report-v2.md，哪個好，有沒有問題」 |

最後兩句是口語的問法，沒有說要一頁：要的是回答。
