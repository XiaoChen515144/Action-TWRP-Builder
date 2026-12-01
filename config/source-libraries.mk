# Build platform libraries from the selected Recovery source. Do not copy stock
# Bionic/APEX/libxml2 into the ramdisk to hide a missing source dependency.
# Final image must still be checked for complete DT_NEEDED and symbol versions.
TARGET_RECOVERY_DEVICE_MODULES += \
    libexpat libjsoncpp libxml2 \
    libsnapshot libfs_mgr_binder libpower libgralloctypes \
    android.hardware.graphics.common-V6-ndk \
    android.hardware.vibrator-V2-ndk
RECOVERY_LIBRARY_SOURCE_FILES += \
    $(TARGET_OUT_SHARED_LIBRARIES)/libexpat.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/libjsoncpp.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/libxml2.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/libsnapshot.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/libfs_mgr_binder.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/libpower.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/libgralloctypes.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/android.hardware.graphics.common-V6-ndk.so \
    $(TARGET_OUT_SHARED_LIBRARIES)/android.hardware.vibrator-V2-ndk.so
