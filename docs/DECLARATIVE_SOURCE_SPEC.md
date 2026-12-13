# EchoShelf 声明式音源规范（v1.1 兼容扩展）

本文档面向 EchoShelf 客户端本体开发者，说明如何消费 `echo-shelf-sources` 中新增的**声明式 JSON 音源规范**（以 `sources/lrts/manifest.json` 为首个参考实现），并与本体现有的 `AudioSourceProvider`、`SourceCredentialStore`、`DownloadManager` 无缝协作。

---

## 1. 向后兼容性原则

- 顶层 `schemaVersion` 保持为 `1`，现有必填字段（`id`、`name`、`version`、`lang`、`type`、`description`）保持不变。
- `headers`、`playback`、`rules` 以及 `auth` 下的新字段均为**可选扩展**，不破坏 `librivox`、`podcast-rss` 及尚未升级解析器的旧版客户端。
- `endpoints` 仍维持纯 `Map<String, String>` 结构。

---

## 2. `SourceManifest` 新增字段说明

### 2.1 `headers`（全局请求头）

```json
"headers": {
  "User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) ...",
  "Referer": "https://m.lrts.me/",
  "Accept": "application/json, text/plain, */*"
}
```

解析器发起除音频直链外的所有 API 请求时，应附带此请求头映射（尤其重要：`m.lrts.me` 对桌面 UA 会触发白屏跳转，必须携带 Mobile UA）。

### 2.2 `auth`（鉴权与登录校验扩展）

在原有 `mode`、`loginUrl`、`fields` 基础上新增：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `loginUserAgent` | `string` | `web_login` 内置 WebView 必须使用的 UA（`lrts` 必须使用 Mobile UA，避免跳转 `lanrentingshu.com/?source=m_jump` 导致白屏） |
| `checkEndpoint` | `string` | 验证当前凭据是否有效的相对路径（如 `/getUserInfo`） |
| `logoutEndpoint` | `string` | 退出登录清理会话的路径（如 `/logout`） |
| `cookieHeader` | `string` | 注入 Cookie 的 HTTP 请求头名，默认 `"Cookie"` |
| `expiredStatuses` | `Array<int \| string>` | 当响应状态码命中其中之一（如 `[481, 482, 485, 10003]`）时，判定为未登录或登录态过期，提示用户重新配置/登录 |
| `methods` | `Array<string>` | 源支持的登录方式标识（如 `["qq", "phone_sms", "password", "weibo", "xiaomi"]`） |
| `userInfoFields` | `Map<string, string>` | 从 `checkEndpoint` 响应 JSON 中提取账号展示信息的点分路径（如 `userId`、`nickname`、`vipExpireMs`、`feeType`） |
| `webView` | `object` | 内置 WebView 登录控制参数，支持 `allowExternalSchemes`（拉起 QQ 等原生 App）、`cookieDomains`、`successUrlPatterns`、`interceptRedirectHosts` |

> **WebView 拉起 QQ 登录与防白屏闭环**：
> 1. 客户端内置 WebView 使用 `loginUserAgent` 打开 `loginUrl`。
> 2. 拦截跳转请求：若 URL 协议匹配 `webView.allowExternalSchemes`（如 `mqqapi://`、`wtloginmqq2://`、`tim://`、`sinaweibo://`），通过系统 `launchUrl(..., mode: LaunchMode.externalApplication)` 拉起对应 App 完成授权后切回。
> 3. 防白屏拦截：若跳转目标 Host 命中 `webView.interceptRedirectHosts`（如 `www.lanrentingshu.com`）或路径匹配 `webView.successUrlPatterns`，立即停止加载该重定向页面，直接从 `webView.cookieDomains` 读取 Cookie 写入 `SourceCredentialStore`，再请求 `checkEndpoint` 按 `userInfoFields` 校验并展示昵称与 VIP 到期时间。
> 4. 如需切换账号，先调用 `logoutEndpoint` 或清空 WebView Cookie 后重新打开 `loginUrl`。

### 2.3 `playback`（播放、多音质与离线保存协作元数据）

用于指导本体 `PlayerController`、`DownloadManager` 及离线文件导出：

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `supportsDownload` | `bool` | 是否允许离线缓存（`lrts` 为 `true`） |
| `exportable` | `bool` | 是否支持将已缓存的未加密音频文件保存到外部存储/用户目录（`lrts` 为 `true`） |
| `mediaFormat` | `string` | 默认封装扩展名（`lrts` 为 `"m4a"`） |
| `filenameTemplate` | `string` | 导出或归档文件命名模板（如 `"{section:04d}_{title}.{ext}"`） |
| `streamTtlSeconds` | `int` | 音频流签名 URL 的有效时长（`lrts` 为 `86400` 秒 = 24 小时）。离线下载应在入队/实际下载瞬间调用 `resolveStream(chapter)` 获取最新地址，避免提前批量解析后超时失效 |
| `maxConcurrency` | `int` | 建议并发下载数（`lrts` 为 `1`，即顺序下载，与现有 `DownloadManager._drainQueue` 一致，防止高并发触发账号风控） |
| `streamRequiresCookie` | `bool` | 下载/播放音频直链本身是否需要携带登录 Cookie（`lrts` 实测为 `false`，直链托管于 `vb.stream.tencentmusic.com` TencentCOS，支持无 Cookie `200 / 206` 分片下载） |
| `fallbackHosts` | `Array<string>` | 当主 CDN 域名连接异常时可用于域名替换回退的备选节点（如 `["vb.stream.tencentmusic.com", "up.wting.info", "ws.wting.info"]`） |
| `defaultQuality` | `string` | 默认选中的音质档位 ID（对应 `qualities[].id`） |
| `qualities` | `Array<QualityOption>` | 支持的音质/格式档位列表，每项含 `id`、`label`、`paramValue`（注入 `stream` 路径的 `{quality}` 占位符）、`format`、`bitrateKbps`、`requiresVip`、`requiresDecryption`、`default` |
| `streamHeaders` | `Map<String, String>` | 请求音频直链时附带的轻量请求头（写入 `AudioStreamSource.headers`） |
| `decryption` | `object` | QMC2（TME `ekey`）解密声明，见 2.4.1 节 |

> **关于音质与离线保存的重要说明**：
> - `lrts` 实测 `quality=1` 返回官方**无加密、完整 VIP 时长**的 `48kbps .m4a`（MP4/AAC）直链（`ekey == ""`）；Android / iOS 原生播放器及 `DownloadManager` 均可直接播放与离线保存为 `.m4a`，**无需任何 DRM 解密工具，也无需转码**。
> - 更高码率档位（`quality=2/3`）返回腾讯音乐 QMC2 加密 `.mgg` 流（携带 `ekey`）。声明了 `playback.decryption.enabled: true` 的客户端会在本机解密并重新封装为标准 MP3 / OGG / FLAC，再播放或离线保存；未声明解密的旧客户端仍按 `rules.stream.rejectIfNonEmpty: ["ekey"]` 直接拦截。
> - 解密输出格式由解密后的音频头（`OggS` / `fLaC` / `ftyp` / `ID3` / `0xFF`）自动识别，不依赖输入扩展名。

### 2.4.1 `playback.decryption`（QMC2 加密流）

```json
"decryption": {
  "enabled": true,
  "ekeyField": "ekey",
  "encryptedExtensions": ["mgg", "mflac", "mmp4"],
  "outputFormat": "auto"
}
```

| 字段 | 类型 | 说明 |
| :--- | :--- | :--- |
| `enabled` | `bool` | 客户端是否应在本机解密 `ekey` 非空的加密流；`false` 时保持旧行为（拒绝加密流） |
| `ekeyField` | `string` | 从 `rules.stream` 响应 `dataPath` 中读取 ekey 的字段名，默认 `"ekey"` |
| `encryptedExtensions` | `Array<string>` | 视为加密流的 URL 扩展名（不带点），默认 `["mgg","mflac","mmp4"]`，用于 URL 扩展名强判定 |
| `outputFormat` | `string` | 目前为 `"auto"`：解密后按音频头自动选择 `.mp3` / `.ogg` / `.flac` / `.m4a` |

> **判定规则**：`ekey` 非空且（URL 扩展名命中 `encryptedExtensions`，或所选音质 `requiresDecryption: true` 且 URL 不是普通音频扩展名）时，客户端走解密；否则按普通直链播放。这样即使 `quality=1` 的接口回包附带冗余 `ekey`，也不会误解密未加密的 M4A。
>
> **解密链路**：Base64 →（可选 `QQMusic EncV2,Key:` 双层 TC-TEA）→ 8 字节头 + TC-TEA 主体 → QMC2 key（≤300 字节走 Map-XOR，>300 字节走分段 RC4）→ 按绝对偏移流式解密 → 识别标准音频头 → 若存在 `musicex` 或 `QTag` 元数据尾则剥离。

### 2.4 `rules`（声明式 JSON 解析规则）

```json
"rules": {
  "responseFormat": "json",
  "statusField": "status",
  "successValues": [0, "0"],
  "messageField": "msg",
  "latest": { ... },
  "search": { ... },
  "detail": { ... },
  "chapters": { ... },
  "stream": { ... }
}
```

每个动作块包含：

| 字段 | 说明 |
| :--- | :--- |
| `method` | HTTP 方法，目前为 `"GET"` |
| `path` | 相对 `baseUrl` 的请求路径模板，支持占位符：`{query}`（URL 编码）、`{page}`（1-based）、`{bookId}`、`{chapterId}`、`{section}`、`{quality}`（来自用户所选音质或 `playback.defaultQuality` 对应的 `paramValue`） |
| `requiresAuth` | 是否要求用户已配置凭据（`lrts` 的 `latest`/`detail`/`chapters` 免登录可用；`search`/`stream` 必须已登录） |
| `pageSize` / `maxPageSize` | 分页大小及服务端硬上限（**重要：`lrts` 的 `getBookMenu` 服务端 `pageSize` 上限为 `50`，不可传更大值**） |
| `itemsPath` / `dataPath` | 响应 JSON 中列表或单个对象的点分路径（如 `"list"`、`"data.detail"`、`"data"`） |
| `totalPath` | 总条目数路径（可用于判断是否继续翻页拉取全部章节） |
| `fields` | 目标模型字段到响应 JSON 点分路径的映射，支持两种语法：<br>• `a\|b`：回退取值（如 `"bestCover\|cover"`、`"path\|listenPath"`）<br>• `a,b`：合并为字符串数组（如 `"fatherTypeName,type"` -> `tags`） |
| `rejectIfNonEmpty` | 若目标字段非空则拒绝该流（如 `["ekey"]`，保证只接受无 DRM 加密的 `.m4a` 直链） |

---

## 3. 懒人听书（`lrts`）客户端对接要点

1. **通用解析器匹配**：在 `AppController` 中，当 `manifest.type == "api_json"` 且 `manifest.rules != null`（且未注册专用硬编码 Provider）时，自动实例化通用 `DeclarativeApiSourceProvider(manifest, credentialStore, httpClient)`。
2. **章节分页拉取**：`getChapters(bookId)` 应从 `page = 1` 开始按 `pageSize = 50` 循环请求，直到拉够 `sections` 总集数或返回列表为空（注意控制单次合并，避免书籍 2000+ 集时触发频繁请求）。
3. **章节 `section` 参数传递**：`getBookMenu` 返回每章的 `section`（1-based），建议存入 `AudioChapter.index = section - 1`（与现有 `AudioChapter` 约定一致）；调用 `stream` 规则时以 `{section} = chapter.index + 1`、`{chapterId} = chapter.id`、`{bookId} = chapter.bookId`、`{quality}`（默认取 `playback.defaultQuality` 对应的 `paramValue`）渲染路径即可（已实测 `getListenPath` 不传 `trackId` 也可稳定返回完整 VIP `.m4a` 直链）。
4. **VIP 音质锁定与加密兜底**：当前已实测唯一无加密 VIP 档位为 `standard`（`paramValue: "1"`，48 kbps `.m4a`，`ekey: ""`），而 `quality=2/3` 会返回带 704 字符 `ekey` 的 TME 加密 `.mgg`；规范支持声明多档位以便未来或其它音源按音质/格式选择，同时通过 `rejectIfNonEmpty: ["ekey"]` 兜底拦截加密流。
5. **片头/片尾跳过时长单位注意**：`rules.detail.fields` 中已修正为 `openingDurationMs` / `endingDurationMs`（懒人听书服务端返回毫秒值，例如 `12000` = 12 秒、`21000` = 21 秒，`1` 为占位值），客户端映射到 `Audiobook.defaultSkipIntroSec` / `defaultSkipOutroSec` 时须执行 `ms ~/ 1000`（小于 1000 ms 视为 0 秒）。
6. **音源图标渲染（`iconUrl`）**：客户端在「音源订阅」列表项与「发现」页源切换芯片处优先加载 `manifest.iconUrl`（圆角/圆形裁剪），当 `iconUrl` 为空或网络失败时回退默认音源图标。
7. **与 `DownloadManager` 协作**：`DownloadManager._inferExtension(uri.path)` 已内置支持 `.m4a`，且每次下载前都会实时调用 `provider.resolveStream(chapter)`，天然兼容 24 小时过期的 `vkey` 签名直链与 `maxConcurrency: 1` 队列模型。
