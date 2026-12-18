# 许可、图源与数据说明

本项目是独立的比赛分析工具，与腾讯、《王者荣耀》及 KPL 赛事主办方没有隶属或背书关系。项目名称和游戏内称谓仅用于描述分析对象。

## 可复用的内容

项目原创程序、模板逻辑和原创文档按 [MIT 许可证](LICENSE) 发布。复用时请保留相应的版权声明和许可文本。MIT 适用范围不包含第三方游戏图像、商标、赛事包装、原文、第三方数据库或其独立权利。

## 图片与网络

- 英雄名称、头像地址和 KPL 标志的来源见[图片清单](assets/visual-assets.json)及[名称索引](assets/recognition/hero-index.json)。原始头像包、标志文件和图谱未随 Git 仓库分发。演示图及录屏中的小尺寸图标用于说明界面功能，相关权利归各自权利人。请勿从演示图提取游戏原画作为 MIT 资源使用。
- 生成战报或榜单时，命令行先使用本地缓存。按需联网时只请求 `game.gtimg.cn` 或 `kpl.qq.com` 上对应的公开图片地址。没有上传截图或战报的步骤。图源服务会收到正常的网络请求，包括被请求图片的路径。缓存写入前核对文件摘要、格式和尺寸。若官方源更新导致摘要不符，先确认新版来源。不要绕过校验。
- [预制五路榜](references/role-strength-rankings.html)优先显示本机图片，其次通过浏览器向官方图源请求图片。浏览器直接加载的远程图片不经过命令行摘要核验。若不希望联网，请在本机生成离线榜单。
- 仅在有权使用相关素材时缓存和使用原图。缺少图片时用姓名字徽和 BP 标识代替，真图和字徽都不参与计分。白金舞台背景为生成图，非赛事官方主视觉。更多细节见[视觉说明](references/visual-brand.md)。

```sh
python -B -X utf8 scripts/render_report.py --preview --offline --output kpl-preview.html
python -B -X utf8 scripts/role_rankings.py --offline --output offline-rankings.html
```

## 赛事资料

本届逐局数据依据[腾讯年总赛程](https://prod.comp.smoba.qq.com/leaguesite/matches/open?league_id=20260004)及其对应战报整理。各局保留公开来源。主统计与淘汰赛回放的截止时间不同，详见[主库记录](references/current-evidence.md)和[淘汰赛说明](references/playoffs.md)。

历史交叉核对与旁证包括 Liquipedia、虎扑、玩加、巅峰千强等公开页面。相关归属及适用限制见[数据来源](references/data-protocol.md)、[资料核验](references/expert-source-audit-v6.md)和[数据清单](references/data/manifest.json)。公开版排除了第三方整页存档及原始接口响应。使用者如需另行分发数据、图片或商标，请单独核对相应来源的条件。
