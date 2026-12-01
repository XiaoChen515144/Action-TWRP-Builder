# 验证范围与未完成项

## 已进行的离线工作

- 对实际使用的原厂镜像重新计算 SHA-256，与原提取记录匹配。
- 重新解析 stock recovery/vendor_boot 的 header、ramdisk 和 CPIO 路径边界。
- 重新提取 vendor_boot 原 484 个模块，并保留全部原始 metadata。
- 从同版 vendor_dlkm/system_dlkm 仅补充 KGSL、rfkill、libarc4。
- 487 个模块的 `.modinfo depends` 都有打包提供者；`modules.dep` 的文件路径、直接依赖边和依赖图无环检查通过。
- 新增模块相关的 82 项跨模块符号 CRC 比较一致。它们只覆盖已比较模块边，不是针对实际 oki 内核的验证。
- 提取脚本两个入口的 dry-run、严格 verify、重复执行和安全边界检查通过；30 项模块专项检查记录保存在 `reports/module-specialist-checks.json`，其中包含早期专项复核的结果，当前严格重算另见 `reports/config-and-extraction-checks.json`。
- EROFS 中选定的服务、HAL 库、资源和 AERA 图形组件有逐文件来源与哈希；递归 `DT_NEEDED` 没有未分类的 stock 提供者缺口。
- `tests/` 覆盖 CPIO 路径越界/截断、ELF 解释器尾部和段越界、两个项目 Make 接线、附加文件和 shell 导出守卫。
- 本次测试实际运行 13 项，全部通过；Make 测试只展开本地配置并核对 overlay 文件，不进行 Android 编译。结果见 `reports/config-and-extraction-checks.json`。
- `reports/tree-check.json` 记录全树库存、ELF 分类、解释器、DT_NEEDED、动态强符号清单与构建边界。

当前已扫描 487 个内核模块 ELF、120 个用户态 ELF 和 2 个 GPU 固件 ELF。OrangeFox 配置使用其中 82 个用户态对象，AERA 配置使用 120 个；不存在未分类的 DT_NEEDED 缺项或不同字节的同 SONAME 冲突。核心源码库的可用性仍是下一阶段的构建边界。

解释器和核心平台库要由选定源码构建，树内没有这些生成物。因此不会宣称最终强符号版本、namespace 或全部 ELF 链接通过。

本次收尾修复了 AERA 构建类型、图形 ELF 安装机制及重复 vendor SDK 属性，并补提取原厂 `/vendor/etc/passwd` 和 `/vendor/etc/group`。配置接线证据见 `docs/INTEGRATION.md`。

`PRODUCT_SHIPPING_API_LEVEL=35`、原厂 blob 的 SDK/VNDK 34 与新 Recovery 构建的 SDK 是不同概念。已移除重复的 `ro.vendor.build.version.sdk`，由构建系统生成它；`PRODUCT_TARGET_VNDK_VERSION=34` 的声明并不能证明旧 VNDK 快照已接入。实际 Soong、linkerconfig 和运行时命名空间仍未验证。

两份保留的原厂规则（`/ueventd.qcom.rc` 与 `/vendor/etc/ueventd.rc`）仍引用 `/vendor/etc/ueventd.qcom.userdebug.rc`。已核对原厂 vendor、recovery、vendor_boot，此调试文件均未提供；未创建空文件或替代权限规则。该继承缺口明确列为 warning，不计作所有 ueventd import 已满足，也不能由此证明实机设备节点权限完整。

## 模块来源及差异

| 来源 | 数量 | 原样保留的 vermagic |
|---|---:|---|
| vendor_boot | 484 | `6.1.141-android14-11-o-g5de16d278e6c …` |
| vendor_dlkm：KGSL | 1 | `6.1.141-android14-11-g5de16d278e6c …` |
| system_dlkm：rfkill/libarc4 | 2 | `6.1.141-android14-11-o-g41d58e50fc53 …` |

没有修改 vermagic、CRC 或签名，也没有使用强制加载参数。四类尚无库存提供者的可选软依赖继续记录：`aw_haptic`、`mtk_disp_notify`、`phy-msm-snps-hs`、`qcom_tlmm_vm_irqchip`。是否由实际内核内建或对应硬件不需要，应进一步核对。

原厂 recovery 清单有 457 条、456 个唯一模块名；增加 KGSL 后为 458 条、457 个唯一名。配置保持来源顺序，但固定 Recovery 加载器重建清单时的实际目录枚举顺序不一定相同。库存同时包含不同平台和外设变体，不能把每个模块都当作本机必须成功 probe 的模块。

## 本机复核命令

以下均是离线检查，不包含编译或设备命令：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests -v
PYTHONDONTWRITEBYTECODE=1 python3 tools/verify_tree.py --report reports/tree-check.json
PYTHONDONTWRITEBYTECODE=1 python3 tools/extract_modules.py --verify
```

后一个命令默认依赖本机保留的固定输入与 host EROFS 工具。迁移机器时先查看脚本参数并提供正确输入；不要安装、执行镜像中的二进制作为提取工具。

## 当前明确没有做

- 没有同步完整 Android 源码、lunch 或执行 recovery 编译。
- 没有生成新的 recovery.img，因此未验证最终镜像大小、AVB 描述符/签名或最终 ramdisk。
- 没有连接 ADB、访问手机分区、读取用户凭据或密钥。
- 没有加载模块、挂载手机文件系统、重启、解锁、刷写、推送仓库或发布 Release。
- 没有实测显示、触控、USB、GPU、充电/温控、震动、HAL/TEE 注册、现有凭据解密或返回 Android。

## 后续最重要的输入

当前 oki 内核的完整 release、对应 boot.img 或准确源码提交、实际配置和 Module.symvers/符号导出资料。仅知道 `6.1.141` 不足以完成兼容性证明。

上述自定义内核资料只用于只读兼容性核对；按 2026-11-30 用户要求，不从中提取或替换本树的模块、设备专有驱动及硬件固件。它们继续使用固定原厂固件来源。

之后分别对两个项目进行实际源码构建与成品检查，再在单独确定的测试范围内验证实际属性、只读 persist/modem 挂载、HAL 注册和现有凭据解密。不能以删除密钥、格式化、关闭加密或伪造更高 SPL 代替验证。
