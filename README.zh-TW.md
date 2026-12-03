# Discord 每日運勢 Bot

[English](README.md) | **繁體中文**

仿洛谷「今日運勢」的 Discord 抽籤 bot，宜忌和成就以競程與寫程式為主題。使用 Python 3.11+、discord.py 2.x 與 SQLite（aiosqlite）。

## 功能

| 指令 | 說明 | 冷卻 |
|---|---|---|
| `/抽籤` | 每天一次（台北時間換日），抽運勢等級、宜忌各 2～3 條、幸運色、幸運數字，並顯示連續簽到天數。同一天再用會顯示同一支籤 | 5 秒 |
| `/運勢紀錄` | 本月的抽籤紀錄、各等級次數、連續簽到 | 5 秒 |
| `/排行` | 本伺服器的今日排行（依當日分數）與本週排行（本週抽滿 3 天才上榜，依平均分，同分比天數）。只能在伺服器使用 | 10 秒 |
| `/祈福 對象:@某人` | 替別人今天的分數 +1，每人每天 3 次，不能對自己或 bot 使用 | 5 秒 |
| `/成就` | 查看已解鎖與未解鎖的成就（只有自己看得到） | 5 秒 |

其他規則：

- **抽籤結果固定**：以 `sha256("user_id:YYYY-MM-DD")` 當亂數種子，同一人同一天結果一定相同，bot 重啟也一樣。
- **全域共用**：抽籤、連續簽到、祈福、成就都以使用者為單位，不分伺服器。
- **排行分伺服器**：只列出「在這個伺服器用過 bot 指令或被祈福過」的人，不會看到其他伺服器的陌生人。因為預設 intents 拿不到成員名單，已離開伺服器的人會留在名單上；bot 被踢出伺服器時會清掉該伺服器的名單。
- **連續簽到**：昨天有抽就 +1；中間斷一天，連續天數就歸零。
- **今日分數**：等級分數加上今天收到的祈福次數 × 1。祈福只加分，不會改變抽到的等級。
- **成就**：達成時會直接附在抽籤或祈福的回覆裡通知。

## 安裝

```bash
python3.11 -m venv .venv          # 3.11 以上皆可
source .venv/bin/activate
pip install -r requirements.txt   # 要跑測試的話改裝 requirements-dev.txt
cp .env.example .env              # 填入 DISCORD_TOKEN、（開發時）GUILD_ID
python bot.py
```

### Discord 端設定

1. 到 [Developer Portal](https://discord.com/developers/applications) 建立 Application，再到 **Bot** 頁取得 token。只需要預設 intents，不用開任何 Privileged Intent。
2. 邀請 bot 時，OAuth2 scope 勾 `bot` 與 `applications.commands`，權限勾 **Send Messages**、**Embed Links**。

### 指令同步

- 有設 `GUILD_ID`：指令只同步到該伺服器，立即生效，適合開發。
- `GUILD_ID` 留空：全域同步，最久可能要一小時才出現。
- 從開發模式切換到全域時，舊的伺服器指令會留著，造成重複顯示。可以先把 `GUILD_ID` 設回那個伺服器，在程式裡改成 `tree.clear_commands(guild=...)` 後再同步一次。

## 自訂詞庫與規則（`data/*.json`）

改完存檔就生效，**不用動程式，也不用重啟**（下一次有人使用指令時自動重新載入）。格式有錯時會保留舊資料，並把錯誤寫進 log。

| 檔案 | 內容 |
|---|---|
| `levels.json` | 運勢等級：`name`、`weight`（抽中權重）、`score`（排行分數）、`color`（embed 顏色） |
| `activities.json` | 宜忌詞庫：`name`、`good`（宜的說明）、`bad`（忌的說明）。只寫 `bad` 的項目只會出現在忌（例如「去交大面試」），只寫 `good` 的只會出現在宜。有 `bad` 的項目至少要有 `good_max + bad_max` 條 |
| `colors.json` | 幸運色：`name`、`hex` |
| `rules.json` | 宜忌數量範圍、幸運數字範圍、祈福每日次數與加分、排行榜顯示人數（`size`）、本週排行最少天數（`week_min_days`，1～7） |
| `achievements.json` | 成就，詳見下方「成就設定」 |

### 成就設定

每個成就都有 `name`、`description`、`type`，可選 `icon`（emoji，預設 🏆）、`threshold`（門檻，預設 1）和 `rare`。`rare: true` 的是稀有成就：在 `/成就` 裡另外列一區，沒解鎖前看不到條件。

| type | 條件 | 額外欄位 |
|---|---|---|
| `draw_total` | 累計抽籤次數 | |
| `streak` | 目前連續簽到天數 | |
| `level_count` | 累計抽到某等級的次數 | `level` |
| `level_consecutive` | 到今天為止連續 N 天都抽到某等級 | `level` |
| `level_sequence` | 到今天為止連續幾天，依序抽到這些等級（由舊到新） | `levels`，例如 `["大吉", "大凶"]` |
| `level_all` | 每個等級都抽到過 | |
| `good_count` / `bad_count` | 某項目出現在宜／忌的累計天數 | `activity` |
| `lucky_number` | 抽到某個幸運數字的次數 | `number` |
| `combo` | 同一天同時符合：抽到某等級、宜裡有某項目、忌裡有某項目（沒寫的條件不限） | `level`、`good`、`bad` 至少一個 |
| `bless_given` / `bless_received` | 累計送出／收到的祈福次數 | |

項目名稱和等級名稱寫錯，或指定了不可能出現的組合（例如要求只會出現在忌的項目出現在宜），bot 啟動時就會報錯。

注意事項：

- 修改權重或詞庫，會讓**當天還沒抽的人**結果改變；已經抽過的人保留當時存下的結果。

## 資料庫

第一次啟動會自動建立資料表（`CREATE TABLE IF NOT EXISTS`），不需要手動 migration。

| 資料表 | 用途 |
|---|---|
| `draws` | 每人每天一筆抽籤結果，宜忌存成快照 |
| `streaks` | 目前與最佳連續天數 |
| `blessings` | 祈福紀錄 |
| `achievements` | 已解鎖的成就 |
| `guild_members` | 誰在哪個伺服器用過指令，排行用來篩選本伺服器成員 |

從舊版升級時，啟動會自動從 `draws` 補建 `guild_members`，不需要手動處理。

## 部署（systemd）

程式碼由 root 擁有，bot 用專屬帳號 `fortune` 執行，只能讀程式碼。資料庫和 log 放在 `/var/lib`、`/var/log` 底下，只有 bot 自己讀寫得到。

```bash
sudo useradd --system --no-create-home --shell /usr/sbin/nologin fortune
sudo git clone https://github.com/zhenzheHz/draw-a-fortune.git /opt/draw-a-fortune
cd /opt/draw-a-fortune
sudo python3 -m venv .venv && sudo .venv/bin/pip install -r requirements.txt
sudo cp .env.example .env && sudo nano .env       # 填入 DISCORD_TOKEN
sudo chown root:fortune .env && sudo chmod 640 .env
sudo cp deploy/*.service deploy/*.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now fortune-bot fortune-backup.timer
```

- 資料庫：`/var/lib/fortune-bot/fortune.db`
- log：`journalctl -u fortune-bot -f`，或 `/var/log/fortune-bot/bot.log`（自動輪替，保留 5 份 × 5MB）
- 每日備份：`fortune-backup.timer` 在台北時間 04:00 執行，備份到 `/var/lib/fortune-bot/backups/`，保留最新 14 份
- 還原：`sudo systemctl stop fortune-bot`，用備份檔覆蓋 `fortune.db`，同時刪除 `fortune.db-wal`、`fortune.db-shm`，確認檔案擁有者是 `fortune`，再啟動
- service 檔已經開啟 systemd 的沙箱設定：唯讀系統、沒有額外權限、只能連網路

## 安全

- **不要把 `.env` 或 token 放進 git**，`.gitignore` 已經排除。token 外洩時，到 Developer Portal 的 **Bot → Reset Token** 重設。
- 使用者名稱放進訊息前會跳脫 markdown，避免被塞偽裝連結。祈福訊息只會 ping 被祈福的人，不會觸發 `@everyone` 或身分組。
- 排行只顯示使用者在**這個伺服器**的名稱，不會把其他伺服器的暱稱帶過來。
- 回報漏洞請看 [SECURITY.md](SECURITY.md)。

## 測試

```bash
pip install -r requirements-dev.txt
pytest
```

推到 GitHub 後，GitHub Actions 會在 Python 3.11～3.13 自動跑測試。

- `tests/test_fortune.py`：
  - 同一使用者同一天結果一致，即使換了 `PYTHONHASHSEED` 也一樣
  - 換日後結果會變，並以台北時間的午夜為換日界線
  - 宜忌數量正確、不重複，且同一條不會同時出現在宜和忌
- `tests/test_blessing.py`：每日 3 次上限、不能對自己用、隔天重置、祈福加分會計入分數與排行
- `tests/test_achievements.py`：各種成就類型的判定，例如宜忌計數、幸運數字、組合條件、等級順序，以及只通知一次
- `tests/test_leaderboard.py`：排行只列本伺服器成員、本週最少天數、舊資料升級
- `tests/test_streak.py`：連續簽到累加、斷掉歸零、同一天不會重複寫入

## 專案結構

```
bot.py              進入點、logging、指令同步、全域錯誤處理
config.py           讀 .env
db.py               SQLite 資料層
core/               純邏輯（抽籤、詞庫載入、時間工具），不依賴 Discord
cogs/               fortune / stats / blessing / achievements
data/               詞庫與規則
deploy/             systemd service 與 timer
scripts/backup_db.py
tests/
```

## 授權

[MIT](LICENSE)
