"""The two ways of sharing one size budget among several takers."""


def share_in_turns(queues, budget):
    """How many leading sizes of each queue fit in `budget`: one per queue per round, in queue order. A queue's
    turns end at its first size that doesn't fit."""
    taken = [0] * len(queues)
    live = range(len(queues))
    while live:
        going = []
        for i in live:
            if taken[i] < len(queues[i]) and queues[i][taken[i]] <= budget:
                budget -= queues[i][taken[i]]
                taken[i] += 1
                going.append(i)
        live = going
    return taken


def share_limit(sizes, budget):
    """The most any one size may be so that all fit in `budget`; None when nothing has to be cut."""
    for position, size in enumerate(sorted(sizes)):
        share = budget // (len(sizes) - position)
        if size > share:
            return share
        budget -= size
    return None
