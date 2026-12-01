# 源码与固件基线

核对日期：2026-11-29。以下是本次静态核对所选择的具体提交，不代表未来所有分支 HEAD 或所有 manifest 项目都已固定。

## OrangeFox

| 项目 | 提交 |
|---|---|
| fox_16.0 manifest 参考 | `64cf55fbad23f7b4677fc0b9ed6bc6e2e2cd8628` |
| bootable/recovery | `e684b4be08c0e695e061562bbd9a856dee2904d7` |
| system/core（模块加载语义参考） | `1e08a1374a2ebebd1ae828e44a53535f12c30258` |
| system/vold（先前固定基线） | `953de9608eb78380b3c4e39e801c2bc0af7dbddc` |

来源：

- https://gitlab.com/OrangeFox/bootable/Recovery
- https://gitlab.com/OrangeFox/system/core
- https://wiki.orangefox.tech/dev/building

Wiki 存在面向其他分支的旧说明；本树不照搬其中的 Python 2 或其他平台特例，也没有把文档示例的分支名当成本设备必须采用的版本。

## AERA

| 项目 | 分支 | 提交 |
|---|---|---|
| android_manifest | aera-16.0 | `aabd43b2478f3e6dcd0330e7cd5839746c0bf9a7` |
| android_bootable_recovery | aera-16.0 | `1cabc50919d2587ba986f679f946f52963130fc1` |
| android_build_make | aera-16.0 | `ee2c190b1387f8db94c958ce0aea81773294688c` |
| android_system_core | aera-16.0 | `245ef44aed792314f45f58421a6c5c5fb7c06909` |
| android_vendor_recovery | aera-16.0 | `0a060cf8c9d07961f3c468adb913b2997e7a390a` |
| android_vendor_twrp | aera-16.0 | `f2833af6d4bc986865979b2e7bd2da874bb9f0c1` |

来源：

- https://github.com/AERA-Recovery/android_manifest
- https://github.com/AERA-Recovery/android_bootable_recovery
- https://github.com/AERA-Recovery/android_build_make
- https://aera-recovery.com/wiki/

原生 `AERA_*` 变量按固定源码的 `aera_config.mk` 核对。AERA 的完整 manifest 还集成 LVGL、vendor 和构建系统补丁，仅替换 recovery 仓库不是等价环境。

参考树仅用于核对接线方式：`android_device_oneplus_infiniti-AERA` 的 `f7fca594b38ed8f09ade2b655b1798a417c21858`，以及 `android_device_oppo_lighthouse-AERA` 的 `ae2e0c57579b229695380f73eff7277ae6a402ec`。两者的平台数据不能作为 SM8650 的固件、内核、分区或屏幕实测值。

没有采用参考树中的未来版本/SPL、强制格式化、格式化后清空 metadata、FRP/ABL 特例、指纹或联网附加功能。

## 本机固件来源

2026-11-30 用户明确要求：设备树中的内核模块、设备专有驱动和硬件固件只取自本机 `PKG110_16.0.10.500(CN01)` 原厂固件。不得从 oki 或其他第三方内核包取用这些文件，也不为适配自定义内核而替换为第三方版本。当前模块二进制保持原厂字节；已有 `modules.dep` 路径与依赖变换单独审计。

当前 oki 的 boot、源码配置或符号资料如后续提供，仅用于只读兼容性比对，不作为文件提取来源。此要求不改变 OrangeFox/AERA 本体及通用平台库的源码构建方式，也不授权替换手机上的内核。

保留的原厂输入目录：

```text
/home/xiaochen/ace5-payload-analysis-20261122/artifacts/
/home/xiaochen/ace5-payload-analysis-20261122/fs-images/
```

`provenance/firmware.json`、`modules.json`、`extra-modules.json`、`blobs.json` 保存实际使用的镜像 SHA-256、成员路径和派生文件 SHA-256。镜像与原提取记录的哈希匹配只证明输入一致，不替代 OEM 发布者签名验证。

原厂 header 中 boot/vendor 侧的版本与 Android 16 系统属性不同，均保留原始证据。用户的当前 oki 内核不会被原厂 Image、主线 DTS 或本树脚本替换。
