DEVICE_PATH := device/oneplus/OP5D2BL1
include $(DEVICE_PATH)/config/common.mk

# Use the same hardware tree with either project's complete Android 16 source.
# Native AERA configuration must not be inferred solely from shell variables.
ifneq ($(wildcard bootable/recovery/aera_config.mk),)
include $(DEVICE_PATH)/aera_OP5D2BL1.mk
include $(DEVICE_PATH)/config/blobs-aera.mk
else ifneq ($(wildcard bootable/recovery/orangefox.mk),)
include $(DEVICE_PATH)/config/orangefox.mk
else
$(error This experimental tree targets the pinned OrangeFox or AERA Android 16 sources; see docs/SOURCES.md)
endif
