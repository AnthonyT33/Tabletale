"""All behaviour of the setup wizard pages, with no Qt: the view calls these methods and renders `tick`."""
from app import wizard_jobs, wizard_render
from app.child_log import ignore_error
from app.messages import MESSAGES, WIZARD_PAGES
from app.wizard_audio import AudioPage
from app.wizard_campaign import CampaignPage
from app.wizard_errors import Attempt
from app.wizard_state import (AUDIO, CAMPAIGN, INSTALL, LINKS, PAGES, VERIFY, WizardDeps, WizardState,  # noqa: F401
                              data_root_for, needs_wizard, page_status, token_saved)
from app.wizard_token_offer import TokenOffer
from core.hardware import torch_plan
from core.hf_token import TokenResult, TokenStoreError, check_token, env_token, mask_token, read_token
from core.install import run_install
from core.settings import load_settings
from core.wizard import MODES, effective_data_root, mark_done, save_data_root


class WizardViewModel:
    """`deps` holds every outside call; `mode` is one of core.wizard.MODES and `step` names the page for "one"."""

    def __init__(self, settings_dir, default_data_root, deps, mode, step=None, *, on_error=ignore_error):
        if mode not in MODES:
            raise ValueError(f"unknown mode {mode!r}")
        if mode == "one":
            if step not in PAGES:
                raise ValueError(f"unknown page {step!r}")
            self._run = [step]
        elif mode == "all":
            self._run = list(PAGES)
        else:
            status = page_status(load_settings(settings_dir), token_saved(deps.store))
            self._run = [page for page in PAGES if not status[page]]
        self.settings_dir = settings_dir
        self._deps = deps
        self._on_error = on_error
        self._audio = AudioPage(deps, settings_dir, on_error)
        self._campaign = CampaignPage(settings_dir, default_data_root)
        self._offer = TokenOffer()
        self._index = 0
        self._notice = ""
        self._modal = None
        self._job = None
        self._job_kind = None
        self._attempt = None
        self._hardware = None
        self._mask = None
        self._token_ok = False
        self._downloaded = False
        self._failed = False
        self._plan = None
        self._installed = False
        self._install_failed = False
        self._progress = None
        self._pending = str(effective_data_root(load_settings(settings_dir), default_data_root))
        self._finished = not self._run
        if self._run:
            self._enter()

    @property
    def saved_campaign(self):
        """The folder name of the campaign this run saved, or None."""
        return self._campaign.saved

    @property
    def _page(self):
        return self._run[self._index] if self._run else None

    def _enter(self):
        self._notice = ""
        if self._page == "hardware" and self._hardware is None and self._job is None:
            self._submit("hardware", lambda note: wizard_jobs.probe(self._deps, self.settings_dir, note))
        elif self._page == INSTALL:
            if self._plan is None and self._job is None:
                self._submit("plan", lambda _note: wizard_jobs.plan(self._deps))
        elif self._page == AUDIO:
            self._audio.enter(lambda fn: self._submit("devices", lambda _note: fn()))
        elif self._page == VERIFY:
            try:
                token = read_token(self._deps.store)
            except TokenStoreError:
                token = None
            self._mask = mask_token(token) if token else None
            self._offer.enter(self._deps.env, self._mask is not None)

    def _submit(self, kind, fn):
        self._attempt = Attempt(self._on_error)
        note = self._attempt.note
        self._job = self._deps.submit(lambda: fn(note))
        self._job_kind = kind

    def _report(self, done, total, models):
        self._progress = (done, total, models)

    def _apply_job(self):
        if self._job is None or not self._job.done():
            return
        job, kind = self._job, self._job_kind
        self._job = self._job_kind = None
        on_result, fallback = {
            "hardware": (self._hardware_done, (MESSAGES["hw_probe_failed"],)),
            "verify": (self._verify_done, TokenResult("token_unexpected")),
            "download": (self._download_done, "download_failed"),
            "plan": (self._plan_done, torch_plan(None)),
            "devices": (lambda result: self._audio.devices_done(result, self._attempt), None),
            "install": (self._install_done, "install_failed"),
        }[kind]
        try:
            result = job.result()
        except Exception as exc:
            self._attempt.note(exc)
            result = fallback
        on_result(result)

    def _hardware_done(self, lines):
        self._hardware = lines
        self._attempt.report_if_noted("hw_probe_failed")

    def _plan_done(self, plan):
        self._plan = plan

    def _install_done(self, kind):
        if kind == "install_done":
            self._installed = True
        else:
            self._install_failed = True
            self._notice = MESSAGES[kind]
            self._attempt.report(kind)

    def _verify_done(self, result):
        self._offer.settled(result.kind)
        if result.kind != "token_ok":
            self._notice = MESSAGES[result.kind].format(models=" and ".join(result.repos))
            self._attempt.report(result.kind)
            return
        self._mask = result.masked
        self._token_ok = True
        self._start_download()

    def _download_done(self, kind):
        if kind == "download_done":
            self._downloaded = True
        else:
            self._failed = True
            self._notice = MESSAGES[kind]
            self._attempt.report(kind)

    def _start_download(self):
        self._notice = ""
        self._failed = False
        self._progress = None
        self._submit("download", lambda note: wizard_jobs.download(self._deps, self.settings_dir,
                                                                    self._report, note))

    @property
    def _busy(self):
        return self._job is not None

    def _locked(self):
        return self._finished or self._busy or self._modal is not None

    def _next_enabled(self):
        if self._locked():
            return False
        if self._page == "hardware":
            return self._hardware is not None
        if self._page == INSTALL:
            return self._installed
        return self._page != VERIFY or self._downloaded

    def _check_enabled(self):
        return self._page == VERIFY and not self._locked()

    def _download_enabled(self):
        return self._check_enabled() and self._mask is not None and not self._downloaded

    def _install_enabled(self):
        return (self._page == INSTALL and not self._locked() and self._plan is not None
                and not self._installed)

    def start_install(self):
        """Install the locked packages (also how a failed install is retried)."""
        if not self._install_enabled():
            return
        self._notice = ""
        self._install_failed = False
        self._submit("install", lambda note: run_install(self._deps.installer, on_failure=note))

    def verify(self, text):
        """Check a pasted token and, if it works, store it and download the models."""
        if self._check_enabled():
            self._start_verify(lambda note: check_token(text, self._deps.hub, self._deps.store,
                                                        on_failure=note), False)

    def use_env_token(self):
        """Check the token offered from the environment, exactly like a pasted one."""
        if self._offer.usable(self._check_enabled()):
            self._start_verify(lambda note: check_token(env_token(self._deps.env), self._deps.hub,
                                                        self._deps.store, on_failure=note), True)

    def _start_verify(self, check, from_env):
        self._notice = ""
        self._token_ok = self._downloaded = self._failed = False
        self._progress = None
        self._offer.begin(from_env)
        self._submit("verify", check)

    def start_download(self):
        """Download the models with the stored token (also how a failed download is retried)."""
        if self._download_enabled():
            self._start_download()

    def tick(self):
        self._apply_job()
        page = self._page
        if page is None:
            return WizardState(finished=True)
        title, body = WIZARD_PAGES[page]
        hardware = ()
        if page == "hardware":
            hardware = (MESSAGES["hw_checking"],) if self._busy else self._hardware or ()
        return WizardState(
            step=page, title=title, body=body,
            position=MESSAGES["wizard_position"].format(n=self._index + 1, total=len(self._run)),
            links=LINKS.get(page, ()),
            folder=self._pending if page == "data_folder" else "",
            hardware_lines=hardware, notice=self._notice, busy=self._busy,
            **self._verify_fields(page), **self._install_fields(page),
            **self._audio.fields(page, self._locked()),
            **self._campaign.fields(page, self._locked()),
            back_enabled=self._index > 0 and not self._locked(),
            next_enabled=self._next_enabled(),
            next_label="Finish" if self._index == len(self._run) - 1 else "Next",
            modal=self._modal,
            modal_text=MESSAGES["data_folder_onedrive"].format(path=self._pending) if self._modal else "",
            finished=self._finished)

    def _verify_fields(self, page):
        if page != VERIFY:
            return {}
        verifying = self._busy and self._job_kind == "verify"
        line, progress = wizard_render.download_status(
            self._busy and self._job_kind == "download", self._progress, self._downloaded)
        return dict(token_line=wizard_render.token_line(verifying, self._token_ok, self._mask),
                    token_ok=self._token_ok, **self._offer.fields(self._check_enabled()),
                    check_enabled=self._check_enabled(), download_enabled=self._download_enabled(),
                    download_label="Try again" if self._failed else "Download",
                    download_line=line, progress=progress)

    def _install_fields(self, page):
        if page != INSTALL:
            return {}
        installing = self._busy and self._job_kind == "install"
        plan = wizard_render.install_plan(self._busy and self._job_kind == "plan", self._plan)
        line = wizard_render.install_line(installing, self._installed)
        return dict(install_plan=plan, install_enabled=self._install_enabled(),
                    install_label="Try again" if self._install_failed else "Install",
                    install_line=line, progress_busy=installing,
                    progress=0 if installing else (100 if self._installed else None))

    def go_back(self):
        if self._index == 0 or self._locked():
            return
        self._audio.stop_test()
        self._index -= 1
        self._enter()

    def go_next(self):
        self._apply_job()
        if not self._next_enabled():
            return
        attempt = Attempt(self._on_error)
        if self._page == "data_folder":
            self._save_data_root(attempt)
        elif self._page == AUDIO:
            self._handle_save(self._audio.save(attempt.note), attempt)
        elif self._page == CAMPAIGN:
            self._handle_save(self._campaign.save(attempt), attempt)
        else:
            self._handle_save(mark_done(self.settings_dir, self._page, on_failure=attempt.note), attempt)

    def _save_data_root(self, attempt, allow_cloud=False):
        self._handle_save(save_data_root(self.settings_dir, self._pending, self._deps.env,
                                         allow_cloud=allow_cloud, on_failure=attempt.note), attempt)

    def _handle_save(self, result, attempt):
        if result == "ok":
            self._advance()
        elif result == "onedrive":
            self._modal = "onedrive"
        elif result == "failed" and self._page == "data_folder":
            self._notice = MESSAGES["data_folder_failed"].format(path=self._pending)
            attempt.report("data_folder_failed")
        elif result == "failed":
            self._notice = MESSAGES["setup_save_failed"].format(path=self.settings_dir)
            attempt.report("setup_save_failed")

    def _advance(self):
        self._audio.stop_test()
        if self._index == len(self._run) - 1:
            self._finished = True
            self._notice = ""
        else:
            self._index += 1
            self._enter()

    def open_link(self, i):
        links = LINKS.get(self._page, ())
        if not 0 <= i < len(links):
            raise ValueError(f"no link {i} on this page")
        url = links[i][1]
        attempt = Attempt(self._on_error)
        try:
            opened = self._deps.open_url(url)
        except Exception as exc:
            attempt.note(exc)
            opened = False
        if not opened:
            self._notice = MESSAGES["link_failed"].format(url=url)
            attempt.report("link_failed")

    def choose_folder(self, path):
        if self._page == "data_folder" and self._modal is None and not self._finished and path:
            self._pending = path
            self._notice = ""

    def answer_onedrive(self, keep):
        if self._modal != "onedrive":
            return
        self._modal = None
        if keep:
            self._save_data_root(Attempt(self._on_error), allow_cloud=True)

    def _active(self, page):
        return self._page == page and not self._locked()

    def choose_mic(self, i):
        self._audio.choose_mic(i, self._active(AUDIO))

    def choose_output(self, i):
        self._audio.choose_output(i, self._active(AUDIO))

    def start_test(self):
        self._audio.start_test(self._active(AUDIO))

    def set_campaign_name(self, text):
        self._campaign.set_name(text, self._active(CAMPAIGN))

    def add_player(self):
        self._campaign.add_player(self._active(CAMPAIGN))

    def set_player(self, i, name, character):
        self._campaign.set_player(i, name, character, self._active(CAMPAIGN))

    def remove_player(self, i):
        self._campaign.remove_player(i, self._active(CAMPAIGN))

    def set_on_call(self, text):
        self._campaign.set_on_call(text, self._active(CAMPAIGN))

    def set_glossary(self, text):
        self._campaign.set_glossary(text, self._active(CAMPAIGN))

    def stop_test(self):
        self._audio.stop_test()

    def close(self):
        """Release anything still running (the sound test) when the dialog closes."""
        self._audio.stop_test()
