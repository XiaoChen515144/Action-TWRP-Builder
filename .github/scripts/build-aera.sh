#!/usr/bin/env bash
# Android envsetup is not compatible with nounset; keep errexit and pipefail.
set -eo pipefail

: "${SOURCE_DIR:?Set SOURCE_DIR to the synced Android source root}"
: "${LOG_DIR:?Set LOG_DIR to a directory outside the source checkout}"
: "${ARTIFACT_DIR:?Set ARTIFACT_DIR to an empty output directory}"
: "${BUILD_JOBS:=4}"
case "$BUILD_JOBS" in
    2|4|8) ;;
    *) echo 'BUILD_JOBS must be 2, 4 or 8' >&2; exit 2 ;;
esac

mkdir -p "$LOG_DIR" "$ARTIFACT_DIR"
exec > >(tee "$LOG_DIR/build.log") 2>&1
cd "$SOURCE_DIR"
test -f bootable/recovery/aera_config.mk
test -f device/oneplus/OP5D2BL1/AndroidProducts.mk

# vendorsetup.sh must see the device before build/envsetup.sh scans the tree.
unset FOX_BUILD_DEVICE
export AERA_BUILD_DEVICE=OP5D2BL1
export LC_ALL=C
source build/envsetup.sh
if [[ "${AERA_BUILD_TYPE:-}" != Alpha || "${AERA_AB_DEVICE:-}" != 1 ]]; then
    echo 'The device vendorsetup.sh was not loaded correctly by build/envsetup.sh.' >&2
    exit 1
fi
lunch twrp_OP5D2BL1-bp2a-eng
m -j"$BUILD_JOBS" recoveryimage

# Validate the actual output before exposing it as a successful image artifact.
python3 - <<'PYIMAGE'
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct

image = Path('out/target/product/OP5D2BL1/recovery.img')
size = image.stat().st_size
if not 0 < size <= 104857600:
    raise SystemExit(f'recovery.img size {size} is outside the 100 MiB partition limit')
with image.open('rb') as stream:
    header = stream.read(1584)
if len(header) != 1584 or header[:8] != b'ANDROID!':
    raise SystemExit('recovery.img has no complete Android boot header v4')
kernel_size, ramdisk_size = struct.unpack_from('<II', header, 8)
header_version = struct.unpack_from('<I', header, 40)[0]
header_size = struct.unpack_from('<I', header, 20)[0]
if header_version != 4 or header_size != 1584 or kernel_size != 0 or ramdisk_size == 0:
    raise SystemExit(f'Expected a ramdisk-only v4 recovery: version={header_version}, '
                     f'header_size={header_size}, kernel={kernel_size}, ramdisk={ramdisk_size}')
if 4096 + ramdisk_size > size:
    raise SystemExit('recovery.img is truncated: ramdisk extends beyond the file')
output = Path(os.environ['ARTIFACT_DIR'])
shutil.copy2(image, output / 'recovery.img')
digest = hashlib.sha256(image.read_bytes()).hexdigest()
(output / 'SHA256SUMS').write_text(f'{digest}  recovery.img\n')
report = dict(image_bytes=size, partition_limit_bytes=104857600,
              header_version=header_version, header_size=header_size,
              kernel_bytes=kernel_size, ramdisk_bytes=ramdisk_size,
              sha256=digest, status='Alpha-UNTESTED')
(output / 'image-check.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
PYIMAGE

cp "$LOG_DIR/build-info.txt" "$LOG_DIR/source-manifest.xml" "$ARTIFACT_DIR/"
echo 'Image structure checked. Boot, drivers and decryption still require device testing.'
