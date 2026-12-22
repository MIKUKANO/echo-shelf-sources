# 听屿音源开发指南

[订阅与使用](../README.md) · [懒人听书清单](../sources/lrts/manifest.json) · [清单 Schema](../schema/source-manifest.schema.json) · [听屿客户端](https://github.com/MIKUKANO/echo-shelf)

本仓库维护服务地址、栏目、账号功能和字段映射。客户端按 `type` 选择通用解析器，根据清单声明显示入口，负责播放、书架、缓存与本机配置。只有通用协议缺少所需能力时，才需要修改客户端并补充兼容性测试。清单只包含 JSON 数据，不能执行脚本、原生代码或自定义页面操作。

## 从清单生成索引

编辑 `sources/<id>/manifest.json`，再用构建脚本生成 `index.json` 和 `index.min.json`。两份索引都是 `schemaVersion: 1`，前者便于审阅，后者用于订阅。本仓库的 `test_catalog` 检查索引只包含 `lrts`。如果在自己的仓库中增加音源，记得同步更新这项测试。

以下是最小索引示例。单个清单只取 `sources[0]` 对象，保存到 `sources/example-books/manifest.json`。示例域名用于说明数据结构，实际使用时请替换为服务地址。

列表返回 `{"books":[{"id":"1","title":"示例"}]}`，章节返回 `{"tracks":[{"title":"第一章","audio":"https://media.example.org/1.mp3"}]}`。

```json
{
  "schemaVersion": 1,
  "repoName": "示例目录",
  "repoUrl": "https://example.org/catalog",
  "sources": [{
    "id": "example-books",
    "name": "示例书库",
    "version": "1.0.0",
    "lang": "zh",
    "type": "api_json",
    "description": "公开音频示例",
    "baseUrl": "https://example.org/api",
    "rules": {
      "latest": {"path": "/books?page={page}", "itemsPath": "books"},
      "chapters": {
        "path": "/book?id={bookId}",
        "itemsPath": "tracks",
        "fields": {"streamUrl": "audio"}
      }
    }
  }]
}
```

## 音源标识、升级与下架

- 清单必填 `id`、`name`、`version`、`lang`、`type` 和 `description`。`id` 与目录同名，匹配 `^[a-z0-9][a-z0-9-]*$`，且不能重复。`local-audio` 留给客户端的本地音频。
- `api_json` 需要 HTTPS `baseUrl` 与 `rules`，至少提供最近更新、搜索、分类或榜单之一。旧 `endpoints` 字段仅供兼容。`rss` 通过 `auth.fields` 中的 `feedUrl` 收集用户填写的订阅地址。
- 首次安装前，同一 ID 按订阅顺序展示。安装后绑定实际订阅的索引地址，`repoUrl` 仅供说明。旧安装记录可从本机缓存中唯一匹配的仓库恢复归属。没有 `rules` 的旧 JSON 音源需刷新仓库并更新。
- 保持音源、书籍、章节 ID 稳定，避免书架、进度和缓存失去关联。修改清单时递增三段式数字版本号。只有来源、`type`、`baseUrl` 一致且版本更高才可原地更新。迁移服务地址时使用新 ID，或告知用户卸载后重装会清除原配置和登录信息。
- 下架时移除对应的整个 `sources/<id>/` 目录并重新生成索引。刷新后该源从可用列表消失，客户端保留已安装的清单和来源绑定。其他仓库不能以相同 ID 接管它。

## JSON 动作与字段映射

`path` 以单个斜线开头，追加到 `baseUrl` 后。动作返回 JSON 对象，列表用 `itemsPath`，单个对象用 `dataPath`，总数用 `totalPath`。支持点路径和数组下标，如 `books.0.sections`。字符串用 `a|b` 依次尝试，标签可用逗号合并多个路径。

| 动作 | 模板参数 | 返回内容 |
| --- | --- | --- |
| `latest`、`search` | `{page}`、`{pageSize}`、`{offset}`，搜索另有 `{query}` | 书籍数组 |
| `detail` | `{bookId}` | 书籍对象 |
| `chapters` | `{bookId}` 和分页参数 | 章节数组，无分页占位符时只请求一次 |
| `stream` | `{bookId}`、`{chapterId}`、`{section}`、`{quality}` | 包含 `url` 的对象，省略此动作时直接使用章节的 `streamUrl` |

- 页码和章节序号从 1 开始，偏移从 0 开始。映射 `fields` 的键是客户端字段名，值是响应字段路径。书籍至少需要 `id` 和 `title`。作者数组可用 `authors`、`authorFirst`、`authorLast`，章节数组可用 `chapterItems` 统计集数。
- 片头片尾用 `openingDurationSec`、`endingDurationSec` 表示秒，或用 `openingDurationMs`、`endingDurationMs` 表示毫秒。毫秒优先并向下取整。章节时长 `durationSec` 用秒。

`method` 支持 GET 和 POST，查询参数写在相对路径中。客户端会对搜索关键词 `{query}` 进行 URL 编码。POST 动作可在 `body` 中声明 JSON 字段，字段值支持动作占位符，例如 `{"bookId":"{bookId}","page":"{page}"}`。`headers` 仅包含公开固定的 API 请求头。公开动作默认不附加登录信息，需要登录的动作显式设置 `requiresAuth: true`。不要提交账号、令牌或个人订阅地址。

用 `rules.statusField` 指定状态字段，`successValues` 列出成功值，`messageField` 指定错误信息路径。例如，状态位于 `status`，成功值可能是数字或字符串时，可声明以下规则片段。

```json
{"responseFormat": "json", "statusField": "status", "successValues": [0, "0"], "messageField": "msg"}
```

## 分类和榜单

`rules.categories` 和 `rules.rankings` 均按数组顺序展示，各数组内的 ID 不能重复。不要用临时排名或展示名做 ID。下面是合并到 `rules` 的片段，示例路径须替换为服务实际提供的接口。

```json
{
  "search": {"path": "/find?q={query}", "itemsPath": "list"},
  "categories": [
    {"id": "history", "title": "历史", "query": "历史"},
    {"id": "books", "title": "文学", "action": {"path": "/genre?id={id}", "itemsPath": "list"}}
  ],
  "rankings": [{
    "id": "trending",
    "title": "飙升榜",
    "periods": {"week": "周榜", "month": "月榜"},
    "defaultPeriod": "week",
    "action": {
      "path": "/rank?id={id}&range={period}&page={page}&size={pageSize}",
      "itemsPath": "data.books",
      "fields": {"id": "bookId", "title": "name"}
    }
  }]
}
```

- 分类使用独立 `action` 或复用搜索的 `query`，二选一。复用搜索时沿用搜索的登录要求。榜单按接口返回顺序编号。
- 无周期时省略 `periods`、`defaultPeriod` 和 `{period}`。有周期时提供非空的键值表，将请求参数映射为用户可读的名称，默认值必须为已声明的键。
- 若 `latest` 与首榜内容重复，保留旧版客户端需要的 `latest`，同时将 `showLatest` 设为 `false`。新客户端发现页每次只加载第一页。

栏目路径可用 `{id}`、`{page}`、`{pageSize}` 和 `{offset}`，周期榜单还可用 `{period}`。`pageSize` 默认 20，`maxPageSize` 默认 50。有榜单和 `latest` 时，客户端默认展示精选入口。构建器拒绝无效栏目、重复 ID 和无效的默认周期，客户端读取旧索引时会跳过无效项、保留首个有效 ID，默认周期无效时使用第一项。

## 登录与账号信息

以下字段都位于 `auth`。`auth.loginUrl` 必须与 `baseUrl` 具有相同的 HTTPS 来源。

| 字段 | 用途 |
| --- | --- |
| `mode`、`fields` | 描述登录方式和用户可配置字段 |
| `loginUrl`、`loginUserAgent` | 网页登录入口和可选用户代理。默认使用系统 WebView |
| `nativeLogin` | 选填。提供密码表单和安全验证配置，旧客户端继续使用登录网页 |
| `checkEndpoint`、`logoutEndpoint` | 相对于服务地址的账号校验与退出路径 |
| `userInfoFields` | 账号信息的点路径。若映射 `userId`，缺失或非正整数的数字 ID 视为未登录 |
| `expiredStatuses` | 与 `rules.statusField` 一起判断登录过期 |
| `methods`、`webView.allowExternalSchemes` | 描述登录方式及允许的外部跳转。仍受客户端内置限制 |
| `webView.interceptRedirectHosts` | 对指定跳转触发账号校验。旧 `cookieDomains` 和 `successUrlPatterns` 不扩大站点授权范围 |

保留 `auth.mode = web_login` 和同源 `loginUrl`，兼容网页入口。可选的 `auth.nativeLogin` 声明密码表单。通过 HTTPS POST 提交 `account`、`password`、`ticket` 和 `random` 对应字段，按接口选择 `base64_json`、`json`、`form` 或 `md5_form`。密码编码由 `passwordEncoding` 指定。

可选的 `auth.nativeLogin.phoneCode` 独立声明短信验证。发送使用 `requestPath`、`requestFields`（phone、ticket、random、loginKey），可指定 HTTPS `requestBaseUrl`。验证使用 `path`、`fields`（phone、code、loginKey）和 POST。听屿 v0.8.12 起可用 `phoneCode.baseUrl` 独立指定短信登录的 HTTPS 服务地址，省略时继承密码登录地址。跨站登录只使用明确声明的会话字段，不转发其他站点的 Cookie。每组映射的字段名必须唯一，额外字段不得覆盖映射。短信安全验证使用本节自己的 `captchaAppId`。两个路径都应以单个斜杠开头，禁止空路径段和目录跳转。客户端会忽略无效的短信配置。

网页唤起第三方应用要求同时声明 `auth.methods` 和 `webView.allowExternalSchemes`，且跳转来自受支持的 HTTPS 主页面。声明不会生成原生 SDK 授权入口。登录结果以音源自己的账号验证为准。

登录和验证都要求明确的成功状态。客户端用返回的会话独立请求 `auth.checkEndpoint`，确认 `userInfoFields.userId` 有效后才替换本地登录信息。密码和验证结果不持久化。账号卡片支持 `nickname`、`avatarUrl`、`feeType`、`vipExpireMs`，字段可用竖线指定备用路径。

原生登录依赖 `auth.checkEndpoint`、`auth.userInfoFields.userId`、`rules.statusField` 和 `rules.successValues`。配置后分别验证未登录、登录成功和登录过期三种状态。

## 播放、音质与缓存

章节直接返回媒体地址时映射 `chapters.fields.streamUrl`。需要单独请求播放地址时，配置 `rules.stream` 并用 `stream.fields.url` 指向响应中的地址。

`playback.qualities` 中的每项需要唯一的 `id`、展示名 `label`、接口参数 `paramValue` 和格式 `format`。如果设置了 `defaultQuality`，它必须对应一个已声明的音质 ID。可选的 `bitrateKbps` 为正整数。

`supportsDownload` 和 `exportable` 描述音源提供的离线能力。不要把站点身份信息带到其他媒体域名。声明 `decryption` 前需要核对客户端支持的媒体格式，无法解析的响应应明确报错。

设置 `playback.strictAudio: true` 后，客户端下载时会检查音频文件头，拒绝过短或无法识别的响应。`playback.streamHeaders` 只保存公开的固定媒体请求头。

## 收听进度与实际时长

- 仅同时声明 `rules.recent` 和 `rules.progressSync` 的音源显示同步设置。用户自行开启进度同步，时长上报另行开启。两个选项均默认为关，更换会话后重置。
- 打开书籍详情后按 `recent` 发起鉴权 GET。按 `id` 和 `progressSync.match` 过滤记录。优先匹配 `chapterId`，缺失时按从 1 开始的 `lastSection` 匹配章节。位置 `lastPositionSec` 用秒。已有本机进度时，只有可比较且更新的 `updatedAt` 才能覆盖，正在播放的书保持不动。
- `progressSync.path` 接收同源 HTTPS POST。客户端把单条记录放进以 `listField` 命名的数组，将整个对象序列化成字符串后放到同名外层字段。记录包含 `match` 中的整型常量，动态字段名按 `fields` 映射。可用键为 `bookId`、`chapterId`、`title`、`section`、`page`、`positionSec`、`updatedAt`、`listenedSec`，时间格式为本机时间 `yyyy-MM-dd HH:mm:ss`。
- 实际播放累计约一分钟、暂停、切章和结束时提交。时长只包括上次提交后实际播放的整秒，关闭时为 0。暂停、缓冲、跳转和纯离线播放不计入。网络失败保留本地进度，不自动重发时长。

`recent` 必须声明 `requiresAuth: true`、`itemsPath` 和 `fields` 中的 `id`、`lastSection`、`lastPositionSec`。建议同时映射 `chapterId` 和 `updatedAt`。`progressSync.fields` 的八个映射值必须互不相同，且不能与 `match` 的键重叠。`section` 和 `page` 从 1 开始。

## 福利任务边界

懒人听书的福利页使用任务状态机。客户端先取得任务 ID、任务类型和所需时长，完成目标页面计时后再提交完成动作。广告奖励还需要广告 SDK 提供一次性验证材料，例如 `traceId`、广告 ID 或奖励 token。

当前声明式清单没有福利任务字段，本体也不会把未知接口当作后台签到或自动领奖。音源不得把福利接口塞进 `latest`、`collection`、`recent` 或 `progressSync`。未来若增加福利协议，必须单独声明任务列表、用户主动触发的完成动作、验证材料和结果校验，并保证失败不会重复发放奖励。未完成协议前，清单只维护书目、播放、收藏和收听进度。

## 构建与验证

在音源仓库根目录使用 Python 3.12 执行以下命令。离线检查不访问内容站点。提交时包含清单和两个生成的索引，[持续集成](../.github/workflows/build-index.yml)会检查它们是否一致。

```sh
python scripts/build_index.py
python scripts/build_index.py --check
python -m unittest discover -s scripts -p "test_build_index.py"
```

### 验证客户端兼容性

将 `echo-shelf` 和 `echo-shelf-sources` 放在同一目录下。在客户端 `echo-shelf` 根目录执行以下命令，验证安装和本机配置读写。

```sh
flutter pub get
flutter test --dart-define=SOURCE_INDEX=../echo-shelf-sources/index.min.json test/source_isolation_test.dart
```

要同时验证升级和下架，在修改前将旧索引另存为两个仓库旁的 `previous-index.json`，生成新索引后仍在客户端根目录运行以下测试。

```sh
flutter test --dart-define=SOURCE_INDEX=../echo-shelf-sources/index.min.json --dart-define=SOURCE_PREVIOUS_INDEX=../previous-index.json test/source_isolation_test.dart
```

### 真机验收

- 检查搜索、分类和榜单顺序，打开书籍详情，分别播放首尾章节，验证分页、音质切换和离线缓存。
- 对需要登录的音源，分别走原生和网页登录，检查账号资料与退出后的状态。
- 在两台设备上用同一账号核对续播章节与位置，确认较旧的云端记录不会覆盖本机新进度。验证时长时扣除暂停、缓冲及跳转，再到平台端核对统计。请求成功并不能证明平台已计入时长。
