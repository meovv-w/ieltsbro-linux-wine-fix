# 雅思哥机考软件 3.3.1 在 Linux / Wine / Niri 下的运行与窗口越界修复

这是非官方兼容性记录，不包含或分发雅思哥安装包及任何应用资源。

主仓库：<https://github.com/meovv-w/ieltsbro-linux-wine-fix>

备用 Gist：<https://gist.github.com/meovv-w/347e26c4a7a626233b11045f6740b8bf>

## 已验证环境

- 雅思哥机考软件 3.3.1
- Fedora 44
- Wine 11.0 Staging
- Niri 26.04
- 屏幕 3120x2080，缩放 2

本方法解决了以下问题：

- 启动器中输入 `yasi` 搜不到应用
- 从启动器打开后没有窗口
- Electron 报 `open EBADF`
- 窗口白屏
- 主窗口下半部分超出普通可用区域
- 为了适配窗口而缩放 UI，导致其他界面过小

## 1. 使用独立 Wine 前缀

建议不要与微信或其他 Wine 软件共用前缀：

```bash
export WINEPREFIX="$HOME/.local/share/wineprefixes/ieltsbro"
wine "$HOME/Downloads/IELTSBRO-Setup-3.3.1.exe"
```

本次验证的安装包 SHA-256：

```text
de5ebae13065b6039da78f1f8eecc5c22c2e9305103229b9d44df49c31a062eb
```

请从雅思哥官方渠道获取安装包，不要使用 Gist 或网盘中的二次打包文件。

## 2. 启动脚本

保存为 `~/.local/bin/ieltsbro`，然后执行 `chmod +x ~/.local/bin/ieltsbro`：

```sh
#!/bin/sh
set -eu

prefix="${IELTSBRO_WINEPREFIX:-$HOME/.local/share/wineprefixes/ieltsbro}"
executable="$prefix/drive_c/Program Files/yasige/雅思哥机考软件.exe"
state_dir="${XDG_STATE_HOME:-$HOME/.local/state}/ieltsbro"

mkdir -p "$state_dir"
export WINEPREFIX="$prefix"
export DISPLAY="${DISPLAY:-:0}"

exec wine "$executable" --disable-gpu "$@" \
  </dev/null >"$state_dir/wine.log" 2>&1
```

这里有三个必要处理：

- 标准输入输出重定向到普通文件，避免 Electron 出现 `open EBADF`
- `--disable-gpu` 避免 Wine / DXVK 下白屏
- 启动器环境缺少 `DISPLAY` 时回退到 XWayland 的 `:0`

不要添加 `--force-device-scale-factor=0.9`。它只是缩小 UI，并没有修复窗口边界。

## 3. Niri 窗口规则

加入 `~/.config/niri/config.kdl`：

```kdl
window-rule {
    match app-id=r#"^雅思哥机考软件\.exe$"#
    open-floating false
    open-maximized true
    open-maximized-to-edges false
    default-column-width { proportion 1.0; }
    default-window-height { proportion 1.0; }
}
```

验证并重新加载：

```bash
niri validate
niri msg action load-config-file
```

这条规则只影响雅思哥，不要修改全局输出缩放或所有窗口的 DPI。

## 4. 主窗口仍然越界时修补 `app.asar`

### 原因

雅思哥的 Electron 主进程读取 `screen.getPrimaryDisplay().workAreaSize`，然后把这个值直接作为 `BrowserWindow` 的宽高。

在已验证环境中，Wine 报告的是 `1555x1009`，而 Niri 中普通全宽窗口的实际可用尺寸是 `1544x980`。因此主窗口比普通窗口宽 11、高 29。应用会坚持自己的初始尺寸，仅靠窗口规则无法完全纠正。

可以用下面的命令查看窗口尺寸：

```bash
niri msg --json windows | jq '.[] | {title, app_id, size: .layout.window_size}'
```

先找出雅思哥异常尺寸，再与同屏幕上的普通全宽窗口比较：

```text
宽度修正值 = 雅思哥宽度 - 普通窗口宽度
高度修正值 = 雅思哥高度 - 普通窗口高度
```

本例为 `11` 和 `29`。不同面板高度、间距、分辨率或缩放比例需要重新计算，不能盲目照抄。

### 执行修补

先完全退出雅思哥。独立前缀可以使用：

```bash
WINEPREFIX="$HOME/.local/share/wineprefixes/ieltsbro" wineserver -k
```

然后下载本 Gist 中的 `patch_ieltsbro_window.py`，执行：

```bash
python3 patch_ieltsbro_window.py \
  "$HOME/.local/share/wineprefixes/ieltsbro/drive_c/Program Files/yasige/resources/app.asar" \
  --width-cut 11 \
  --height-cut 29
```

脚本会：

- 检查目标代码是否与已知版本匹配
- 创建 `app.asar.pre-window-fix` 原始备份，且不会覆盖已有备份
- 对主窗口宽高计算做等长修改，不改变 ASAR 内文件偏移
- 重新计算并更新 ASAR 头中的 SHA-256 完整性值
- 通过临时文件原子替换，避免写到一半留下损坏文件

重新启动后，再用 `niri msg --json windows` 检查主窗口。本例修补后为 `1544x980`，UI 仍保持 100%。

### 恢复原文件

先退出雅思哥，然后执行：

```bash
python3 patch_ieltsbro_window.py \
  "$HOME/.local/share/wineprefixes/ieltsbro/drive_c/Program Files/yasige/resources/app.asar" \
  --restore
```

软件更新可能覆盖修补。更新后应先确认版本和窗口尺寸，再重新执行。脚本找不到预期代码，或发现旧备份与新程序包不一致时，会拒绝修改。

## 5. 让 `yasi` 可以搜到

创建 `~/.local/share/applications/ieltsbro.desktop`：

```ini
[Desktop Entry]
Type=Application
Name=雅思哥机考软件 (Yasi)
Comment=雅思哥 IELTSBRO 机考软件
Exec=/home/你的用户名/.local/bin/ieltsbro
Terminal=false
Categories=Education;
Keywords=yasi;yasige;ieltsbro;ielts;雅思哥;雅思;
StartupNotify=true
StartupWMClass=雅思哥机考软件.exe
```

`.desktop` 文件的 `Exec=` 不会展开 `$HOME`，需要把 `你的用户名` 换成实际用户名。之后可以运行：

```bash
update-desktop-database "$HOME/.local/share/applications"
```

Fuzzel 等遵循 desktop entry 的启动器即可用 `yasi`、`yasige`、`ieltsbro` 或 `ielts` 搜索。

## 排查顺序

1. 没有窗口：检查 `DISPLAY` 和 `~/.local/state/ieltsbro/wine.log`
2. `open EBADF`：确认启动脚本重定向了 stdin、stdout 和 stderr
3. 白屏：确认参数包含 `--disable-gpu`
4. 窗口贴边或越界：先检查 Niri 规则，再比较窗口实际尺寸
5. UI 全面变小：移除 `--force-device-scale-factor`，不要修改全局缩放

此修补只验证过 3.3.1。请保留备份，并在考试前完整测试登录、音频、录音和模拟考试流程。
