#!/usr/bin/env bash
# Export the chosen project/device before sourcing Android build/envsetup.sh.
# Do not guess the device when Android scans vendorsetup.sh in other trees.
if [ "${AERA_BUILD_DEVICE:-}" = OP5D2BL1 ] && [ -f bootable/recovery/aera_config.mk ]; then
    export LC_ALL=C
    export AERA_AB_DEVICE=1
    export AERA_VIRTUAL_AB_DEVICE=1
    export AERA_BUILD_STATUS=Unofficial
    export AERA_BUILD_TYPE=Alpha
    export AERA_VANILLA_BUILD=1
    export AERA_DELETE_MAGISK_ADDON=1
    export AERA_USE_BUSYBOX_BINARY=1
    export AERA_USE_GREP_BINARY=1
    export AERA_USE_SED_BINARY=1
    export AERA_USE_TAR_BINARY=1
elif [ "${FOX_BUILD_DEVICE:-}" = OP5D2BL1 ] && [ -f bootable/recovery/orangefox.mk ] && [ ! -f bootable/recovery/aera_config.mk ]; then
    export LC_ALL=C
    export FOX_AB_DEVICE=1
    export FOX_VIRTUAL_AB_DEVICE=1
    export FOX_VARIANT=Unofficial
    export OF_DISABLE_MIUI_SPECIFIC_FEATURES=1
    export FOX_USE_BUSYBOX_BINARY=1
    export FOX_USE_GREP_BINARY=1
    export FOX_USE_SED_BINARY=1
    export FOX_USE_TAR_BINARY=1
fi
