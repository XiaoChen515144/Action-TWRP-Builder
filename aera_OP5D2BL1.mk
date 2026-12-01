# Native names checked against aera_config.mk at the pinned AERA commit.
AERA_DEVICE_VERSION := Ace5-16.0.10.500-UNTESTED
AERA_AB_DEVICE_WITH_RECOVERY_PARTITION := 1
AERA_INCLUDE_CRYPTO := true
AERA_INCLUDE_CRYPTO_FBE := true
AERA_INCLUDE_FBE_METADATA_DECRYPT := true
AERA_USE_FSCRYPT_POLICY := 2
AERA_INCLUDE_OMAPI := true
AERA_INCLUDE_FASTBOOTD := true
AERA_SKIP_ADDITIONAL_FSTAB := true
AERA_INCLUDE_REPACKTOOLS := true
AERA_INCLUDE_LPTOOLS := true
AERA_INCLUDE_LOGCAT := true
AERA_UI_ADAPTIVE_RESOLUTION := true
AERA_BRIGHTNESS_PATH := /sys/class/backlight/panel0-backlight/brightness
AERA_DEFAULT_BRIGHTNESS := 200
AERA_INPUT_BLACKLIST := hbtp_vm
AERA_DEFAULT_LANGUAGE := zh_CN
AERA_EXTRA_LANGUAGES := true
AERA_SUPPORT_INPUT_AIDL_HAPTICS := true
AERA_EXCLUDE_DEFAULT_USB_INIT := true
# Android.mk passes this list directly to -D; quote it as one shell argument.
AERA_LOAD_VENDOR_MODULES := "$(TW_LOAD_VENDOR_MODULES)"
AERA_LOAD_PREBUILT_MODULES_AT_FIRST := true
AERA_LOAD_VENDOR_BOOT_MODULES := true

# GPU files are from this SM8650 firmware, not the SM8850 reference devices.
# Do not force data formats, metadata wipes, root-provider or networking addons.
