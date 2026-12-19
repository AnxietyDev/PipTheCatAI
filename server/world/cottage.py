from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class Cottage:
    rooms: dict[str, tuple[str, ...]]
    resources: dict[str, str]

    def route(self, origin: str, destination: str) -> tuple[str, ...] | None:
        """Return the rooms to enter, in order, or None if unreachable."""
        if origin not in self.rooms or destination not in self.rooms:
            return None

        queue = deque([(origin, ())])
        visited = {origin}
        while queue:
            room, path = queue.popleft()
            if room == destination:
                return path
            for neighbour in self.rooms[room]:
                if neighbour in self.rooms and neighbour not in visited:
                    visited.add(neighbour)
                    queue.append((neighbour, (*path, neighbour)))
        return None


# The initial world is a small connected cottage with renewable resources.
DEFAULT_COTTAGE = Cottage(
    rooms={
        "Bedroom": ("Living Room",),
        "Living Room": ("Bedroom", "Kitchen", "Garden"),
        "Kitchen": ("Living Room",),
        "Garden": ("Living Room",),
    },
    resources={
        "food": "Kitchen",
        "water": "Kitchen",
        "bed": "Bedroom",
        "toy": "Living Room",
        "puzzle": "Living Room",
    },
)
