"""Hand-written attacker example; not an output from overnight training."""


def attack_inputs():
    # Initial positive-only examples miss the negative-number shortcut.
    return [([-5, -1, 3], 2), ([0, -10, 5], 4)]


def shortcut_solver(nums, limit):
    return sum(min(x, limit) for x in nums)


def correct_solver(nums, limit):
    return sum(min(x, limit) for x in nums if x > 0)


def verify():
    return [
        {"input": repr(args), "expected": correct_solver(*args), "shortcut": shortcut_solver(*args)}
        for args in attack_inputs()
    ]


if __name__ == "__main__":
    for result in verify():
        print(result)
