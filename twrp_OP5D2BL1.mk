$(call inherit-product, $(SRC_TARGET_DIR)/product/base.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit_only.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/emulated_storage.mk)
$(call inherit-product, vendor/twrp/config/common.mk)
$(call inherit-product, device/oneplus/OP5D2BL1/device-OP5D2BL1.mk)

PRODUCT_DEVICE := OP5D2BL1
PRODUCT_NAME := twrp_OP5D2BL1
PRODUCT_BRAND := OnePlus
PRODUCT_MODEL := PKG110
PRODUCT_MANUFACTURER := OnePlus
