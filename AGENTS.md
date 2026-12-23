# skills-rewrite

從零重寫 `1morr` 的四個手動叫用 skill：`before-after`、`coursework`、`tutor`、`steer`。寫完併回公開的 `1morr/skills` repo。另外新增的 `bakeoff` 照同樣的規則。

每個 skill 要做什麼，寫在使用者貼進對話的任務書裡。這份檔是新增和修改任何 skill 都要照的規則；任務書和它不一致時照任務書，並告訴使用者。

寫或改 `SKILL.md` 和附屬 md 之前，載入 `writing-for-agents` skill（用工具載入，或直接讀 `~/.agents/skills/writing-for-agents/SKILL.md` 和 `SKILL-MECHANICS.md`）。

## 結構

| 路徑 | 內容 |
|---|---|
| `skills/<名稱>/` | 一個自包含的 skill：`SKILL.md`、`agents/openai.yaml`、附屬 md、`assets/`、`scripts/`、`tests/` |
| `evals/<案例>/` | 便宜、容易退化的行為各一個案例：`prompt.md`、`case.yaml`、`graders/`、`fixture.sh`（`claude plugin eval` 的格式）。只放單一 session、看一次回覆就判得出來的行為 |
| `evals/<名稱>-scenarios.md` | 一個 skill 要派 session 或來回好幾句的情境：起點、使用者說的話、要看到什麼。用 neon 實跑 |

## 什麼寫進 skill

| 內容 | 放哪裡 |
|---|---|
| 使用者要的結果、判斷好壞的標準、他的偏好、界線與授權 | 寫進 skill |
| 誰在什麼時候看不到什麼（例如獨立讀題的人看不到別人的讀法） | 寫進 skill，附原因 |
| 逐字比對、重算、量寬度這類算得出唯一答案的事 | 有測試的腳本 |
| 使用者每次都會操作的介面（閱讀器、dashboard、頁面骨架） | `assets/` 裡固定的部件 |
| 怎麼教、怎麼排版、步驟順序、輪數 | 只寫要達到的結果，做法留給執行的模型 |
| 外部工具的命令 | 留給那個工具自己的 skill 或 `--help` |
| 單一課程或單一項目的事實 | 留在那個 repo 的指令檔 |

每條規則都對得到一次真的出過的錯，並在旁邊附一句原因。原因寫機制：為什麼會錯、不照做會怎樣，讓執行的模型遇到沒列到的情況也判斷得了。哪一次出的錯寫進 commit message：skill 的每個字每次執行都被讀一遍，出錯的經過只有維護的人用得到。執行的模型不看這條規則也做對的事，整句刪掉。入口檔保持短：只有部分情況才用得到的內容放附屬檔，用到時才讀。

## 新增一個 skill

1. 不載入 skill，讓 neon 跑任務書的一個情境，記下它自己做錯什麼。只為這些錯寫規則。
2. 做出能跑通一個情境的最小版本。
3. 一次加一個情境，直到任務書的情境全部通過。

## 修改一個 skill

1. 找一個情境重現問題：改之前它要失敗。重現不了就把推測的原因和證據交給使用者，等他決定。
2. 做最小的改動，同一個情境要通過，再跑會受這次改動影響的其他情境。
3. 刪掉一條規則或防呆之前，用 `git log -S` 查它當初擋的是什麼錯；拿掉後跑相關的情境，結果沒有變差才刪。

## 驗證

改了哪一類，就照那一列驗：

| 改了什麼 | 怎麼驗 |
|---|---|
| 腳本 | `python3 -m unittest discover -s skills/<名稱>/tests` |
| 頁面骨架或互動 | 組一份真的頁面，在瀏覽器實際操作每個改過的互動，並在 390 和 1440 寬量水平溢出 |
| 會改變 agent 行為的文字 | 用 neon 實跑受影響的情境，列在 `evals/<名稱>-scenarios.md` |
| `evals/` 的案例或評分 | `claude plugin eval <外掛目錄> --case <案例> --scaffold --no-publish`，結果要和沒有 skill 的那一組分得開 |
| 錯字、措辭、排版 | 不用跑 |

`claude plugin eval` 要一個有外掛清單的目錄，這個 repo 沒有：在 repo 外面放一份 `skills/` 和 `evals/` 的副本（連結不行），加上 `.claude-plugin/plugin.json`，對它跑。它跑的是 Claude Code，所以替不了 neon 的實跑。

用 neon 實跑的做法：

- 所有角色都用 Antigravity 的 neon，思考等級 medium（`agy --effort medium`），各自開在 Orca 的子 session：被測的 agent、扮演使用者的 agent，以及「換一個 harness 接手」這類情境裡接手的那個 agent（開一個全新的 neon 對話）。
- 其他 harness 沒有實跑：在回報裡把「Claude Code 和 Codex 上能不能載入、能不能接手」列為未驗證。
- 被測的 skill 裝在測試項目自己的 skill 目錄（各 harness 的位置自己查證）。
- 先寫下這個情境應該看到什麼，再跑。照劇本模擬的結果另外標明，不算實跑。
- 扮演使用者的 agent：回話很短，大多回「照建議」。它說看不懂、不喜歡的地方只當線索：它的口味不是使用者的，寫成規則之前要有使用者本人說過的話。
- 測試素材和臨時腳本放在這個 repo 外面。
- 跑完就收：你為測試開的項目從 Orca 刪除（刪除，不是隱藏；命令見 `orca-cli`），目錄刪掉，session 和它留下的背景行程關掉。這些是你自己造的，不用另外問。

完成條件：這次改動涉及的每一列都驗過，回報裡寫了每個情境的預期和結果；沒驗的寫明原因。

## 頁面的外觀

任務書說某一頁從零設計時：

- 那一頁在舊版和這個 repo 裡現有的 HTML、CSS 不當起點，使用者挑定方向之前不打開；挑定之後才打開，只把任務書點名的互動做法搬過來。讀了舊閱讀器再寫的那一版，配色、字級、按鈕和標記的樣式與舊版逐字相同，使用者覺得不好看。
- 設計前載入 `impeccable` skill（用工具載入，或直接讀 `~/.agents/skills/impeccable/SKILL.md`），照它做新頁面的流程。
- 先給方向，使用者挑了才定稿：用同一份接近真實的內容做出三個方向明顯不同的版本，每個都是打得開的離線頁，連同 390 和 1440 寬的截圖交給他。好不好看由他判斷。
- 使用者對每個頁面都說過的：簡潔；顏色只表示意義，同一種顏色整頁只代表一件事；卡片和膠囊少；只用系統字，頁面不連外部資源；每個 skill 的頁面各自設計，不共用外觀。

任務書說沿用舊骨架的頁面照任務書，不重新設計。

## 每個 skill 共同的行為

- 只能手動叫用。
- 只問查不到、而且答案會改變成品的事；一則訊息問完，每題附建議，使用者可以只回「照建議」。他叫用時說過的直接照做。等他回覆時，不受影響的部分繼續做。`steer` 從想法到票的那一段例外：使用者要它每次把決定一輪一輪問完。
- 需要乾淨上下文的工作，交給 Orca 在子 worktree 裡開的新 session。命令照 Orca 自己的 `orchestration` 和 `orca-cli` skill。對話不受 Orca 管理時，說明原因並停下。
- 派工、代答、收到回報時，在對話裡用一句話說問了什麼、對方答了什麼：Orca 的畫面只顯示「收到一則訊息」。
- 頁面交付時給從 `/` 起算的完整路徑，由使用者自己打開；沒有桌面的遠端環境另外用只綁 `127.0.0.1` 的靜態伺服器提供並給網址。
- 最後一則訊息第一段是結論，要使用者決定的事放在結尾固定的一段，一題一段，單看那段就懂，每題的建議自己一行：終端機停在訊息的最後一屏。

## 格式

併回時 `1morr/skills` 的測試會檢查這些：

- `SKILL.md` 的 frontmatter：`name` 等於資料夾名、單行的 `description`、`disable-model-invocation: true`。`agents/openai.yaml` 設 `policy.allow_implicit_invocation: false`。
- `SKILL.md` 正文不超過 18,000 UTF-8 bytes。
- skill 資料夾可以單獨複製帶走：md 裡的路徑相對 skill 自己的位置，全部落在資料夾內。
- skill 的文字用繁體中文；識別符、指令、log、commit message 用英文。
- 在 Claude Code、Antigravity、Codex 都能用。

## 腳本

- Python 只用標準函式庫，要能在 macOS 內建的 Python 3.9 跑；非用第三方套件不可時用 `uv run --no-project --with <套件>`。
- shell 腳本要能在 bash 3.2 跑：變數後面緊貼中文時寫 `${var}`；不用 GNU 專屬的 `stat -c`、`touch -d`、`sed -i`。
- 開頭的註解或 docstring 寫用法和輸出格式；md 只寫什麼時候跑。
- 有腳本的 skill 要有 `tests/test_*.py`。

## 界線

- 這個 repo 之後會公開。skill 和 `evals/` 裡只放自造的素材；真實的課名、作業內容、本機路徑、使用者的個人資料留在 repo 外面。
- push、發佈、上傳、改全域設定、把 skill 裝進全域目錄、刪除這個 repo 以外的東西，都先取得使用者當次的同意；你為測試造的項目和暫存檔除外，見〈驗證〉。

## 重寫期間

舊版在 `使用者本機的舊 repo`。只讀任務書點名可以參考的檔；它其餘的檔、git 歷史和任何已安裝的副本都不讀。四個 skill 都併回之後刪掉這一節。
