"""The wizard's offer to use a Hugging Face token already set in the environment, with no Qt."""
from app.messages import MESSAGES
from core.hf_token import env_token, mask_token


class TokenOffer:
    """Holds only the masked token and whether the running check came from the offer, never the token."""

    def __init__(self):
        self._masked = ""
        self._from_env = False

    def usable(self, check_enabled):
        """Whether Use it can run now: the offer is live and a check may start."""
        return bool(self._masked) and check_enabled

    def enter(self, env, stored):
        """Recompute the offer on arriving at the page: none when a token is stored or the env has none."""
        token = None if stored else env_token(env)
        self._masked = mask_token(token) if token else ""
        self._from_env = False

    def begin(self, from_env):
        self._from_env = from_env

    def settled(self, kind):
        """A check finished: any success, or a failed check of the environment token, ends the offer."""
        if self._from_env or kind == "token_ok":
            self._masked = ""
        self._from_env = False

    def fields(self, check_enabled):
        if not self._masked:
            return {}
        return dict(env_offer=MESSAGES["token_env_offer"].format(masked=self._masked),
                    use_env_enabled=self.usable(check_enabled))
