"""Offline model of the one ARP retry owner per neighbor."""
MAX_PENDING_TICKS = 5


class ArpResolution:
    def __init__(self):
        self.begin_attempts = 0
        self.requests = 0
        self.age = None
        self.waiting = False

    def observe_pending(self, age):
        self.age = age

    def begin(self):
        if self.waiting:
            return
        self.waiting = True
        if self.age is None:
            self.begin_attempts += 1
            self.requests += 1
            self.age = 0

    def timer(self):
        """A delivered lwIP etharp_tmr event, independent of Network polling."""
        if self.age is None:
            return
        self.age += 1
        if self.age < MAX_PENDING_TICKS:
            self.requests += 1
        else:
            self.age = None

    def resolved(self):
        self.age = None
        self.waiting = False
