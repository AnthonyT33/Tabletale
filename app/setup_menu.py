"""The recording window's Setup menu as data, and the flow that runs one entry."""
from app.messages import SETUP_MENU
from app.wizard_state import data_root_for
from core.wizard import STEPS

MENU_ENTRIES = ((SETUP_MENU["all"], "all", None),) + tuple((SETUP_MENU[s], "one", s) for s in STEPS)


def run_setup(recording_vm, launch, settings_dir, default_root, mode, step=None):
    """Run the wizard in `mode`, then reload the recording view-model; False when setup is refused."""
    if not (mode == "all" and step is None or mode == "one" and step in STEPS):
        raise ValueError(f"unknown setup run {mode!r} {step!r}")
    if not recording_vm.setup_allowed():
        return False
    created = None
    try:
        created = launch(mode, step)
    finally:
        recording_vm.reload(data_root_for(settings_dir, default_root), created)
    return True
