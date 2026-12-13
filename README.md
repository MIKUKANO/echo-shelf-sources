# EchoShelf Sources · 官方音源订阅仓库

[EchoShelf](https://github.com/MIKUKANO/echo-shelf) 的 Mihon 风格独立音源订阅仓库。音源清单与 App 本体完全解耦，App 通过订阅索引文件动态拉取与更新可用音源。

## 订阅地址

在 EchoShelf App 的「音源 -> 添加源仓库」中填写以下地址：

```text
https://raw.githubusercontent.com/MIKUKANO/echo-shelf-sources/main/index.min.json
```

## 目录结构

```text
echo-shelf-sources/
├── .github/workflows/build-index.yml  # CI 校验清单并验证 index.json / index.min.json 同步
├── schema/source-manifest.schema.json # 音源清单 JSON Schema
├── scripts/build_index.py             # 索引生成与校验脚本（支持 --check）
├── sources/
│   ├── librivox/manifest.json         # LibriVox 公开领域有声书示例源
│   └── podcast-rss/manifest.json      # 通用 RSS 播客订阅示例源
├── index.json                         # 可读格式索引
└── index.min.json                     # 客户端实际订阅拉取的压缩索引
```

## 新增或修改音源

1. 在 `sources/<source-id>/manifest.json` 新增或修改清单文件，确保目录名与 `id` 一致。
2. 运行索引构建与校验脚本：
   ```bash
   python3 scripts/build_index.py
   python3 scripts/build_index.py --check
   ```
3. 提交 `sources/` 以及更新后的 `index.json`、`index.min.json`。
