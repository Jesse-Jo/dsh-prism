# PrismMCP

让支持 MCP 的 AI Agent 使用本机的 GraphPad Prism 作图、改图、统计和拼版。

**需要：** Windows、已激活的 Prism 10.1.2、Python 3.10 以上。

## 安装

```
cd graphpad-portable
python graphpad-lab\setup_clients.py
```

显示 `Self-test: OK` 后，把打印出的对应配置贴进你的 Agent，再重启它。

**DSH：** 在 DSH 中安装本地插件 `graphpad-plugin`（`dsh plugin add "<路径>\graphpad-portable\graphpad-plugin"`），不用填路径。插件页顶部显示“已就绪”即可；没找到 Python 时那里会说明。

找不到 Prism 时，在下面的设置里选 Prism 的安装文件夹，或把环境变量 `GP_PRISM_EXE` 设为 `prism10_EN.exe` 的完整路径。只能用英文版 Prism。

## 使用

先关闭 Prism（开着时工具会等你关掉，最多 60 秒），再直接向 Agent 说明要画的图。结果是可继续编辑的 `.pzfx` 和导出的图片。

## 设置

默认导出格式（可加 `.prism`）、分辨率、输出文件夹、完成后打开什么、统计说明的语言、用哪一个已装的 Prism，可以这样改：

- DSH：插件页 → GraphPad Prism 本地桥接，文件夹点“浏览…”选择；
- 其它 Agent：直接说，例如“以后都导出 PDF，存到 D:\figures”。

设置保存在 `%APPDATA%\PrismMCP\settings.json`，更新不会丢。

## 更新

```
git pull
cd graphpad-portable
python graphpad-lab\setup_clients.py
```

然后完全退出并重启 Agent。0.7.0 起 DSH 不再需要 `--write-dsh`。

`git pull` 提示 `cordis.patch.yml` 会被覆盖时（0.7.0 以前的版本在里面写了路径），先运行 `git checkout -- graphpad-portable/graphpad-plugin/cordis.patch.yml`，再重复上面三步。用 ZIP 下载的，重新下载并解压覆盖到原位置。
