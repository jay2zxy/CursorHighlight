# Cursor Highlight - macOS 风格晃动找光标

## 项目概述
Windows 10 小工具，模拟 macOS 的"晃动鼠标放大光标"功能。来回快速晃动鼠标时，显示放大版箭头光标并隐藏原始光标，停下后缩小淡出恢复。

## 文件
- `cursor_highlight.pyw` — 主程序（.pyw 无控制台窗口，单文件，无额外资源依赖）
- `build.bat` — 打包脚本，生成 `dist\CursorHighlight.exe`

## 依赖
- Python 3.10+
- `pywin32`（`pip install pywin32`）

## 使用
- 双击 `cursor_highlight.pyw` 运行
- **来回晃动鼠标** → 大箭头出现，原光标隐藏
- **停下** → 大箭头缩小淡出，原光标恢复
- 退出：托盘图标右键 → 退出 / **Ctrl+Alt+Q**
- 自动退出已禁用（可通过 `AUTO_EXIT_MINUTES` 设置）

## 技术架构

### 晃动检测（方向反转算法）
- 每 50ms 累积鼠标位移为一个"方向段"
- 相邻段方向相反（符号取反）= 一次反转
- 1 秒内 ≥ 5 次反转 → 判定为"晃动找鼠标"
- 段移动距离门槛 > 15px，过滤微小抖动
- **单方向快速移动不会触发**，只有来回才算

### 覆盖层绘制（GDI+ 矢量箭头）
- 透明穿透窗口（WS_EX_LAYERED + WS_EX_TRANSPARENT）
- GDI+ `FillPolygon` + `DrawPolygon` 绘制抗锯齿箭头
- 箭头坐标来自 SVG path：`(12,4)(12,100)(36,76)(52,108)(66,100)(50,68)(84,68)`
- 白色填充 + 黑色边框 + MiterJoin 尖角，纯矢量无外部图片
- `UpdateLayeredWindow` 实现逐帧 per-pixel alpha 更新

### 系统光标隐藏/恢复
- 触发时（alpha > 0.5）用透明光标替换所有系统光标类型
- 消失时（alpha < 0.05）通过 `SPI_SETCURSORS + SPIF_SENDCHANGE` 恢复
- 延迟恢复实现"大光标缩回变成小光标"的视觉效果
- `atexit` 保底恢复，防止异常退出丢失光标

### 动画参数
- `GROW_SPEED = 0.15` — 放大速度
- `FADE_IN_SPEED = 0.25` — 淡入快
- `FADE_OUT_SPEED = 0.1` — 淡出慢，渐隐效果
- `HOLD_TIME = 1.0` — 显示 1 秒后开始消失

### 锁屏感知
- `WTSRegisterSessionNotification` 监听 `WM_WTSSESSION_CHANGE` 事件
- 锁屏时 `session_locked = True`，追踪线程完全停工（不检测、不绘制、不隐藏光标）
- 解锁时自动恢复正常工作
- 防止锁屏时隐藏系统光标却画不出覆盖层导致光标消失

### 安全机制
- `atexit.register(restore_system_cursor)` — 任何退出方式都恢复光标
- Mutex 防重复运行
- 自动退出功能（默认禁用，设 `AUTO_EXIT_MINUTES > 0` 可启用）
- 启动时 PowerShell 气泡通知提醒

## 可调参数（Config 区域）
| 参数 | 当前值 | 说明 |
|------|--------|------|
| `CURSOR_MAX_SIZE` | 100 | 放大后光标尺寸（px） |
| `CURSOR_MIN_SIZE` | 32 | 原始光标尺寸 |
| `GROW_SPEED` | 0.15 | 放大速度（越小越慢） |
| `FADE_IN_SPEED` | 0.25 | 出现速度 |
| `FADE_OUT_SPEED` | 0.1 | 消失速度（越大越快） |
| `HOLD_TIME` | 1.0 | 放大后持续显示秒数 |
| `AUTO_EXIT_MINUTES` | 0 | 空闲自动退出分钟数，0=禁用（默认禁用） |

## 踩过的坑
- Python ctypes 在 64 位 Windows 下，HANDLE 类型必须声明 `restype/argtypes` 为 `c_void_p`，否则溢出
- `SetSystemCursor` 会修改共享句柄，反复放大会叠加——需从注册表恢复后再放大，或用覆盖层方案
- `SystemParametersInfoW(SPI_SETCURSORS)` 需要 `SPIF_SENDCHANGE` (0x02) 才能通知所有窗口刷新
- 逐帧检测方向反转不可靠（16ms 移动距离太小），改用 50ms 窗口累积方向段
- `cursor_size` 是 float 动画值，传给 Win32 API 前必须转 int
- 放大系统光标（DrawIconEx 缩放）会严重锯齿，最终改用 GDI+ 矢量绘制
- 隐藏系统光标后恢复阈值不能太高，否则淡出过程中光标消失时间过长
- 锁屏时 `GetCursorPos`/`OpenInputDesktop` 行为不稳定，不能靠返回值猜锁屏状态，必须用 `WTSRegisterSessionNotification` 事件通知

## 构建
```bash
pyinstaller --onefile --noconsole --name CursorHighlight cursor_highlight.pyw
```
或直接双击 `build.bat`，产出 `dist\CursorHighlight.exe`（约 5.6MB）。

## TODO
- [ ] .exe 加入开机启动项
- [ ] C DLL 重写 GDI+ 渲染，减少掉帧
