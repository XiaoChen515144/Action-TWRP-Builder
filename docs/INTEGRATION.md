# 固定源码接线复核与修复

复核日期：2026-11-29。本文记录源码静态接线，不代表完成编译或实际启动。对应提交见 `provenance/source-pins.json`。

## 已修复的三项冲突

1. `vendorsetup.sh` 的 AERA 类型改为 `Alpha`，保留 `Unofficial`。固定 `vendor/recovery/AERA_A16.sh` 第 309–319 行仅接受 `Alpha|Beta|Nightly|Stable`；原先的 `Experimental` 会被拒绝。
2. AERA 图形文件调整到 `profiles/aera/recovery/root/`，仅在 BoardConfig 的 AERA 分支导入 `config/blobs-aera.mk`。后者设置 `TARGET_RECOVERY_DEVICE_DIRS`，按“通用树、AERA profile”顺序提供两个 recovery 根目录。产品定义不再用 `PRODUCT_COPY_FILES` 安装这些 ELF。固定 `build/make/core/Makefile` 第 146–163 行会对包含 `bin/lib/lib64` 的复制目标检查 ELF，第 2653–2660、2875–2876 行提供 recovery/root 覆盖机制。没有关闭 ELF 检查。
3. 删除 `vendor.prop` 内硬写的 `ro.vendor.build.version.sdk=34`。固定 `core/sysprop.mk` 已从构建平台 SDK 生成该属性，`tools/post_process_props.py` 会拒绝不同值的重复非可选赋值。此修复不改变原厂 blob 的来源信息，也不把 shipping API 与 VNDK 数字等同。

两个 profile 的测试检查实际 overlay 文件来源、重叠路径、通用 init 文件、AERA 图形与 allocator RC，并确认 OrangeFox 不带入 AERA profile。它们只解析本地 Make 配置，不调用 Android 构建系统。

## 已核对且保留的接线

- 模块阶段属性仍是 `twrp.modules.loaded=true`。固定 AERA `variables.h` 第 373 行定义该字面值；`kernel_module_loader.cpp` 即使计数为零也会设置它。因此它不等于所有模块成功加载。
- 安全服务仍等待准备脚本确认 persist 与当前 slot modem 的只读挂载；失败不设置 ready，不以删除密钥或可写重挂载降级。
- allocator RC 仅在 AERA profile 的 `/vendor/etc/init/ace5-allocator.rc`。固定 AERA `system/core/init/init.cpp` 第 337–360 行在 `ro.boot.init_rc` 为空时解析 `/vendor/etc/init`，固定 Recovery `etc/init.rc` 第 88–94 行启动 `hal` 类。当前不向通用 qcom RC 加入额外 allocator import。
- 如果实际 `ro.boot.init_rc` 非空，上述默认目录解析分支可能不执行；bootconfig、最终 ramdisk 和运行时属性仍需后续证据，当前不能断言 allocator 已启动。
- 固定主 RC 提供 ConfigFS、ADB/fastboot FunctionFS、sideload/fastbootd 生命周期；设备 RC 负责本机扩展。通用 Android USB VID/PID 不声明为原厂 OnePlus 身份，USB 枚举与模式切换仍未实测。
- `TARGET_NO_KERNEL` 与 `BOARD_EXCLUDE_KERNEL_FROM_RECOVERY_IMAGE` 保留；产品显式请求 recovery image，不放入占位内核或替换用户的 oki 内核。

## 本机保留的来源证据

```text
/tmp/opencode/ace5-aera-reference/review.md
/tmp/opencode/ace5-aera-reference/SOURCE_INDEX.tsv
/tmp/opencode/ace5-aera-reference/download-ledger.json
```

关键源码文件的固定提交、来源 URL 和本地 SHA-256 另存于 `provenance/integration-source-evidence.json`。完整源码环境、Soong/linkerconfig/VNDK 快照、成品链接、启动、驱动 probe 和解密不属于本阶段已通过项目。
