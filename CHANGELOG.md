# Changelog

格式參考 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號遵循 [Semantic Versioning](https://semver.org/lang/zh-TW/)。

## [1.0.0] - 2026-12-04

第一個公開版本。

### 新增

- `/抽籤`：每天一次，以台北時間換日；同一人同一天的結果固定。內容包含運勢等級、宜忌各 2～3 條、幸運色、幸運數字。
- 宜忌詞庫以競程和軟體工程為主，也支援只會出現在宜或只會出現在忌的項目。
- 連續簽到，中斷一天就歸零。
- `/運勢紀錄`：本月的抽籤紀錄與統計。
- `/排行`：本伺服器的今日排行與本週排行，本週排行要抽滿 3 天才會上榜。
- `/祈福`：替別人今天的分數加分，每天 3 次。
- `/成就`：35 個成就，其中 15 個是稀有成就；成就的條件類型可以在 JSON 裡設定。
- 詞庫與規則放在 `data/*.json`，改完不用重啟就會生效。
- 每天自動備份 SQLite，並附上 systemd 的 service 與 timer 設定檔。

[1.0.0]: https://github.com/zhenzheHz/draw-a-fortune/releases/tag/v1.0.0
