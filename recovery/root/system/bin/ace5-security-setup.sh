#!/system/bin/sh
# Mount only the unencrypted firmware/persist inputs. Never touch user keys.
set -eu
LOG=/tmp/ace5-security-setup.log
fail() {
    echo "$*" >> "$LOG"
    setprop vendor.recovery.ace5.security_error 1
    exit 1
}
mount_record() {
    FOUND_SOURCE=
    FOUND_OPTIONS=
    while read -r source target fstype options rest; do
        if [ "$target" = "$1" ]; then
            FOUND_SOURCE=$source
            FOUND_OPTIONS=$options
            break
        fi
    done < /proc/mounts
}
ensure_ro_mount() {
    source=$1
    target=$2
    fstype=$3
    options=$4
    [ -b "$source" ] || fail "Missing block device: $source"
    mount_record "$target"
    if [ -z "$FOUND_SOURCE" ]; then
        mount -t "$fstype" -o "$options" "$source" "$target" || fail "Read-only mount failed: $target"
        mount_record "$target"
    fi
    case ",$FOUND_OPTIONS," in
        *,ro,*) ;;
        *) fail "Mount is not read-only: $target" ;;
    esac
    # Accept kernel's canonical device path, but never an unrelated mount.
    [ "$(readlink -f "$FOUND_SOURCE")" = "$(readlink -f "$source")" ] || fail "Unexpected mount source: $target"
    if [ "$fstype" = ext4 ]; then
        case ",$FOUND_OPTIONS," in
            *,noload,*|*,norecovery,*) ;;
            *) fail "Persist mount does not report disabled journal replay" ;;
        esac
    fi
}
setprop vendor.recovery.ace5.security_ready 0
setprop vendor.recovery.ace5.security_error 0
slot=$(getprop ro.boot.slot_suffix)
case "$slot" in
    _a|_b) ;;
    *) fail "Unknown slot suffix; refusing firmware selection" ;;
esac
base=/dev/block/by-name
[ -b "$base/persist" ] || base=/dev/block/bootdevice/by-name
ensure_ro_mount "$base/persist" /mnt/vendor/persist ext4 ro,noload
ensure_ro_mount "$base/modem$slot" /vendor/firmware_mnt vfat ro
echo 'Read-only persist and slot firmware mounts verified; requesting security services.' >> "$LOG"
setprop vendor.recovery.ace5.security_ready 1
