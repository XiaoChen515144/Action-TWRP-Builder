# 用 GitHub Actions 构建 AERA Recovery

此工作流参考用户选择的 [azwhikaru/Action-TWRP-Builder](https://github.com/azwhikaru/Action-TWRP-Builder) 的手动构建流程，为本仓库单独编写。使用 AERA 完整 Android 16 manifest，直接编译所选仓库分支中的**原厂设备树**，不需要再 fork 通用构建器或填写另一个设备树地址。

## 第一次运行

1. 将当前目录的内容提交到你自己的 GitHub 仓库**根目录**，包含隐藏的 `.github` 目录、`recovery`、`profiles` 和 `provenance`。不要把整个目录再套进仓库中的一层子目录。提交前确认有权上传其中的 OEM 专有文件；本地原厂镜像不需要上传。
2. 确保默认分支包含 `.github/workflows/aera-recovery.yml`。如果仓库提示 Actions 尚未启用，在 **Actions** 页面启用。
3. 打开 **Actions → AERA Recovery - OnePlus Ace 5 → Run workflow**，选择包含这套原厂设备树的分支。`build_jobs` 保持默认 `4`，点击运行即可。
4. 成功后，在该次运行底部 **Artifacts** 下载 `AERA-OP5D2BL1-运行序号-尝试次数`；同步或编译失败时，优先下载对应的 `AERA-OP5D2BL1-logs-…`。

无需配置仓库 Secrets。工作流只申请 `contents: read`，不会创建 Release。检出开启 Git LFS 支持；若自行把文件改为 LFS 管理，仍需确保对象已正确上传且额度可用。

## 已接好的构建参数

| 项目 | 配置 |
|---|---|
| AERA manifest | `https://github.com/AERA-Recovery/android_manifest.git`，`aera-16.0` 的已核对提交 |
| manifest 提交 | `aabd43b2478f3e6dcd0330e7cd5839746c0bf9a7` |
| 设备树 | 当前 workflow 所选分支对应的仓库提交 |
| Android 源码内路径 | `device/oneplus/OP5D2BL1` |
| 设备变量 | 在 `source build/envsetup.sh` **之前**导出 `AERA_BUILD_DEVICE=OP5D2BL1` |
| lunch | `twrp_OP5D2BL1-bp2a-eng` |
| 编译目标 | `recoveryimage` |
| 构建身份 | `Unofficial / Alpha`，设备版本保留 `UNTESTED` |
| 主机与资源 | GitHub 托管 `ubuntu-22.04`，清理部分预装工具，增加 8 GiB swap |
| 并行数 | `2` / `4` / `8`，默认 `4`；选 `8` 不会增加主机的 CPU 或内存 |
| 输出 | `out/target/product/OP5D2BL1/recovery.img` |

`.github/aera-source-pins.xml` 固定了已有审计涉及的 recovery、build/make、system/core、vendor/recovery、vendor/twrp 五个项目，提交号与 [SOURCES.md](SOURCES.md) 一致。**这不是全源码冻结**：其他项目仍按 manifest 的上游分支/版本同步。每次成功同步都会保存解析后的 `source-manifest.xml`，记录该次实际使用的提交。以后更新基线时，需要同时核对 manifest、这些固定项及设备配置。

## 产物与日志

镜像产物中包括：

- `recovery.img`：仅 Recovery 镜像。
- `SHA256SUMS`：解压后在同一目录运行 `sha256sum -c SHA256SUMS` 校验。
- `image-check.json`：镜像大小、header 版本、kernel/ramdisk 长度与哈希。
- `build-info.txt`、`source-manifest.xml`：设备树提交、构建参数和实际源码版本。

**GitHub 下载的 ZIP 只是产物压缩容器，不是可直接刷入 Recovery 的安装包。** 当前流程只收集 `recovery.img`，不会把可能出现的其他 ZIP 认定为本机可用的安装包。

日志包含离线检查、主机准备、源码同步和编译输出；存在时还会收集 Android 的 `error.log`、`soong.log`、`verbose.log.gz`。普通失败后仍会尝试上传日志；整台 runner 被终止、磁盘完全耗尽或作业强制取消时，日志可能不完整。产物和日志保留 7 天，请及时下载。

## 资源不足与常见错误

- **找不到 Run workflow**：确认工作流文件已提交到默认分支，并在仓库设置中允许 GitHub Actions 以及 `actions/checkout`、`actions/upload-artifact`。
- **源码下载失败**：查看 `sync.log`。先区分网络/上游服务问题、仓库不存在或固定提交不可获取，再重试；不要为绕过错误任意删除 AERA 必需项目。
- **No space left on device**：查看 `runner.log` 和 `final-resources.txt`。浅克隆与清理预装工具仍不能保证剩余空间足够，可能需要更大磁盘的 runner。
- **Killed / 内存不足**：先把 `build_jobs` 改为 `2`。swap 不能保证避免 OOM，仍失败时需要更大内存的 runner。
- **时间或 Actions 额度耗尽**：工作流作业上限设为 350 分钟，源码同步和编译步骤分别上限 100、220 分钟。首次完整构建可能超时；私有仓库还受账号额度影响。不会因为换成此模板就保证免费跑通。
- **依赖、接口或编译错误**：根据首个实际错误修设备树或源码接线。AERA 自带的 `envsetup.sh` 会设置 `ALLOW_MISSING_DEPENDENCIES=true`，工作流沿用其行为；编译通过仍不能证明所有依赖完整，需要继续检查日志和成品。

如果换为自托管 runner，先修改主机准备步骤：现有清理命令只适用于可丢弃的 GitHub 托管主机，不应原样用于日常电脑。

## 验证边界与来源

工作流会先运行现有离线测试，编译后检查镜像非空、大小不超过 **104857600 字节**，并检查 Android header v4、kernel 大小为 0、ramdisk 非空且没有超出文件范围。结构检查通过不等于所有 ELF、驱动、HAL 和解密均已验证，也不证明能启动。

添加此工作流时未执行云端编译、lunch 或实机测试。仍须保留 [VALIDATION.md](VALIDATION.md) 中的未验证状态。

上游参考：

- 构建器：[azwhikaru/Action-TWRP-Builder](https://github.com/azwhikaru/Action-TWRP-Builder)。本文件没有直接套用其 TWRP 默认分支、旧 lunch 格式或自动 Release。
- AERA：[官方 manifest](https://github.com/AERA-Recovery/android_manifest/tree/aera-16.0) 与 [Wiki](https://aera-recovery.com/wiki/)。

## 本次专用构建分支

此分支位于所选的 `Action-TWRP-Builder` fork 中。为了复用默认分支已经注册的手动工作流入口，当前工作流文件使用 `.github/workflows/Recovery Build.yml`，内容是本原厂树的 AERA 专用配置。触发时明确选择 `aera-stock-op5d2bl1-20261201` 分支；仓库默认分支的通用构建器保持原样。
