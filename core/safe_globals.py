"""Allow-list loop for PyTorch's safe checkpoint loading."""
import pickle
import re

TRUSTED_PREFIXES = ("torch.", "pyannote.")


def unpickling_global(message):
    """The (module, name) a refused-global error names, or None if it isn't from a trusted package."""
    m = re.search(r"GLOBAL ([\w.]+)", message)
    if not m or not m.group(1).startswith(TRUSTED_PREFIXES):
        return None
    module, _, name = m.group(1).rpartition(".")
    return module, name


def load_with_allowlist(load, allow, attempts=10):
    """Call load(); each time it refuses a trusted global, allow(module, name) it and try again."""
    for _ in range(attempts):
        try:
            return load()
        except pickle.UnpicklingError as e:
            found = unpickling_global(str(e))
            if found is None:
                raise
            allow(*found)
    raise RuntimeError("Couldn't load the speaker-ID model checkpoints.")
