# 音源开发规范

## 1. 清单边界和版本

索引版本 `schemaVersion` 为 1。每个清单的 `id` 必须与目录同名，匹配 `^[a-z0-9][a-z0-9-]*$`，保留 `local-audio`。必填字段还包括 `name`、`version`、`lang`、`type`、`description`。从 `1.0.0` 开始递增三段式数字版本。

- `api_json` 提供 HTTPS `baseUrl` 和 `rules`。至少提供最近更新、搜索、分类或榜单之一。旧 `endpoints` 字段仅供兼容，新增能力写入 `rules`。
- `rss` 在 `auth.fields` 中声明 `feedUrl` 供用户填写订阅地址。不要在仓库里存放个人订阅信息。
- 需要新交互时，优先使用既有规则。清单不能执行脚本或改变播放器界面。具体站点的名称、分类、接口、字段和请求参数只在音源仓库维护。
- 客户端绑定安装时的索引地址、音源类型与服务地址。不要通过同 ID 升级替换服务地址。域名迁移时使用新 ID 并提供迁移说明，或提示用户卸载后重新安装。卸载会清除该源的本机配置。

## 2. `SourceManifest` 新增字段说明

### 2.1 请求头

`headers` 用于 API 请求，`playback.streamHeaders` 用于媒体请求。两者只保存公开、固定的头部信息。账号配置由用户在客户端独立填写。

### 2.2 登录与账号状态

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

原生登录保留 `mode = web_login`。在 `nativeLogin` 中填写 `format = base64_json`、同源相对路径 `path`、公开的腾讯验证码 `captchaAppId`、同源的 `termsUrl` 与 `privacyUrl`。在 `fields` 中把 `account`、`password`、`ticket`、`random` 分别映射到对应的 JSON 字段名。要求 `checkEndpoint`、`userInfoFields.userId`、`rules.statusField`、`rules.successValues` 同时有效。账号资料可映射 `nickname`、`avatarUrl`、`vipExpireMs`、`feeType`。

### 2.3 播放、音质与缓存

`playback.qualities` 中的每项需要唯一的 `id`、展示名 `label`、接口参数 `paramValue` 和格式 `format`。如果设置了 `defaultQuality`，它必须对应一个已声明的音质 ID。可选的 `bitrateKbps` 为正整数。

`supportsDownload` 和 `exportable` 描述音源提供的离线能力。`streamHeaders` 与 API 请求头分开声明。不要把站点身份信息带到其他媒体域名。声明 `decryption` 前需要核对客户端支持的媒体格式，无法解析的响应应明确报错。

### 2.4 JSON 请求与字段映射

```json
{
  "rules": {
    "responseFormat": "json",
    "statusField": "status",
    "successValues": [0, "0"],
    "messageField": "msg",
    "latest": {"path": "/books?page={page}", "itemsPath": "books"},
    "detail": {"path": "/book?id={bookId}", "dataPath": "data.book"},
    "chapters": {
      "path": "/chapters?id={bookId}&page={page}&size={pageSize}",
      "itemsPath": "data.list",
      "totalPath": "data.count",
      "fields": {"id": "chapterId", "title": "name", "streamUrl": "mediaUrl"}
    }
  }
}
```

| 字段 | 约定 |
| --- | --- |
| `method`、`path` | GET 或 POST，参数放在相对路径的查询串中。路径以单个斜线开头，拼接在服务地址之后 |
| `itemsPath`、`dataPath`、`totalPath` | 列表、对象和总条数的点路径，允许数组下标，如 `books.0.sections` |
| `fields` | 键为客户端字段，值为响应路径。字符串可用 `a\|b` 作为回退，标签可用逗号合并多个路径 |
| `search` | 使用 `{query}` 接收已编码的关键词 |
| `detail`、`chapters` | 使用 `{bookId}`，详情返回书籍对象，章节返回数组 |
| `stream` | 可使用 `{bookId}`、`{chapterId}`、从 1 开始的 `{section}` 和音质参数 `{quality}` |

### 2.5 收听记录

`rules.recent` 必须是鉴权 GET，配置 `itemsPath` 和字段 `id`、`lastSection`、`lastPositionSec`。另提供 `chapterId` 和 `updatedAt`，用于优先按章节 ID 续播并保护较新的本机进度。客户端按 `rules.progressSync.match` 中的整型常量筛选记录，写入时使用同一组常量。

`rules.progressSync` 指定写入用的相对路径 `path`、列表字段名 `listField`、固定参数 `match` 和字段名映射 `fields`。POST 的 JSON 外层字段与内层列表同名，外层值是内层对象序列化后的字符串。参见[懒人听书清单](../sources/lrts/manifest.json)。`section` 和 `page` 从 1 开始，`positionSec` 是媒体位置，`listenedSec` 是本次实际收听的整秒增量。客户端不会因超时重复提交。

验收时先检查账号资料，再用同一账号的另一台设备对照章号和位置。测试时长需扣除暂停、缓冲及跳转，并在平台端核对统计结果。接口成功响应只能证明服务收到了请求。

## 3. 分类和榜单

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
- 所有列表需要 `itemsPath`，分页支持 `{page}`、`{pageSize}` 和 `{offset}`。章节未声明分页占位符时只读取一次。章节直链用 `fields.streamUrl`，单独的播放接口用 `stream.fields.url`。
- 映射 `authors` 数组时，`authorFirst` 和 `authorLast` 相对于每位作者。用 `chapterItems` 指定统计章节数的数组。片头片尾时长按实际单位映射 `openingDurationMs`、`endingDurationMs` 或 `openingDurationSec`、`endingDurationSec`。章节时长 `durationSec` 始终以秒为单位。
- 对下载内容有明确格式要求时，设置 `playback.strictAudio: true`。公开接口不附加用户登录信息，需登录的动作要显式设 `requiresAuth: true`。网页登录必须与服务地址同源，登录方式由站点页面提供。客户端会限制外部应用跳转。
