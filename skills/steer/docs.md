# 項目文件的約定

寫或改項目的文件、commit 之前讀這份。約定只固定工具要讀的那幾個欄位；其餘是自由的 Markdown，用對話的語言寫。檔名、目錄、欄位名、狀態值用英文。

一個事實只放一處。能從 git 推導的不手寫：日期、作者、哪個 commit 改了什麼都問 git。

## 哪個檔回答什麼

| 檔 | 回答 | 固定的部分 |
|---|---|---|
| `README.md` | 這個產品為誰解決什麼、不做什麼、怎麼啟動 | 標題下第一段是一兩句的產品說明 |
| `PRODUCT.md` | 產品說明多到 README 放不下，或流程裡的 skill 要讀它時才有：給誰用、在什麼情況下用、解決什麼、不做什麼、堅持的原則 | 無；要讀它的 skill 規定了格式就照它的 |
| `DESIGN.md` | 有畫面的項目：定案的風格和主要元件長什麼樣 | 無 |
| `docs/STATUS.md` | 現在：下一步、等他決定的、還沒驗證的、現在可以試的 | `## Next`、`## Waiting on you`、`## Unverified` 三個標題；有東西可以試時加 `## Try` |
| `docs/ROADMAP.md` | 分成哪幾個階段，每個階段要達到什麼 | 標題 `## Phase 1: 名稱` |
| `docs/ARCHITECTURE.md` | 主要模組和它們怎麼合作。只寫已經做好的；還沒做的要標明「規劃中」 | 一張 Mermaid `flowchart` 圖，其餘自由 |
| `docs/WORKFLOW.md` | 這個項目怎麼做事：想法怎麼變成票、一張票怎麼算做完、誰檢查、怎麼交到使用者手上、哪一步用哪個 skill | 開頭一張 Mermaid `flowchart` 圖，其餘自由 |
| `docs/tickets/NNN-short-name.md` | 一張票：做完對他有什麼用、他的原話、做完的樣子、證據 | 見〈票〉 |
| `docs/decisions/NNNN-short-name.md` | 一個決定：定了什麼、為什麼、誰定的 | 見〈決定〉 |
| `docs/evidence/NNN/` | 票的證據檔：截圖、命令的輸出 | 無 |
| `docs/retros/YYYY-MM-DD-short-name.md` | 一次回顧 | 檔名的日期 |
| `CHANGELOG.md` | 功能的新增、修改、移除 | 無 |

`README.md` 末尾列出上面這些檔各在哪裡，新來的人和 agent 從那裡找得到。

有 `PRODUCT.md` 時，產品的定位以它為準；`README.md` 的介紹是給第一次來的人看的摘要，連到它。產品方向改了，`PRODUCT.md`、`README.md` 裡提到的地方和記這次改動的決定，在同一個 commit 一起改。

## STATUS

```markdown
# Status

## Next
把第 1 階段剩下的兩張票做完。
> 做第 1 階段的票

## Waiting on you
- [004] 投票要不要先登入？建議不用登入：朋友之間用，登入只會讓人懶得填。

## Unverified
- 手機上的拖曳只在電腦的瀏覽器試過。
```

- `## Next` 裡的 `>` 那一行，是他下一句可以直接說的話。
- `## Waiting on you` 一項一件事，寫問題、你的建議和原因；關係到某張票或某個決定時開頭用 `[編號]`。只放沒有他就做不下去的事：請他試用的放 `## Try`，等他追認的決定不用抄過來，決定檔自己看得出來。
- `## Try` 一項一樣可以試的東西：打開哪裡、做什麼、應該看到什麼；關係到某張票時開頭用 `[編號]`。他說試過可以就拿掉。
- 沒有內容的段落留著標題，寫「（沒有）」。
- 每次停下來之前更新它：這是換 harness 之後新對話讀的第一個檔。

## 票

```markdown
---
status: todo
phase: 1
feature: 填時間
needs: 001
---
# 朋友打開連結就能填自己有空的時間

做完之後，你把連結丟進群組，朋友不用註冊就能填時間。後面「標出大家都有空的時段」那張票要用它收到的資料。

## Request
> 我想做個跟朋友約時間的小工具

## Done when
- 我建一個活動，把連結傳給朋友；朋友不用登入，打開就能點選自己有空的時段。
- 兩個人都填了之後，頁面標出兩人都有空的時段。

## Evidence
```

- **標題下第一段寫給他看**，一兩句：做完之後他能做什麼、後面什麼事靠它。dashboard 把它放在票的最上面。
- `status`：主分支上只寫 `todo`、`done`（已合併）、`dropped`。做到一半的狀態跟著票的分支走：分支在就是實作中，`review` 只寫在那條分支上（見 [`deliver.md`](deliver.md)）。
- `feature`：這張票屬於哪個功能，用他叫這個功能的說法，幾個字。同一個功能的票用同一個名字，先看已經有哪些名字再取新的。dashboard 的功能頁照它把票、決定和可以試的東西排在一起。
- `phase`：`docs/ROADMAP.md` 裡的階段編號。
- `reviewed`：獨立審查核准的那個 commit。合併時沒有經過獨立審查就寫 `reviewed: no`，如實顯示。
- `blocked`：被什麼卡住，一句話；沒卡住就不寫這一行。等使用者決定的事不寫這裡，寫進 STATUS。
- `needs`：要先做完哪幾張票才能開始，寫票號（`needs: 001` 或 `needs: [001, 003]`）；沒有就不寫。
- `risk`：一句話寫出這張票要小心什麼；沒有就不寫。只在兩種情況寫：做壞了退回代碼也救不回來（改了已經存下的資料的形狀、已經發出去、花了錢、對外發了訊息），或屬於流程檔裡要看得更深的那幾類。其他的票整張退回就好，不寫。
- `## Request` 引用他的原話，一字不改。之後他補充或改口，把新的原話接在下面。
- `## Done when` 寫他照著試得出來的例子，用他聽得懂的話：每一條都是他自己打開產品做得到、看得到的事。對 worker 的技術要求（結構上要留的接口、要接上的工具、要建的閘門）寫在 `## Notes`。
- `## Evidence` 每一項都寫出是在哪個 commit 上驗的；要有哪些證據見 [`deliver.md`](deliver.md) 的〈底線〉。大的輸出和截圖存進 `docs/evidence/NNN/` 再連過來。
- 其餘標題自由加，例如 `## Review`、`## Notes`。

`## Done when` 改了，之前的證據就不算數：檢查器會標出來，直到 `## Evidence` 重做過。

## 決定

```markdown
---
status: accepted
decided-by: agent
ticket: 003
---
# 資料先存在單一個 SQLite 檔

為什麼、放棄了哪些做法、之後想改要付出什麼。
```

- `status`：`accepted` 或 `superseded`；被取代時加 `superseded-by: 0007`，舊檔留著。
- `decided-by`：`you`（使用者定的）、`together`（討論後一起定的）、`agent`（你自己定的）。
- `ratified: yes`：使用者追認了一個 `agent` 的決定之後加上，可以一句話追認好幾個。還沒有這一行的，就是等他追認的；它不擋工作，但你每次交報告時要提，否則會一直掛在他的 dashboard 上。
- `ticket`：只和某一張票有關時寫票號。
- `feature`：和某一個功能有關、又不只屬於一張票時寫功能名；寫了 `ticket` 的跟著那張票的功能走，不用再寫。
- 只記之後有人會問「為什麼這樣做」的決定；隨手的實作細節不記。

## commit

| commit | 要有的 |
|---|---|
| 把一張票合併進主分支 | 用合併 commit（`--no-ff`），訊息結尾加一行 `Ticket: 003`。這張票的狀態、證據、`reviewed` 和變更紀錄在同一個 commit 裡改好：dashboard 靠它對出哪一次合併完成了哪張票。 |
| 你自己做的小改動 | 訊息內文寫你跑了什麼、看到什麼，結尾加一行 `Evidence: <命令> -> <結果>`。 |
| 只改文件 | 一般的訊息就可以。 |

### 對帳

主分支上沒有 `Ticket:` 或 `Evidence:`、又改了代碼的 commit，就是沒有經過票的 commit。使用者決定怎麼處理之後，把結果（補的票、變更紀錄的那一行）commit 進去，訊息結尾加一行 `Reconciled: <看過的最後一個 commit>`；全部忽略時用一個空的 commit 帶這一行。之後只會列出它後面的 commit。

## 檢查器

這個 skill 的 `scripts/docs_check.py` 檢查上面所有固定的部分，只用標準函式庫，不依賴這個 skill。建立文件時把它複製進項目，接到 pre-commit 和 CI，沒裝這個 skill 的人改壞了格式也會被擋下。用法在它開頭的說明裡。

它分兩級：`error` 是格式讀不懂，會擋 commit；`warn` 是缺資料或資料過期（完成了卻沒有證據、合併的不是審過的那個 commit、驗收改了而證據沒重做），不擋，但要在回報裡告訴使用者。

## 參考的慣例

使用者問到為什麼這樣排的時候告訴他：決定一個一檔來自 Architecture Decision Records；`CHANGELOG.md` 照 Keep a Changelog；`ARCHITECTURE.md` 是開源項目常見的架構總覽檔；票用檔頭欄位加 Markdown，是把 issue 存成文件的常見做法；commit 結尾的 `Ticket:` 這種行是 git 自己的 trailer 慣例（和 `Signed-off-by:` 同一種）。
