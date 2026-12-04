"""Find a maximum matching between groups' slots and eligible questions."""

from hashlib import sha256


def choose_groups(candidates, counts, seed):
    ranking = {key: sha256(f"{seed}:{key}".encode()).digest() for key in set().union(*candidates)}
    options = [sorted(keys, key=lambda key: (ranking[key], key)) for keys in candidates]
    slots = [group for group, count in enumerate(counts) for _ in range(count)]
    matched = {}

    def assign(slot, seen):
        for candidate in options[slots[slot]]:
            if candidate in seen:
                continue
            seen.add(candidate)
            if candidate not in matched or assign(matched[candidate], seen):
                matched[candidate] = slot
                return True
        return False

    for slot in sorted(range(len(slots)), key=lambda slot: (len(options[slots[slot]]), slot)):
        assign(slot, set())
    selected = [[] for _ in counts]
    for candidate, slot in sorted(matched.items(), key=lambda item: item[1]):
        selected[slots[slot]].append(candidate)
    return selected, [count - len(keys) for count, keys in zip(counts, selected, strict=True)]
