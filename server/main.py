import os
import time

from server.core import config
from server.core.persistence import load_state, save_state


def progress_bar(value, width=25):

    filled = int((value / 100) * width)

    return (
        "[" +
        "#" * filled +
        "-" * (width - filled) +
        "]"
    )


def display(clock, pip):

    os.system("cls" if os.name == "nt" else "clear")

    print("=" * 55)
    print("              PIP THE CAT")
    print("            Artificial Life v0.1")
    print("=" * 55)

    print()
    print(f"Year:          {clock.year}")
    print(f"Season:        {clock.season}")
    print(f"Day:           {clock.day}")
    print(f"Time:          {clock.formatted_time}")
    print(f"Period:        {clock.time_of_day}")
    print(f"Time speed:    {config.TIME_MULTIPLIER}x")

    print()
    print("-" * 55)
    print("CREATURE")
    print("-" * 55)

    print(f"Name:          {pip.name}")
    print(f"Species:       {pip.species}")
    print(f"Age:           {pip.age_days} days")
    print(f"Location:      {pip.location}")
    print(f"Activity:      {pip.activity}")

    print()
    print("-" * 55)
    print("BIOLOGICAL STATE")
    print("-" * 55)

    print(
        f"Energy  {progress_bar(pip.energy)} "
        f"{pip.energy:.2f}%"
    )

    print(
        f"Hunger  {progress_bar(pip.hunger)} "
        f"{pip.hunger:.2f}%"
    )

    print(
        f"Thirst  {progress_bar(pip.thirst)} "
        f"{pip.thirst:.2f}%"
    )

    print()
    print("=" * 55)
    print("Press CTRL+C to save and exit.")


def main():

    clock, pip = load_state()

    previous_time = time.monotonic()
    last_save = previous_time
    last_display = previous_time - 1

    try:
        while True:

            current_time = time.monotonic()

            delta_time = current_time - previous_time
            previous_time = current_time

            simulated_seconds = (
                delta_time * config.TIME_MULTIPLIER
            )

            clock.update(delta_time)
            pip.update(simulated_seconds)

            if current_time - last_display >= 1:

                display(clock, pip)
                last_display = current_time

            if current_time - last_save >= config.AUTOSAVE_INTERVAL:

                save_state(clock, pip)
                last_save = current_time

            time.sleep(1 / config.TICKS_PER_SECOND)

    except KeyboardInterrupt:
        print("\nStopping simulation...")

    finally:
        save_state(clock, pip)
        print("Pip's state has been saved.")


if __name__ == "__main__":
    main()