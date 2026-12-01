OF_AB_DEVICE_WITH_RECOVERY_PARTITION := 1
TW_SUPPORT_INPUT_AIDL_HAPTICS := true
TW_SUPPORT_INPUT_AIDL_HAPTICS_FIX_OFF := true
RECOVERY_SDCARD_ON_DATA := true
TW_SKIP_ADDITIONAL_FSTAB := true
TW_EXCLUDE_DEFAULT_USB_INIT := true
# This tree supplies the ConfigFS extension rc; the pinned source init.rc keeps
# the common ADB/sideload/fastboot FunctionFS lifecycle.
# Never set TW_EXCLUDE_MTP to the non-empty string "false".
