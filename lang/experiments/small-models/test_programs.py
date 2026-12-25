import random

import programs as p


def test_every_notation_says_the_same_and_reads_back():
    rng = random.Random(1)
    for habits in (False, True):
        for _ in range(400):
            program = p.draw(rng, habits)
            assert len(program) <= p.MOST
            for write, read in p.NOTATIONS.values():
                assert p.understood(read, write(program)) == p.meaning(program)


def test_compounds_say_the_same():
    rng = random.Random(2)
    programs = [p.draw(rng, True) for _ in range(300)]
    for table in (p.found(programs), p.random_fragments(programs, rng), p.HABITS):
        for program in programs:
            tokens = p.write(p.nested(program), table)
            assert p.understood(p.read_with(table), tokens) == p.meaning(program)
            assert len(tokens) <= len(p.tree(program))


def test_nonsense_is_refused():
    rng = random.Random(3)
    for name, (write, read) in p.NOTATIONS.items():
        tokens = sorted({t for _ in range(300) for t in write(p.draw(rng, False))})
        for _ in range(500):
            p.understood(read, [rng.choice(tokens) for _ in range(rng.randint(1, 12))])
    assert p.understood(p.read_tree, ["add", "a"]) is None
    assert p.understood(p.read_stack, ["a", "b"]) is None
    assert p.understood(p.read_flow, ["add", "n0", "a"]) is None
