# 听屿 · 社区音源

这里维护听屿可以读取的 JSON 清单与订阅索引。播放器独立分发，用户自行决定订阅哪些仓库、安装哪些音源。

## 订阅

在客户端打开「音源 → 添加仓库」，粘贴下方索引地址，点「添加并同步」。安装后从「发现」选择音源。已安装的音源需要单独点「更新」。

```text
https://raw.githubusercontent.com/MIKUKANO/echo-shelf-sources/main/index.min.json
```

该地址读取主分支的索引。请先将听屿升级至 v0.8.5 或更高版本，再刷新仓库并更新音源。

| 清单 | 适合参考的功能 |
| --- | --- |
| [公版有声书](sources/librivox/manifest.json) | 公开 JSON、偏移分页、作者数组、章节直链 |
| [RSS 播客](sources/podcast-rss/manifest.json) | 用户填写订阅地址、标准 RSS 解析 |
| [懒人听书](sources/lrts/manifest.json) | 原生登录、账号信息、收听记录、分类、周期榜单、章节分页、多音质 |

懒人听书 1.5.0 保留 16 个题材关键词与 4 个榜单。在支持新版协议的客户端，打开「音源 → 懒人听书 → 登录」可用账号密码登录，也可切换到网页完成短信或第三方登录。已登录用户点「配置」可查看账号和会员信息。

「同步收听进度」和「上报收听时长」默认关闭。按需开启后点「保存配置」。云端写入和时长统计仍需实号验证。较早版本的客户端继续使用网页登录。公版有声书 1.1.0 使用声明式章节映射，需配合支持章节直链的客户端使用。

## 新增音源

1. 选择一个稳定、未占用的小写 ID，在 `sources/<id>/manifest.json` 创建清单。优先参考结构最接近的例子。
2. 按[开发规范](docs/DECLARATIVE_SOURCE_SPEC.md)填写实际能力。只声明可用的栏目与接口，不在清单或测试数据里放账号、令牌和个人订阅地址。
3. 更新已有清单时提高三段式数字版本号，保留音源、书籍、章节 ID。修改服务地址前先阅读迁移说明。
4. 在本仓库根目录执行下面的命令，将清单和生成的两个索引一起提交。

```sh
python scripts/build_index.py
python scripts/build_index.py --check
python -m unittest discover -s scripts -p "test_build_index.py"
```

使用 Python 3.12 即可完成离线检查。构建器校验路径、占位符、分类与榜单、周期、音质和版本。它不会访问内容站点。提交前还应在客户端确认搜索、书籍详情、首尾章节和播放，涉及鉴权时分别检查未登录和已登录状态。

[清单 Schema](schema/source-manifest.schema.json)可用于编辑器提示。[持续集成](.github/workflows/build-index.yml)会检查两个索引是否与清单同步，并运行离线规则测试。
