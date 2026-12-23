from collections.abc import Callable, Coroutine

type Job = Callable[[], Coroutine[None, None, None]]
