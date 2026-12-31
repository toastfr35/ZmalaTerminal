"""Shared USB supply policy, also used by the Windows acceptance fixture."""

USB_POWER_MODES = ('always_on', 'camera', 'camera_and_dock')
IDLE_SECONDS = 60
TV_IDLE_SECONDS = 180
USB_IDLE_DELAYS = (60, 120, 180, 300, 600, 1800)


# @llr LLR-TERM-POWER-013
def should_power_off(now, last_use, active, battery, mode, idle_seconds=IDLE_SECONDS):
    if active or now - last_use < idle_seconds:
        return False
    return mode == 'camera' or (mode == 'camera_and_dock' and type(battery) is int and 25 <= battery <= 100)
