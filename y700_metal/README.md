# Y700 第四代 TurnipMetal 适配

测试设备为联想拯救者 Y700 第四代 TB322FU，系统为 macOS 27.3（26C62）。感谢 [yzddmr6/onepluspad-2pro-macos](https://github.com/yzddmr6/onepluspad-2pro-macos) 和上游贡献者。[构建步骤](../BUILD.md#turnipmetal-v0150) 使用固定的 v0.15.0 源码及配套预编译文件。

## 适配范围

- [准备系统组件](stage.py) 将 TurnipMetal 驱动和着色器编译器一同放入 Project 卷，更新图形探针和视频组件，移除旧的 NativeAdrenoMetal 插件与 Vulkan 转译库。
- [链接内核](link.py) 采用 v0.15.0 的 GPU、显示、视频、热管理等模块。触控、双 USB、扬声器、实体按键等继续沿用 Y700 板级适配，GPU 使用本机 ZAP 固件。
- [显示适配](display.py) 按上游对象摘要核对布局，适配 1904 × 3040 面板、左右各 952 像素的双显示管线和 UBWC 压缩帧，保留硬件翻页。
- [时序上报](gop.cpp) 把当前时序放在列表首位，避免启动时先列出 60 Hz、硬件却仍在 120 Hz 的情况。[刷新率切换](../y700_refresh/dpu_refresh.cpp) 检查两路显示接口与 DSI 控制器的读回、锁存和垂直同步。失败时保留上一次确认的档位，下次请求重新检查。
- [打包](pack.py) 按基线启动文件的长度重新编码 Project 卷，复核逻辑内容、信任缓存和触控坐标。只生成本地候选文件，不操作平板。

## 实机验证

[Metal 探针](results/metal.txt) 确认系统加载 TurnipMetal，设备名为 Qualcomm Adreno 830。接口 `0x4133` 可以打开，图像同步通过 8 轮、线程组同步通过 22 项、跨渲染步骤的读写通过 4 项。

在横屏 1520 × 952 点、2 倍缩放下按 60 → 90 → 120 → 165 → 60 Hz 顺序切换。每档用 CVDisplayLink 采集约 4 秒，CoreGraphics、驱动时序 ID 和同步回调相符。[切换和拖窗记录](results/display.txt)

| 系统档位 | 驱动时序 ID | 实测同步回调频率 |
| --- | --- | ---: |
| 60 Hz | 1001 | 59.987 Hz |
| 90 Hz | 1002 | 90.000 Hz |
| 120 Hz | 1000 | 120.001 Hz |
| 165 Hz | 1003 | 165.011 Hz |

查看当前档位可读 `NativeGopDisplay` 的 `Y700ActiveRefreshHz` 与 `DPTimingModeId`。驱动字段 `sm8750-dpu-refresh-mhz` 记录启动时的采样值。CVDisplayLink 测的是系统回调节奏，面板物理扫描率还需要单独测量。

### 120 Hz 拖窗

沿用 [原有移动窗口](../y700_display/measure.ps1) 的 580 × 250 点 AppKit 窗口，每轮移动约 6.5 秒，在中间约 4 秒读取 `erhai-bench frames` 的呈现计数。本次未启用全局图形追踪。

| 第 1 轮 | 第 2 轮 | 第 3 轮 | 平均 |
| ---: | ---: | ---: | ---: |
| 119.123 FPS | 119.727 FPS | 119.660 FPS | **119.50 FPS** |

整个移动窗口测试期间，硬件翻页从 1,177 增至 3,502，复制计数保持为 0。未记录解码错误、欠载、锁存延迟或翻页超时。手动检查显示和触控正常。旧驱动在同机相同同步节奏下平均为 119.10 FPS。两次结果都接近刷新上限，不能由此推算游戏帧率或功耗。

## 离线验证

根目录 `bash check.sh` 包含[四档切换模型](test_modes.cpp)，覆盖 16 种组合与 96 个失败及恢复场景。完成构建后运行 `bash y700_metal/check.sh`，还会检查实际启动文件、APFS、触控、[双管线翻页模型](../analysis_y700/turnipmetal-v015/verify.sh) 和上游 8 组 GPU 与 Metal 主机测试。发布仓库重新构建的内核集合与实机测试版逐字节一致。

完整系统、设备身份、分区备份和可执行文件不随本仓库发布。请勿把其他设备的分区地址用于自己的平板。
