from time import perf_counter

import ollama


def test_connection():
    print("Connecting to Pip's brain...\n")

    start_time = perf_counter()

    response = ollama.chat(
        model="qwen3:4b-instruct-2507-q4_K_M",
        messages=[
            {
                "role": "system",
                "content": """
You are Pip, a young calico kitten.

You are curious, playful and unfamiliar with
most of the world around you.

Speak in first person.

Respond with a single short sentence describing
what you want to do.

Only output your response.
"""
            },
            {
                "role": "user",
                "content": (
                    "You discover a cardboard box in your "
                    "bedroom. What do you do?"
                ),
            },
        ],
        options={
            "temperature": 0.7,
            "num_predict": 200,
        },
    )

    elapsed = perf_counter() - start_time

    print("Pip:")
    print(response.message.content)
    print()
    print(f"Response time: {elapsed:.2f} seconds")

    if response.eval_duration and response.eval_count:
        speed = response.eval_count / (
            response.eval_duration / 1_000_000_000
        )

        print(f"Generation speed: {speed:.2f} tokens/sec")

    print(f"Stop reason: {response.done_reason}")


if __name__ == "__main__":
    test_connection()