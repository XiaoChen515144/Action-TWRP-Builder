# 原厂基线设备树 / AERA Recovery 驱动检查

日期：2026-12-01。对象：`/home/xiaochen/OnePlus Ace 5 设备树`。原厂固件基线：`PKG110_16.0.10.500(CN01)`。本报告只评估这份原厂基线设备树，不评估相邻变体树或自定义内核兼容性。

## 结论

**按原厂 Recovery 所需的模块文件清单看，没有发现缺项；用于 AERA 的主要驱动、固件和服务文件也已提供。不过，不能据此认定所有硬件功能已完整适配或镜像已经可用。**

主要未闭环项是 MTP 接口、四类没有库存文件提供者的软依赖、完整 Wi-Fi 等可选功能，以及成品构建和实机验证。以下结论全部限定于原厂固件与当前目录。

## 已完成的原厂核验

| 检查项 | 结果 |
|---|---|
| 原厂模块来源 | vendor_boot 的 484 个，vendor_dlkm 补充 msm_kgsl，system_dlkm 补充 rfkill / libarc4，共 487 个 |
| 原厂模块严格重算 | `tools/extract_modules.py --verify` 通过；文件及已审计 metadata 变换一致，缺少输出 0 |
| 原厂 Recovery 加载清单覆盖 | 457 条、456 个唯一模块，全部有文件提供者 |
| 当前 AERA 共用模块配置 | 458 条请求、457 个唯一模块；硬依赖闭包 459 个；请求文件缺项 0 |
| 模块硬依赖文件 | 487 个库存模块均有其 .modinfo depends 所需提供者；安装 metadata 路径无缺项 |
| 已打包模块间符号 CRC | 2,515 项比较，0 冲突；此项不等于全部模块与原厂 vmlinux 的导出均已逐项比对 |
| 原厂输入镜像 | 8 个输入镜像重新计算 SHA-256，均与来源记录匹配 |
| 原厂专有驱动/资源 | 重新从 EROFS 镜像只读取得 255 个成员，逐字节及哈希核对，差异 0 |
| ELF 与依赖名 | 487 模块 ELF、120 用户态 ELF、2 固件 ELF；未发现未打包且未声明为源码提供的依赖库名 |
| 本地离线测试 | 13 项通过；首跑因测试写死的 /tmp/opencode 不存在而有两项报错，补建临时父目录后通过 |

原厂模块的 vermagic 有三个 release 字符串，属于当前固件不同分区的原样文件。本次未修改 vermagic、CRC 或签名；不能仅因 release 字符串不同而认定原厂文件不相容。

## 主要硬件覆盖

| 功能 | 文件/配置覆盖 | 未验证部分 |
|---|---|---|
| UFS / 文件系统 / 动态分区 | UFS 控制器及 PHY、ufshcd-crypto-qti、fstab、动态分区配置；原厂 boot 内建 F2FS/EROFS/EXT4/DM_DEFAULT_KEY | 实际挂载、读写和分区工具行为 |
| 屏幕 / GPU | msm_drm、msm_kgsl、Adreno EGL/GLES、gralloc/mapper/allocator 和 7 个 GPU 固件文件 | AERA 实际显示、GPU 初始化、服务注册及 namespace |
| 触控 | Synaptics S3910/TCM 相关模块；tp/23851 下 8 个固件/限制文件 | 对应触控硬件变体的 probe 和输入 |
| USB / ADB / fastbootd | dwc3-msm、相关 PHY、ConfigFS 和 init 配置 | 实际枚举和模式切换；MTP 疑点见下文 |
| 安全与解密 | KeyMint、Gatekeeper、Weaver、Secure Element、QSEECom、ssgtzd、smcinvoke 等 | HAL/TEE 注册、现有凭据和 metadata/FBE 解密 |
| 电池 / 充电 / 震动 | health 服务、充电/温度模块、震动 HAL 及资源 | 实际行为 |
| Wi-Fi 等可选功能 | 尚未构成完整可用栈 | 不应宣称已完整适配 |

## 具体未完成项

### MTP 原厂驱动接口待核实

`recovery/root/init.recovery.usb.rc:4` 创建 `functions/mtp.gs0`，第 16、26 行使用它组装 gadget。

从本次已重新验哈希的**原厂 boot.img** 提取嵌入配置，未找到传统 MTP 的 `CONFIG_USB_CONFIGFS_F_MTP` / `CONFIG_USB_F_MTP` 记录；本树也没有 MTP 命名模块。原厂内核具备 `CONFIG_USB_CONFIGFS_F_FS=y`，但它不能单独证明传统 `mtp.gs0` 已有实现。

这是一项高优先级兼容疑点：目前无法为该接线确认驱动提供者，仍需核对原厂环境实际 ConfigFS 与所用 AERA 的 MTP 用户态实现。若采用 FunctionFS MTP，必须同时匹配用户态支持、ffs.mtp 端点、挂载和模式切换，不能只改目录字符串。本次没有将此疑点写成已经在手机上复现的故障，也未直接改 USB 配置。

### 四类软依赖没有库存文件提供者

- `aw_haptic`：由 oplus_haptic 声明。
- `mtk_disp_notify`：由 oplus_bsp_uff_fp_driver 声明。
- `phy-msm-snps-hs`：由 dwc3_msm 声明。
- `qcom_tlmm_vm_irqchip`：由若干 pinctrl 变体声明。

它们不是本次 .modinfo 硬依赖文件闭包缺项，但是否由原厂内核内建、仅供其他硬件变体使用，或会影响实际加载，需要进一步核对。当前不能直接当成“已满足”。

### 可选硬件功能尚不完整

树内虽有 cfg80211/mac80211，但没有形成完整 QCA WLAN 驱动、平台配套、固件和用户态网络栈，不能认定 Wi-Fi 可用。蓝牙、移动网络、音频、相机和指纹功能也没有完成可用性验证。若目标是刷写、备份和解密等基础 Recovery 功能，不需要将它们全量打包来追求模块数量。

### 用户态驱动、权限和解密仍需成品验证

DT_NEEDED 库名检查通过不代表强符号/版本、linker namespace、dlopen、VNDK、init/VINTF 或节点权限都通过。平台库和 linker64 需要由完整 AERA 源码生成。

两份原厂继承 ueventd 规则引用缺失的 `/vendor/etc/ueventd.qcom.userdebug.rc`，原厂输入也未提供此调试文件。这是继承警告，不能据此说丢失了必需内核模块，但权限仍需运行验证。

原厂文件 SPL 为 2026-08-01；历史运行属性出现 2026-11-01。这是已有资料差异，不能仅用静态配置保证现有密钥解密。本次未改写 SPL 或密钥相关内容。

## 后续优先顺序

1. 核实并完成原厂内核下的 MTP 接线；逐项判定四类软依赖的实际必要性。
2. 用完整 AERA Android 16 源码构建，检查最终 ramdisk、用户态链接和 recovery 分区 104,857,600 字节上限。
3. 实机验证模块接受和 probe、屏幕、触控、USB、存储、HAL/TEE 和现有凭据解密。
4. 仅在确实需要时单独补齐 Wi-Fi 等可选功能。

## 范围与证据

本次未编译、未连接手机、未加载模块；原有驱动、配置等共 824 个首次库存记录的普通源文件重新比较后内容均未变化（reports 不在该计数内）。新增文件只有本报告和配套 JSON；先前误混入自定义内核分析的本次报告文件已移除。

机器记录：`reports/aera-stock-driver-audit-2026-12-01.json`，含原厂严格核验、255 个成员哈希、原厂内核配置摘要、模块检查和测试输出。

完整 AERA 源码不在本地；读取固定上游源码的尝试遇到 DNS 失败。本次使用保存的固定源码摘录及本地配置测试，不宣称完成 Android 源码构建或最新上游核验。


## 四类软依赖专项复核补充（2026-12-01）

进一步检查后，这四项应归类为“原厂遗留软依赖，未发现仅因提供者不存在就阻断当前 AERA 主模块加载的依据”，不应直接理解为必须补齐的四个 .ko。**当前处理：保留原厂模块、modules.softdep、modules.alias 和加载请求，不添加模块或伪造别名，可继续进行 AERA 构建阶段的验证。**

### 加载器证据

本次通过网页读取固定 AERA system/core 提交 `245ef44aed792314f45f58421a6c5c5fb7c06909` 的 `libmodprobe/libmodprobe.cpp`，及 Recovery 提交 `1cabc50919d2587ba986f679f946f52963130fc1` 的 `kernel_module_loader.cpp`，补充核对了真实加载路径。

Recovery 使用 Modprobe/LoadListedModules。libmodprobe 的硬依赖失败会向上传递失败；软依赖则以非严格方式尝试，调用处不据返回值中止主模块加载；缺少同名模块或匹配别名时，非严格查找也不会据此返回失败。因此，软依赖名不存在与实际主模块/硬件不可用不能直接画等号。

上述判断只适用于固定源码的静态行为，不是已经启动 Recovery 的结果。完整 AERA 构建和实机验证仍未完成；此次成功网页核对不等于已取得整套源码。

### 原厂逐项核对与处理

重新枚举同版原厂 vendor_dlkm 的 433 个模块和 system_dlkm 的 60 个模块，并核对当前 vendor_boot 模块池和 alias，没有发现这四个名称的模块提供者。六个声明它们的消费模块也没有将它们列入 ELF .modinfo depends 硬依赖。

| 软依赖 | 本次新增证据 | 当前处理 |
|---|---|---|
| aw_haptic | oplus_haptic 的原厂软依赖声明；原厂池及 alias 无同名提供者；haptic/aw8697/oplus_haptic 等实际文件已存在并有加载请求 | 保留原厂配置，不把其他震动模块改名成 aw_haptic；运行时核验震动服务和设备 |
| mtk_disp_notify | 来自 oplus_bsp_uff_fp_driver；不在其硬依赖中；原厂行写作 pre:mtk_disp_notify，固定 AERA 解析器会因分词不足而跳过该行，配置读取不会因此中止 | 保留原厂 metadata，不引入其他平台文件；本次不为消除日志改写这条原厂声明 |
| phy-msm-snps-hs | 原厂 vendor_boot 的 8 份未合并 DTB 均出现 qcom,usb-snps-eusb2-phy；已有 phy-msm-snps-eusb2.ko 与匹配 OF alias，并明确列入加载请求 | 保留现有 eUSB2 驱动与请求，不新建 hs 别名，不将 eUSB2 文件改名；验证 USB probe/枚举 |
| qcom_tlmm_vm_irqchip | pinctrl 变体的原厂软依赖声明；当前 pinctrl-msm/平台 pinctrl 模块及相应 DTB compatible 已存在，无同名硬依赖提供者需求 | 保留原厂请求；验证平台 pinctrl/中断和相关设备的实际初始化，不凭 vm 名称断言必需或已内建 |

DTB 检查来自重新验哈希的原厂 vendor_boot.img，未套用设备选中的 DTBO，也未读取手机实际设备树。它为现有 eUSB2 驱动的选择提供静态依据，不证明老的 hs PHY 驱动与 eUSB2 驱动可以互换。

后续在目标 AERA 启动环境中检查真实模块加载错误、USB 枚举、输入和震动；若主模块报 Unknown symbol、Invalid module format 或 probe 失败，再沿具体错误补本版原厂提供者或调整已证实的依赖顺序。无需为了让四条库存提示消失而修改原厂 metadata。

配套 JSON 的 softdep_followup 字段保存本次原厂分区枚举、消费者 ELF 元数据、8 份 DTB 摘要、固定源码位置和输入哈希。驱动与加载配置内容未改动。
