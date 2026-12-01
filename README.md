# OnePlus Ace 5 — OrangeFox / AERA 专用设备树

面向 **PKG110 / OP5D2BL1、ColorOS 16.0.10.500** 的实验性 Recovery 设备树。
硬件配置共用；OrangeFox 和 AERA 使用各自的配置。当前只完成设备树整理和离线检查，**尚未编译、启动或验证现有凭据解密，不是可直接刷写的成品**。

这份树从保留的原厂 boot/recovery/vendor_boot 和 EROFS 分区镜像重新提取文件，没有恢复已删除的旧设备树，也没有采用主线内核 DTS 作为实际启动设备树。

**模块与驱动来源要求（2026-11-30 用户确认）：只使用本机 `PKG110_16.0.10.500(CN01)` 原厂固件中的内核模块、设备专有驱动和硬件固件，不采用 oki 或其他第三方内核包中的对应文件。** 当前 oki 内核的信息仅用于兼容性核对，不作为模块或驱动来源；Recovery 本体及通用平台库仍由选定的 OrangeFox/AERA 源码构建。

## 设备与范围

| 项目 | 本树采用的信息 |
|---|---|
| 设备 | 一加 Ace 5，PKG110 / OP5D2BL1 |
| 平台 | SM8650 / pineapple，ARM64 |
| 用户确认的当前系统 | ColorOS 16.0.10.500 |
| 原厂文件基线 | PKG110_16.0.10.500(CN01) |
| 当前运行内核（仅兼容性背景） | oki 自定义 6.1.141；不作为本树模块或驱动来源，ABI 尚未验证 |
| Recovery | 独立 A/B recovery，100 MiB，header v4，ramdisk-only |
| 构建源码目标 | OrangeFox fox_16.0 / AERA aera-16.0，固定参考见 docs/SOURCES.md |
| 解密目标 | 保留现有 FBE v2、metadata encryption、wrapped keys 和用户凭据 |
| 当前操作边界 | 仅设备树、原厂文件提取与离线核验；未编译、未连接手机 |

## 已整理的内容

- `AndroidProducts.mk`、产品定义、BoardConfig 和两个项目的独立配置。
- 按本版 OTA 逻辑分区清单、原厂 recovery/vendor_boot fstab 生成的分区配置。
- 487 个原厂内核模块：vendor_boot 的 484 个，加 KGSL、rfkill、libarc4。
- 模块直接位于 `/lib/modules`；`/vendor/lib/modules` 是指向它的链接。
- 原六份 metadata 保存原件；安装用 `modules.dep` 的必要依赖补充有明确变换记录。
- KeyMint、Gatekeeper、Weaver、Secure Element、QSEECom、ssgtzd、boot、health 和震动服务及依赖。
- 原厂 Synaptics S3910 的 8 个固件/限制文件，以及 ODM 震动资源。
- AERA 单独使用本机 SM8650 的 Adreno EGL/GLES、gralloc/mapper/allocator、匹配的 stock nativewindow 及依赖、GPU 固件。
- ConfigFS USB 接线：保留固定源码的 ADB/sideload/fastbootd 生命周期，另提供 MTP 扩展。
- 原厂文件来源、哈希、ELF 结构及依赖检查工具、解析器和配置测试。

AERA 的图形 ELF 通过 `TARGET_RECOVERY_DEVICE_DIRS` 的两个 `recovery/root` 覆盖目录安装，先通用硬件、后 AERA profile。OrangeFox 使用通用目录。构建类型为允许的 `Alpha`，设备版本仍标注 `UNTESTED`。

**这些是文件与配置的静态覆盖，不代表全部硬件已工作。** WLAN、移动数据、音频和指纹功能没有作为本次初始适配的已验证功能。

## 目录

```text
BoardConfig.mk                  共享配置与源码项目选择
twrp_OP5D2BL1.mk                 两个项目共用的产品入口
device-OP5D2BL1.mk               产品、VNDK、动态分区与 AERA 附加文件
aera_OP5D2BL1.mk                 AERA 原生变量
config/common.mk                架构、分区、镜像和通用 Recovery 配置
config/crypto.mk                FBE/metadata/OMAPI 与真实文件版本
config/modules.mk               有来源依据的模块请求
config/orangefox.mk             OrangeFox 差异配置
config/source-libraries.mk      必须由 Recovery 源码提供的平台库
config/blobs-aera.mk            仅 AERA 启用的 recovery overlay 接线
recovery.fstab                  主要分区和加密参数
recovery/root/                  两个项目共享的 ramdisk 文件
profiles/aera/recovery/root/    仅 AERA 打包的图形文件
provenance/                     原厂哈希、来源、依赖和变换记录
tools/                         提取、生成与离线检查
tests/                         解析器边界与双项目配置接线测试
reports/                       离线检查结果
docs/                          用户确认信息、源码基线、验证边界
```

## 如何放入源码

完整目录应放在对应 Android 源码的：

```text
device/oneplus/OP5D2BL1/
```

两个项目使用同一个产品名 `twrp_OP5D2BL1`。BoardConfig 根据实际 recovery 源码中是否存在 `aera_config.mk` 或 `orangefox.mk` 选择对应配置，不把更换项目名称当成适配。

将来准备源码时，分别在 `source build/envsetup.sh` 之前设置 `AERA_BUILD_DEVICE=OP5D2BL1` 或 `FOX_BUILD_DEVICE=OP5D2BL1`；产品选择为 `twrp_OP5D2BL1-bp2a-eng`。本次没有执行源码同步、lunch 或编译，也没有提供自动刷写脚本。

## GitHub Actions 构建 AERA

已添加面向本原厂设备树的手动构建工作流，使用 AERA Android 16 源码。上传仓库后，在 **Actions → AERA Recovery - OnePlus Ace 5 → Run workflow** 触发。首次设置、参数与产物说明见 [docs/AERA_ACTIONS.md](docs/AERA_ACTIONS.md)。当前仅完成自动化配置与本地检查，尚未运行云端构建。

## 离线检查

在设备树目录下运行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python3 tools/verify_tree.py --report reports/tree-check.json
```

原厂模块的严格重算核验需要保留的原厂镜像和 host EROFS 工具，使用 `tools/extract_modules.py --verify`。工具重算原始 484 模块及明确审计的 DLKM 补充，不会把任意改动当成合法差异。运行方法与实际检查记录见 `docs/VALIDATION.md`。

`verify_tree.py` 检查已打包对象，并把尚待源码构建的 Bionic/平台库和解释器单独列出。**它不会把设备树检查通过说成成品 ELF、强符号版本、实际 linker namespace 或解密通过。**

## 数据与密钥

- 保留原厂 FBE 和 metadata encryption 参数，不关闭加密。
- `ro.crypto.metadata_init_delete_all_keys.enabled=false`。
- 删除本树 fstab 中自动 `formattable/check/resize/first_stage_mount` 标志，不以初始化或格式化代替失败处理。
- persist 按 `ro,noload` 挂载；modem 固件卷按当前 slot 只读挂载。
- 安全栈在挂载脚本确认挂载源和只读选项后才请求启动；失败记录到 `/tmp/ace5-security-setup.log`，不自动降级为可写挂载。
- 不从旧 Recovery 复制存在来源差异的 TA；运行时使用当前 slot modem 卷。

这些约束不是整个 Recovery 的只读保证，也不保证第三方 HAL 完全没有副作用。不能据此跳过备份和后续运行验证。

## 仍需闭环

1. **oki 内核兼容性**：原厂模块的 release 字符串不完全一致，不能只凭共同的 `6.1.141` 判定兼容。需要当前 oki 的 boot/源码提交、配置及导出符号信息。
2. **安全补丁差异**：固件文件为 `2026-08-01`，历史运行属性为 `2026-11-01`。本树使用固件文件值，不伪造 `2099-12-31`；实际启动后的属性和已有密钥关系仍需验证。
3. **成品验证**：分别编译两套项目后检查 100 MiB 大小限制、原生链接、所有用户态 ELF 的解释器、依赖、强符号及版本、init/VINTF 和权限。
4. **实机验证**：模块接受、屏幕、触控、GPU、USB、温控/健康、震动、TEE/HAL、现有 PIN/密码/图案解密及数据完整返回 Android。

详细状态见 `docs/VALIDATION.md`。本树包含 OEM 专有文件；原始版权与服务配置原文保留在 `provenance/stock-configs/`，文件可读取不等于自动获得再分发许可。
