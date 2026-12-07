# 住宅保温节能改造的施工阶段的操作演示

在工程根目录对新库运行 `python3 -m service --db state/demo.sqlite3 demo`。输出逐步列出结构化响应。使用 `python3 -m service actions` 获取其余操作，`recommend-retrofit-phases` 是一个可单独调用的业务入口。按下表准备前置状态后，再执行该动作。

| 步骤 | 动作 | 核对字段或状态 |
| --- | --- | --- |
| 1 | `stage-retrofit-crews` | `accepted`、`quarantined` |
| 2 | `publish-retrofit-capacity` | `epoch`、`revision` |
| 3 | `inspect-grant-phase-coverage` | `epoch` |
| 4 | `recommend-retrofit-phases` | `status`、`epoch`、`watermark` |
| 5 | `reserve-retrofit-sequence` | `active`、`commitment_id`、`epoch` |
| 6 | `post-crew-slot-hold` | `watermark` |
| 7 | `inspect-retrofit-reservation` | `review_required`、`impediments` |
| 8 | `reserve-retrofit-sequence` | HTTP 409 |
| 9 | `recommend-retrofit-phases` | `status`、`watermark` |
| 10 | `withdraw-retrofit-reservation` | `active` |
| 11 | `post-crew-slot-hold` | `watermark` |
| 12 | `recommend-retrofit-phases` | `status`、`watermark` |
