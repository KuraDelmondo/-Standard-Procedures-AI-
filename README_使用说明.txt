# 《Standard Procedures》简体中文汉化补丁 v1.0.0 使用说明

## 一、补丁简介

- 适用游戏：Steam 版《Standard Procedures》（Godot 4.8.0，Windows x86_64）
- 汉化范围：主菜单、联机/训练大厅、设置界面、按键提示、物品与武器名称/描述、帮助说明、弹窗提示、剧情/阵营介绍、报纸标题、人质台词、片尾名单、钱包票据等界面文本。
- 汉化方式：在游戏原版 `Standard_Procedures.pck` 基础上，新增 1 个自动加载脚本与 3 个资源文件，并修改 `project.binary` 以启用该脚本；通过 Godot 的 `TranslationServer` 在运行时提供 `zh_CN` 翻译，不修改游戏 exe/dll，也不改动 290 个已编译脚本 `.gdc` 与 1798 个场景 `.scn`。
- 字体处理：补丁内置 **Noto Sans SC Regular**（SIL OFL 1.1）作为全局回退字体，同时追加系统字体（微软雅黑/黑体等）作为二级回退，避免其它机器出现中文“豆腐块”。
- 兼容性：保留原版所有资源与格式，仅追加/修改以下 pck 条目：
  - 修改：`project.binary`（autoload 条目数 146 → 147，在 `autoload/SaveSystem` 后插入 `autoload/ZhPatch = *res://zh_patch.gd`）
  - 新增：`zh_patch.gd`、`zh_patch/zh_translations.json`、`zh_patch/zh_patterns.json`、`zh_patch/zh_font.otf`

## 二、安装 / 校验 / 恢复

> 需要 Python 3.8+（仅使用标准库，无需安装第三方包）。

### 1. 自动识别游戏目录并安装（推荐）

双击 `install_zh_patch.bat`，或在命令行运行：

```bat
python install_zh_patch.py
```

脚本会自动从注册表、Steam 库配置（`libraryfolders.vdf`）及常见路径中查找 `Standard Procedures`。本机已识别到：
`E:\SteamLibrary\steamapps\common\Standard Procedures`

### 2. 手动指定游戏目录

```bat
python install_zh_patch.py --game-dir "E:\SteamLibrary\steamapps\common\Standard Procedures"
```

### 3. 校验安装状态

```bat
python install_zh_patch.py --verify
python install_zh_patch.py --status
```

### 4. 恢复原版

双击 `restore_original.bat`，或运行：

```bat
python install_zh_patch.py --restore
python install_zh_patch.py --restore --game-dir "游戏目录"
```

### 5. 安装脚本的备份 / 校验 / 回滚机制

1. 校验随包 `Standard_Procedures.pck` 的大小与 SHA-256，损坏则中止；
2. 检查游戏目录中的 exe 与 pck；若当前 pck 不是补丁对应的原版（如游戏更新），默认拒绝安装（可加 `--force` 强制执行）；
3. 安装前将原版 pck 完整备份为游戏目录下的 `Standard_Procedures.pck.zh_backup`，并写入 `zh_patch_backup.json`；备份必须通过 SHA-256 校验；
4. 先写入同目录临时文件 `*.zh_tmp`，校验通过后再原子替换 `Standard_Procedures.pck`；
5. 替换后再次校验大小与 SHA-256；任何一步失败都会删除临时文件，若替换后校验失败会自动用备份回滚；
6. `--restore` 会先校验备份完整性，再还原并校验，保留备份文件以备再次使用。

> 安装 / 恢复前请先退出游戏。

## 三、验证结果（本机实测）

- 目录结构与版本：Godot 4.8.0 导出包（`GDPC` pck v4，11341 个原始条目，解包 MD5 全部通过）。
- 新 pck 校验：11345 个条目；除 `project.binary` 外其余 11340 个原始条目大小与 MD5 完全一致，无删除条目。
- 无头运行（`--headless --quit-after 120`）：自动加载成功，日志输出
  `[中文补丁] 已加载翻译词条=1152 句式规则=109`、`[中文补丁] 中文字体回退已安装，处理字体数=31 字体=FontFile`，无脚本错误。
- 运行时文本抓取（探针脚本临时构建，未包含在最终补丁内）：
  - 主菜单 `HOST/JOIN/PRACTICE/CUSTOMIZE/SETTINGS/GALLERY/CREDITS/QUIT` → 创建房间 / 加入游戏 / 训练模式 / 自定义 / 设置 / 图库 / 制作人员 / 退出游戏；
  - 设置与动态文本：`Master Volume - 100%` → `主音量 - 100%`、`Sensitivity - 1.0` → `灵敏度 - 1.0`、`145 FPS` → `145 帧`、`Player joined.` → `Player 加入了游戏。`、`Stole 3 wallets.` → `偷走了 3 个钱包。`；
  - 多行文本（开场光敏警告、阵营介绍、钱包/帮助提示）已能匹配实际换行符并正常翻译；
  - 按键提示（`[ Hold MMB ]`、`[ Scroll Up/Scroll Down ]`、`[ Shift + LMB ]` 等）通过动态句式规则生成中文。
- 窗口截图：开场光敏警告与主菜单按钮均正确显示简体中文，无乱码、无缺字方框。

## 四、翻译覆盖说明

- 静态词典共 1152 条，动态正则规则 109 条；覆盖静态候选文本 1155 条中的 1015 条，其余 140 条为引擎调试信息、内部标识/节点路径、占位符样例、玩家昵称与音乐署名等，故意不翻译。
- 运行时抓取 82 条独有文本中已翻译 65 条，剩余为 ASCII 艺术字、玩家名、Steam 昵称、音频署名（freesound 许可信息）、按键内部名（Ctrl/Shift/Alt/Tab）等。
- 动态文本（带数字/玩家名/按键名的格式化字符串）由 109 条正则规则匹配翻译；若个别运行时拼接文本未被词典或规则覆盖，将保持英文原文，不影响运行。

## 五、交付文件清单

| 文件 | 说明 |
|---|---|
| `Standard_Procedures.pck` | 已汉化的完整资源包（326,447,528 字节，SHA-256 `4c7caeb5f9137d27d2be5e052363c308caf63204d778713c350c722aeeb8c989`） |
| `install_zh_patch.py` | 自动安装/校验/回滚/恢复脚本（含运行方式注释） |
| `install_zh_patch.bat` | 双击安装入口（调用 Python 脚本） |
| `restore_original.bat` | 双击恢复原版入口 |
| `zh_patch_files/zh_patch.gd` | 新增 pck 条目 `zh_patch.gd` 源文件（自动加载脚本） |
| `zh_patch_files/zh_translations.json` | 新增 pck 条目 `zh_patch/zh_translations.json`（词典） |
| `zh_patch_files/zh_patterns.json` | 新增 pck 条目 `zh_patch/zh_patterns.json`（动态规则） |
| `zh_patch_files/zh_font.otf` | 新增 pck 条目 `zh_patch/zh_font.otf`（Noto Sans SC Regular，OFL 1.1） |
| `MANIFEST.json` | 机器可读的文件清单、哈希与 pck 条目变更说明 |
| `README_使用说明.txt` | 本说明 |

## 六、字体许可

`zh_font.otf` 为 Noto Sans SC Regular，版权归 Google LLC 所有，采用 SIL Open Font License 1.1 授权，允许随软件自由分发与嵌入。
