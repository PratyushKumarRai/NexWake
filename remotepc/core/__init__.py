"""
Remote PC: Core Engine Package
"""

from remotepc.core.models import (
    DeviceState,
    WakeStep,
    PCHeartbeat,
    ESPStatus,
    SystemStateResult
)
from remotepc.core.config_store import ConfigStore, LaptopConfig
from remotepc.core.state_machine import evaluate_system_state

try:
    from remotepc.core.mqtt_client import MqttCoreClient
except ImportError:
    MqttCoreClient = None

try:
    from remotepc.core.wake_controller import WakeController
except ImportError:
    WakeController = None

from remotepc.core.clipboard import copy_hardened, get_clipboard_text, clear_clipboard
from remotepc.core.view_style import (
    ensure_scale_adaptive,
    update_peer_view_style,
    update_global_default_view_style,
    get_rustdesk_config_dir
)
from remotepc.core.rustdesk_launcher import RustDeskLauncher, find_rustdesk_executable
from remotepc.core.display import (
    get_current_resolution,
    set_display_resolution,
    restore_original_resolution,
    find_best_mode_match
)
