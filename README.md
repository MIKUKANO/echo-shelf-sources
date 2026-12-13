# EchoShelf Sources · 官方音源订阅仓库

[EchoShelf](https://github.com/MIKUKANO/echo-shelf) 的独立音源订阅仓库。音源清单与 App 本体完全解耦，App 通过订阅索引文件动态拉取与更新可用音源。

## 订阅地址

在 EchoShelf App 的「音源 -> 添加源仓库」中填写以下地址：

```text
https://raw.githubusercontent.com/MIKUKANO/echo-shelf-sources/main/index.min.json
```

## 目录结构

```text
echo-shelf-sources/
├── .github/workflows/build-index.yml  # CI 校验清单并验证 index.json / index.min.json 同步
├── docs/DECLARATIVE_SOURCE_SPEC.md    # 声明式 JSON 音源规范与客户端对接指南
├── schema/source-manifest.schema.json # 音源清单 JSON Schema
├── scripts/
│   ├── build_index.py                 # 索引生成与校验脚本（支持 --check）
│   └── test_source.py                 # 本地真实接口联调自测脚本
├── sources/
│   ├── librivox/manifest.json         # LibriVox 公开领域有声书示例源
│   ├── lrts/manifest.json             # 懒人听书 M 站声明式音源（支持登录态与 VIP M4A 直链）
│   └── podcast-rss/manifest.json      # 通用 RSS 播客订阅示例源
├── index.json                         # 可读格式索引
└── index.min.json                     # 客户端实际订阅拉取的压缩索引
```

## 新增、验证或修改音源

1. 在 `sources/<source-id>/manifest.json` 新增或修改清单文件，确保目录名与 `id` 一致。
2. 运行索引构建与校验脚本：
   ```bash
   python3 scripts/build_index.py
   python3 scripts/build_index.py --check
   ```
3. （可选）对声明式 JSON 源运行真实接口冒烟测试：
   ```bash
   # 免登录测试榜单、详情与章节接口
   python3 scripts/test_source.py lrts
   # 如需验证搜索与播放流，通过环境变量传入本人登录 Cookie（不落盘）
   ECHO_SHELF_COOKIE="..." python3 scripts/test_source.py lrts --query 剑来
   ```
4. 提交 `sources/`、`docs/` 以及更新后的 `index.json`、`index.min.json`。
