import argparse

from server.behaviour.utility import RESOURCE_GOALS
from server.core import config
from server.learning.skills import ACTIVITY_SKILLS
from server.memory.store import MemoryStore
from server.world.cottage import DEFAULT_COTTAGE


def main():
    parser = argparse.ArgumentParser(description="Offer Pip an optional learning demonstration.")
    parser.add_argument("activity", choices=sorted(ACTIVITY_SKILLS))
    parser.add_argument("--location", choices=tuple(DEFAULT_COTTAGE.rooms))
    args = parser.parse_args()

    resource = RESOURCE_GOALS.get(args.activity)
    resource_location = DEFAULT_COTTAGE.resources.get(resource) if resource else None
    location = args.location or resource_location or "Garden"
    if resource_location is not None and location != resource_location:
        parser.error(f"{args.activity} demonstrations require {resource_location}")

    path = config.SAVE_FILE.with_suffix(".memory.sqlite3")
    offer = MemoryStore(path).offer_lesson(args.activity, location)
    print(f"Offered a demonstration of {offer.activity} in {offer.location}.")
    print("Pip can choose to observe it when she next evaluates her goals.")


if __name__ == "__main__":
    main()
