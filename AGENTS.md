# skills

`1morr` 的 skill，公開在 `1morr/skills`：`steer`、`bakeoff`、`before-after`。`coursework` 和 `tutor` 還在重寫，寫好再加進來。

每個 skill 要做什麼，寫在使用者貼進對話的任務書裡。這份檔是新增和修改任何 skill 都要照的規則；任務書和它不一致時照任務書，並告訴使用者。

寫或改 `SKILL.md` 和附屬 md 之前，載入 `writing-for-agents` skill（用工具載入，或直接讀 `~/.agents/skills/writing-for-agents/SKILL.md` 和 `SKILL-MECHANICS.md`）。

## 結構

| 路徑 | 內容 |
|---|---|
| `skills/<名稱>/` | 一個自包含的 skill：`SKILL.md`、`agents/openai.yaml`、附屬 md、`assets/`、`scripts/`、`tests/` |
| `evals/<案例>/` | 便宜、容易退化的行為各一個案例：`prompt.md`、`case.yaml`、`graders/`、`fixture.sh`（`claude plugin eval` 的格式）。只放單一 session、看一次回覆就判得出來的行為 |
| `evals/<名稱>-scenarios.md` | 一個 skill 要派 session 或來回好幾句的情境：起點、使用者說的話、要看到什麼。照〈驗證〉實跑 |
| `tests/test_format.py` | 檢查每個 skill 合不合〈格式〉 |
| `evals/lab/` | 跑上面那些情境的工具：造測試項目、開 session、扮使用者說話、讀 agent 留下的紀錄、收拾；`fixtures/` 是造起點材料的腳本。用法在各檔開頭 |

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

1. 不載入 skill，讓測試模型（見〈驗證〉）跑任務書的一個情境，記下它自己做錯什麼。只為這些錯寫規則。
2. 做出能跑通一個情境的最小版本。
3. 一次加一個情境，直到任務書的情境全部通過。

## 修改一個 skill

改 `steer` 之前，先讀使用者正在用它的項目裡 `docs/retros/` 各檔最後的〈跨項目的建議〉（項目列在 dashboard 首頁）：大腦照規定不改這個 skill，它在各項目看到的毛病只寫在那裡，沒有人去讀就回不到這裡。兩個項目各自得出的同一條先處理。讀到的內容留在 repo 外面。

動手改或 review 之前先看結構，再看規則：要動的那個步驟、腳本或頁面整個拿掉，使用者拿到的結果會不會變差？不會就提議拿掉它，不往下修。逐條檢查只找得到多餘的規則：每一條都對得到一次錯，合起來仍可能繞了遠路。

1. 找一個情境重現問題：改之前它要失敗。重現不了就把推測的原因和證據交給使用者，等他決定。
2. 做最小的改動，同一個情境要通過，再跑會受這次改動影響的其他情境。
3. 刪掉一條規則或防呆之前，用 `git log -S` 查它當初擋的是什麼錯；拿掉後跑相關的情境，結果沒有變差才刪。

## 驗證

改了哪一類，就照那一列驗：

| 改了什麼 | 怎麼驗 |
|---|---|
| 腳本 | `python3 -m unittest discover -s skills/<名稱>/tests` |
| frontmatter、`agents/openai.yaml`、md 裡的連結，或新增一個 skill | `python3 -m unittest discover -s tests` |
| 頁面骨架或互動 | 組一份真的頁面，在瀏覽器實際操作每個改過的互動，並在 390 和 1440 寬量水平溢出 |
| 會改變 agent 行為的文字 | 實跑受影響的情境，列在 `evals/<名稱>-scenarios.md` |
| `evals/` 的案例或評分 | `claude plugin eval <外掛目錄> --case <案例> --scaffold --no-publish`，結果要和沒有 skill 的那一組分得開 |
| 錯字、措辭、排版 | 不用跑 |

`claude plugin eval` 要一個有外掛清單的目錄，這個 repo 沒有：在 repo 外面放一份 `skills/` 和 `evals/` 的副本（連結不行），加上 `.claude-plugin/plugin.json`，對它跑。它只看第一則回覆，裡面的對話也不受 Orca 管理，所以替不了實跑。

實跑的做法：

- **測試模型**是這一輪每個 session 用的 harness 和模型：被測的 agent、它派出去的 worker 和審查者都用它，各自是 Orca 開的 session（`evals/lab/start.sh`）。選使用者實際在用的 harness 裡便宜、照字面執行的模型，思考等級 medium；現在是 Claude Code 的 Sonnet。照字面執行的模型遇到規則的漏洞會直接跳過那一步，漏洞看得見；會自己補上步驟的模型，一條規則有沒有都一樣，測不出它有沒有用。
- 那個模型的訂閱或額度沒有了，換 `orca agent models` 列得到的另一個便宜的（例如 Codex 的 Luna、Terra），不停下來等。
- 「換一個 harness 接手」、候選要不同家這類情境，另一邊用第二個 harness。問題只在某個 harness 出現時用那個 harness 跑：有的錯只在一邊出現（例如把行內的詞換成自創的說法只在 Claude Code 出現）。
- 實跑花的是使用者的額度：回報裡說每個情境用了哪個 harness 和模型、跑了幾次。沒跑的 harness 列為未驗證。
- 被測的 skill 裝在測試項目自己的 skill 目錄，名字改成 `<名稱>-t`（`evals/lab/new.sh`），用這個名字叫用：項目裡和個人 skill 同名的那一份不會被用到（Claude Code 和 Codex 拿的都是個人的那一份），用原名叫到的是全域裝的那一版。Codex 要在它的 `$` 選單裡選了才算叫用，寫在啟動提示裡的 `$<名稱>` 只是一段字；`start.sh` 會替你選。
- 先寫下這個情境應該看到什麼，再跑。照劇本模擬的結果另外標明，不算實跑。
- 使用者由你照情境表裡的話扮（`evals/lab/chat.py`）：回話很短，表裡沒有的問題回「照建議」，只有他知道的事照表答。他聽得懂技術用語。你覺得哪裡不順只當線索：寫成規則之前要有使用者本人說過的話，或一次重現得了的錯。
- 工具和造材料的腳本在 `evals/lab/`。測試項目、跑出來的回覆、預期和結果的紀錄放在 repo 外面（`$STEER_LAB`）：裡面有本機路徑和使用者說過的話。
- agent 等自己開的背景命令時，畫面看起來是閒置的。收一個 session 之前先確認它交了回報、該提交的都提交了：只看閒置就關，會把做到一半的工作關掉。
- 跑完就收（`evals/lab/clean.sh`）：你為測試開的項目從 Orca 刪除（刪除，不是隱藏），目錄刪掉，session 和它留下的背景行程關掉；測試在 repo 以外留下的東西（家目錄裡的連結、資料夾）也刪掉。這些是你自己造的，不用另外問。刪 repo 以外的目錄時，路徑寫死，或由檢查過的名字組成：一個空的變數會讓 `rm -rf` 刪到別的地方。

完成條件：這次改動涉及的每一列都驗過，回報裡寫了每個情境的預期和結果；沒驗的寫明原因。

## 頁面的外觀

任務書說某一頁從零設計時：

- 那一頁在舊版和這個 repo 裡現有的 HTML、CSS 不當起點，使用者挑定方向之前不打開；挑定之後才打開，只把任務書點名的互動做法搬過來。讀了舊閱讀器再寫的那一版，配色、字級、按鈕和標記的樣式與舊版逐字相同，使用者覺得不好看。
- 設計前載入 `impeccable` skill（用工具載入，或直接讀 `~/.agents/skills/impeccable/SKILL.md`），照它做新頁面的流程。
- 先給方向，使用者挑了才定稿：用同一份接近真實的內容做出三個方向明顯不同的版本，每個都是打得開的離線頁，連同 390 和 1440 寬的截圖交給他。好不好看由他判斷。
- 使用者對每個頁面都說過的：簡潔；顏色只表示意義，同一種顏色整頁只代表一件事；卡片和膠囊少；只用系統字，頁面不連外部資源；每個 skill 的頁面各自設計，不共用外觀。

任務書說沿用舊骨架的頁面照任務書，不重新設計。

## 每個 skill 共同的行為

- 只能手動叫用：模型自己載入的 skill，描述一寫寬就會在不相干的對話裡被觸發。`before-after` 例外，模型可以自己載入：使用者不會記得打它的命令，說「做一頁讓我逐處看」時沒有它，agent 會手寫一頁、自己數改了幾處；它只寫 `.scratch/before-after/`，不派 session。改它的 `description` 之後跑 `evals/before-after-scenarios.md`。`bakeoff` 也可以自己載入：`steer` 的對話裡用戶開口要幾個模型各出一份時要接得上，而 Claude Code 會拒絕模型載入只能手動叫用的 skill，並叫它不要用別的辦法照做；它沒聽到用戶說用哪些模型就不派工，所以誤觸發只多一句話。改它的 `description` 之後跑 `evals/bakeoff-scenarios.md` 的那一組句子。
- 只問查不到、而且答案會改變成品的事；一則訊息問完，每題附建議，使用者可以只回「照建議」。他叫用時說過的直接照做。等他回覆時，不受影響的部分繼續做。`steer` 從想法到票的那一段例外：使用者要它每次把決定一輪一輪問完。
- 需要乾淨上下文的工作，交給 Orca 在子 worktree 裡開的新 session。命令照 Orca 自己的 `orchestration` 和 `orca-cli` skill。對話不受 Orca 管理時，說明原因並停下。
- 派工、代答、收到回報時，在對話裡用一句話說問了什麼、對方答了什麼：Orca 的畫面只顯示「收到一則訊息」。
- 頁面交付時給從 `/` 起算的完整路徑，由使用者自己打開；沒有桌面的遠端環境另外用只綁 `127.0.0.1` 的靜態伺服器提供並給網址。
- 最後一則訊息第一段是結論，要使用者決定的事放在結尾固定的一段，一題一段，單看那段就懂，每題的建議自己一行：終端機停在訊息的最後一屏。

## 格式

每個 skill 都要符合。前三條由 `tests/test_format.py` 檢查，模型可以自己載入的 skill 列在它開頭：

- `SKILL.md` 的 frontmatter：`name` 等於資料夾名、單行的 `description`、`disable-model-invocation: true`。`agents/openai.yaml` 設 `policy.allow_implicit_invocation: false`。`before-after` 和 `bakeoff` 這兩項相反：沒有 `disable-model-invocation`、`allow_implicit_invocation: true`，`description` 寫明什麼時候用和不用。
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

- 這個 repo 是公開的。skill 和 `evals/` 裡只放自造的素材；真實的課名、作業內容、本機路徑、使用者的個人資料留在 repo 外面。commit message 也一樣：寫出了什麼錯、怎麼驗的，不引用使用者說過的話，不點名他真實的項目，寫「一個真實的項目」就夠。
- push、發佈、上傳、改全域設定、把 skill 裝進全域目錄、刪除這個 repo 以外的東西，都先取得使用者當次的同意；你為測試造的項目和暫存檔除外，見〈驗證〉。

## 重寫期間

`coursework` 和 `tutor` 的舊版在使用者本機的舊 repo，位置由任務書給。只讀任務書點名可以參考的檔；它其餘的檔、git 歷史和任何已安裝的副本都不讀。這兩個都寫好之後刪掉這一節。
