"""What one running child of the process panel has reported, and how its events move the progress bars."""
from app.messages import MESSAGES
from app.run_estimate import RunEstimate
from app.step_progress import StepTracker

CANCEL_GRACE = 10.0  # seconds the child gets to stop after a cancel before it is killed
BAR_FULL = 1000


def zero_bars():
    return {"mic": 0, "game": 0, "speakers": 0}


def run_left_text(run, now):
    """The whole-run line for the panel: "" when idle, not a process or re-split run, stopping or stalled."""
    if run is None or run.mode in ("relabel", "notes") or run.cancel_at is not None or run.tracker.stall_minutes(now) is not None:
        return ""
    left = run.estimate.text(now)
    if left is None:
        return MESSAGES["process_run_estimating"]
    return MESSAGES["process_run_left"].format(left=left)


def settle_bars(bars, finished_ok):
    """The bars once a run has ended: all full after a clean finish, otherwise an unknown level drops to empty."""
    if finished_ok:
        return {name: BAR_FULL for name in bars}
    return {name: level or 0 for name, level in bars.items()}


class Run:
    """What one running child has reported so far; `mode` is "process", "relabel", "resplit" or "notes".

    `automatic` marks a process run started by stopping the recording.
    """

    def __init__(self, runner, session, mode, automatic=False):
        self.runner, self.session, self.mode, self.automatic = runner, session, mode, automatic
        self.terminal = None
        self.voices = None
        self.stages = {}
        self.skipped = 0
        self.tracker = StepTracker()
        self.estimate = RunEstimate()
        self.cancel_at = None
        self.exit_code = None
        self.killed = False
        self.stopped = False

    def cancel(self, now):
        if self.cancel_at is None:
            self.runner.cancel()
            self.cancel_at = now

    def kill_if_stuck(self, now):
        if self.cancel_at is not None and not self.killed and now - self.cancel_at >= CANCEL_GRACE:
            self.killed = True
            self.runner.kill()

    def apply(self, event, now, bars):
        """Record `event` on this run and update `bars` in place."""
        kind = event["type"]
        if kind in ("done", "cancelled", "error"):
            self.terminal = self.terminal or event
        elif kind == "skipped":
            self.skipped += 1
        elif kind == "voices":
            self.voices = event
        elif kind == "estimate":
            self.estimate.on_estimate(event["stages"])
        elif kind == "step":
            self.tracker.on_step(event["step"], now)
        elif kind == "step_progress":
            self.tracker.on_progress(event["done"], event["total"], now)
        elif kind == "stage":
            self._apply_stage(event["stage"], event["status"], bars, now)
        else:
            done, total = event["done"], event["total"]
            self.tracker.on_bar(event["stage"], done, total, now)
            bars[event["stage"]] = (BAR_FULL if total <= 0
                                    else round(BAR_FULL * max(0.0, min(done / total, 1))))

    def _apply_stage(self, stage, status, bars, now):
        self.stages[stage] = status
        self.estimate.on_stage(stage, status, now)
        if stage == "render":
            return
        if status in ("done", "cached"):
            bars[stage] = BAR_FULL
        elif status == "started":
            bars[stage] = None if stage == "speakers" else 0
