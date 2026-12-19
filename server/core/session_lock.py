import os
from contextlib import contextmanager
from pathlib import Path


class SimulationAlreadyRunning(RuntimeError):
    pass


@contextmanager
def simulation_lock(save_path: Path):
    """Prevent two simulation processes from writing one lifetime save."""
    path = save_path.with_suffix(".run.lock")
    with path.open("a+b") as handle:
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        handle.seek(0)

        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise SimulationAlreadyRunning(
                f"Another simulation is using {save_path}. Stop it before starting another."
            ) from error

        try:
            yield
        finally:
            handle.seek(0)
            if os.name == "nt":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
