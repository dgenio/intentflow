"""36 ordinary algorithms in nine families, with inputs. `m` is the memory; arrays start at m[0] unless noted."""
import inspect
from random import Random

from . import ir
from .translate import register_to_flow, stack_to_register

MEM = 64


# --- numbers

def gcd(a, b):
    while b != 0:
        t = a % b
        a = b
        b = t
    return a


def power_mod(b, e, n):
    r = 1
    b = b % n
    while e > 0:
        if e & 1:
            r = r * b % n
        b = b * b % n
        e = e >> 1
    return r


def isqrt(n):
    x = n
    y = (x + 1) // 2
    while y < x:
        x = y
        y = (x + n // x) // 2
    return x


def is_prime(n):
    d = 2
    p = n >= 2
    while p and d * d <= n:
        if n % d == 0:
            p = 0
        d += 1
    return p


# --- folds over an array

def largest(n):
    best = m[0]
    for i in range(1, n):
        v = m[i]
        best = v if v > best else best
    return best


def count_equal(n, x):
    c = 0
    for i in range(0, n):
        c += m[i] == x
    return c


def dot(n):
    s = 0
    for i in range(0, n):
        s += m[i] * m[n + i]
    return s


def prefix_sums(n):
    s = 0
    for i in range(0, n):
        s += m[i]
        m[i] = s
    return s


# --- search

def find(n, x):
    i = 0
    while i < n and m[i] != x:
        i += 1
    return i if i < n else -1


def lower_bound(n, x):
    lo = 0
    hi = n
    while lo < hi:
        mid = (lo + hi) // 2
        if m[mid] < x:
            lo = mid + 1
        else:
            hi = mid
    return lo


def second_largest(n):
    a = m[0]
    b = m[1]
    if a < b:
        t = a
        a = b
        b = t
    for i in range(2, n):
        v = m[i]
        if v > a:
            b = a
            a = v
        else:
            if v > b:
                b = v
    return b


def pair_with_sum(n, x):
    i = 0
    j = n - 1
    while i < j and m[i] + m[j] != x:
        if m[i] + m[j] < x:
            i += 1
        else:
            j -= 1
    return i * 100 + j if i < j else -1


# --- sorting

def insertion_sort(n):
    for i in range(1, n):
        v = m[i]
        j = i - 1
        while j >= 0 and m[j] > v:
            m[j + 1] = m[j]
            j -= 1
        m[j + 1] = v
    return n


def bubble_sort(n):
    swaps = 0
    for i in range(0, n):
        for j in range(0, n - 1 - i):
            a = m[j]
            b = m[j + 1]
            if a > b:
                m[j] = b
                m[j + 1] = a
                swaps += 1
    return swaps


def selection_sort(n):
    for i in range(0, n):
        k = i
        for j in range(i + 1, n):
            if m[j] < m[k]:
                k = j
        t = m[i]
        m[i] = m[k]
        m[k] = t
    return n


def merge_sorted(n, k):
    # m[0..n) and m[n..n+k) are sorted; the result goes to m[40..]
    i = 0
    j = n
    for o in range(40, 40 + n + k):
        if j >= n + k or i < n and m[i] <= m[j]:
            m[o] = m[i]
            i += 1
        else:
            m[o] = m[j]
            j += 1
    return i


# --- money

def allocate(n, cents):
    # weights in m[0..n), shares to m[20..], remainders in m[40..]; leftover cents go by remainder, then by id
    total = 0
    for i in range(0, n):
        total += m[i]
    left = cents
    for i in range(0, n):
        p = cents * m[i]
        m[20 + i] = p // total
        m[40 + i] = p % total
        left -= p // total
    while left > 0:
        best = 0
        for i in range(1, n):
            if m[40 + i] > m[40 + best]:
                best = i
        m[20 + best] += 1
        m[40 + best] = -1
        left -= 1
    return total


def income_tax(income, n):
    # upper limits in m[0..n), rates per thousand in m[20..]
    tax = 0
    low = 0
    for i in range(0, n):
        top = m[i]
        part = income if income < top else top
        if part > low:
            tax += (part - low) * m[20 + i]
        low = top
    return (tax + 500) // 1000


def coins_greedy(n, cents):
    # values in descending order in m[0..n), counts to m[20..]
    used = 0
    for i in range(0, n):
        k = cents // m[i]
        m[20 + i] = k
        cents = cents % m[i]
        used += k
    return used if cents == 0 else -1


def loan_months(balance, rate, payment):
    months = 0
    while balance > 0 and months < 60:
        interest = (balance * rate + 5000) // 10000
        balance = balance + interest - payment
        months += 1
    return months


# --- dynamic programming

def fibonacci(n):
    a = 0
    b = 1
    for i in range(0, n):
        t = a + b
        a = b
        b = t
    return a


def best_run(n):
    best = m[0]
    here = m[0]
    for i in range(1, n):
        v = m[i]
        here = here + v if here > 0 else v
        best = here if here > best else best
    return best


def coin_ways(n, total):
    # ways to pay each amount in m[20..]
    m[20] = 1
    for i in range(0, n):
        for t in range(m[i], total + 1):
            m[20 + t] += m[20 + t - m[i]]
    return m[20 + total]


def longest_rising(n):
    best = 0
    for i in range(0, n):
        k = 1
        for j in range(0, i):
            if m[j] < m[i] and m[20 + j] + 1 > k:
                k = m[20 + j] + 1
        m[20 + i] = k
        best = k if k > best else best
    return best


# --- bits and codes

def popcount(x):
    c = 0
    while x != 0:
        x = x & (x - 1)
        c += 1
    return c


def reverse_bits(x, n):
    r = 0
    for i in range(0, n):
        r = r << 1 | x & 1
        x = x >> 1
    return r


def crc8(n):
    c = 0
    for i in range(0, n):
        c = c ^ m[i]
        for k in range(0, 8):
            c = (c << 1 ^ 7) & 255 if c & 128 else c << 1
    return c


def text_hash(n):
    h = 5381
    for i in range(0, n):
        h = (h * 33 ^ m[i]) & 4294967295
    return h


# --- grids, n by n

def matrix_multiply(n):
    # m[0..), m[16..) -> m[32..)
    for i in range(0, n):
        for j in range(0, n):
            s = 0
            for k in range(0, n):
                s += m[i * n + k] * m[16 + k * n + j]
            m[32 + i * n + j] = s
    return n


def transpose(n):
    for i in range(0, n):
        for j in range(i + 1, n):
            t = m[i * n + j]
            m[i * n + j] = m[j * n + i]
            m[j * n + i] = t
    return n


def cheapest_path(n):
    # from the top left corner, moving right or down; overwrites the grid
    for i in range(0, n):
        for j in range(0, n):
            up = 10000
            left = 10000
            if i > 0 or j > 0:
                if i > 0:
                    up = m[(i - 1) * n + j]
                if j > 0:
                    left = m[i * n + j - 1]
                m[i * n + j] += up if up < left else left
    return m[n * n - 1]


def neighbours(n):
    # living cells next to each cell, to m[32..)
    s = 0
    for i in range(0, n):
        for j in range(0, n):
            c = 0
            for d in range(0, 9):
                a = i + d // 3 - 1
                b = j + d % 3 - 1
                if d != 4 and a >= 0 and a < n and b >= 0 and b < n:
                    c += m[a * n + b]
            m[32 + i * n + j] = c
            s += c
    return s


# --- text, one character code per word

def is_palindrome(n):
    i = 0
    j = n - 1
    while i < j and m[i] == m[j]:
        i += 1
        j -= 1
    return i >= j


def caesar(n, k):
    for i in range(0, n):
        c = m[i]
        if c >= 97 and c <= 122:
            m[i] = (c - 97 + k) % 26 + 97
    return n


def count_words(n):
    words = 0
    inside = 0
    for i in range(0, n):
        letter = m[i] != 32
        if letter and inside == 0:
            words += 1
        inside = letter
    return words


def find_text(n, k):
    # the pattern is m[40..40+k)
    i = 0
    j = 0
    while i + k <= n and j < k:
        if m[i + j] == m[40 + j]:
            j += 1
        else:
            i += 1
            j = 0
    return i if j == k else -1


def _memory(*parts):
    """parts: address, values, address, values..."""
    mem = [0] * MEM
    for at, values in zip(parts[::2], parts[1::2]):
        mem[at:at + len(values)] = values
    return mem


def _ints(r, n, lo=-20, hi=60):
    return [r.randint(lo, hi) for _ in range(n)]


def _array(r, *more, lo=-20, hi=60, least=2, order=False):
    n = r.randint(least, 12)
    values = _ints(r, n, lo, hi)
    return (n, *more), _memory(0, sorted(values) if order else values)


def _pick(r, make, order=False):
    """An array and a value that is in it half of the time."""
    (n,), mem = make(r)
    if order:
        mem[:n] = sorted(mem[:n])
    return (n, mem[r.randrange(n)] if r.random() < .5 else r.randint(-20, 60)), mem


def _pairs(r):
    (n,), mem = _array(r, order=True)
    return (n, mem[r.randrange(n)] + mem[r.randrange(n)]), mem


def _merge(r):
    n, k = r.randint(1, 10), r.randint(1, 10)
    return (n, k), _memory(0, sorted(_ints(r, n)), n, sorted(_ints(r, k)))


def _text(r, n, letters="abc  z"):
    return [ord(r.choice(letters)) for _ in range(n)]


def _palindrome(r):
    """Half of the time one letter is changed."""
    half = _text(r, r.randint(1, 6))
    text = half + half[::-1][r.randint(0, 1):]
    if r.random() < .5:
        text[r.randrange(len(text))] = 100
    return (len(text),), _memory(0, text)


def _find_text(r):
    n, k = r.randint(4, 14), r.randint(1, 3)
    return (n, k), _memory(0, _text(r, n, "ab"), 40, _text(r, k, "ab"))


def _grid(r, lo, hi, copies=1):
    n = r.randint(2, 4)
    return (n,), _memory(*(x for c in range(copies) for x in (16 * c, _ints(r, n * n, lo, hi))))


# name: (family, function, inputs from a random generator)
_TABLE = {f.__name__: (family, f, make) for family, items in {
    "numbers": [(gcd, lambda r: ((r.randint(1, 999), r.randint(0, 999)), _memory())),
                (power_mod, lambda r: ((r.randint(0, 99), r.randint(0, 99), r.randint(2, 999)), _memory())),
                (isqrt, lambda r: ((r.randint(1, 9999),), _memory())),
                (is_prime, lambda r: ((r.randint(0, 500),), _memory()))],
    "folds": [(largest, _array), (count_equal, lambda r: _pick(r, lambda r: _array(r, lo=0, hi=4))),
              (dot, lambda r: (lambda n: ((n,), _memory(0, _ints(r, 2 * n))))(r.randint(1, 12))), (prefix_sums, _array)],
    "search": [(find, lambda r: _pick(r, _array)), (lower_bound, lambda r: _pick(r, _array, order=True)),
               (second_largest, _array), (pair_with_sum, _pairs)],
    "sorting": [(insertion_sort, _array), (bubble_sort, _array), (selection_sort, _array), (merge_sorted, _merge)],
    "money": [(allocate, lambda r: _array(r, r.randint(0, 9999), lo=1, hi=30)),
              (income_tax, lambda r: ((r.randint(0, 90000), 4), _memory(0, sorted(_ints(r, 4, 1000, 80000)), 20,
                                                                        _ints(r, 4, 50, 450)))),
              (coins_greedy, lambda r: ((5, r.randint(0, 999)), _memory(0, r.choice([[200, 100, 50, 20, 10],
                                                                                    [100, 25, 10, 5, 1]])))),
              (loan_months, lambda r: ((r.randint(100, 90000), r.randint(0, 300), r.randint(500, 9000)), _memory()))],
    "dynamic": [(fibonacci, lambda r: ((r.randint(0, 40),), _memory())), (best_run, _array),
                (coin_ways, lambda r: (lambda n: ((n, r.randint(0, 25)), _memory(0, r.sample(range(1, 9), n))))(
                    r.randint(1, 4))),
                (longest_rising, _array)],
    "bits": [(popcount, lambda r: ((r.randint(0, 1 << r.randint(1, 40)),), _memory())),
             (reverse_bits, lambda r: ((r.randint(0, 65535), r.choice([8, 16])), _memory())),
             (crc8, lambda r: _array(r, lo=0, hi=255)), (text_hash, lambda r: _array(r, lo=32, hi=122))],
    "grids": [(matrix_multiply, lambda r: _grid(r, -9, 9, 2)), (transpose, lambda r: _grid(r, 0, 99)),
              (cheapest_path, lambda r: _grid(r, 1, 9)), (neighbours, lambda r: _grid(r, 0, 1))],
    "text": [(is_palindrome, _palindrome),
             (caesar, lambda r: (lambda n: ((n, r.randint(0, 25)), _memory(0, _text(r, n))))(r.randint(2, 14))),
             (count_words, lambda r: (lambda n: ((n,), _memory(0, _text(r, n))))(r.randint(2, 14))),
             (find_text, _find_text)],
}.items() for f, make in items}

NAMES = list(_TABLE)
FAMILY = {name: row[0] for name, row in _TABLE.items()}
FAMILIES = list(dict.fromkeys(FAMILY.values()))


def source(name):
    """The text without comments, so that every representation is measured without them."""
    lines = inspect.getsource(_TABLE[name][1]).rstrip().split("\n")
    return "\n".join(line for line in lines if not line.lstrip().startswith("#")) + "\n"


def cases(name, n=8, seed=0):
    r = Random(f"{name}/{seed}")
    return [_TABLE[name][2](r) for _ in range(n)]


def build(name):
    """The same program for each machine: {"stack": ..., "register": ..., "flow": ...} and its source form."""
    _, params, block = ir.parse(source(name))
    stack = ir.compile_stack(params, block)
    register = stack_to_register(stack)
    return {"stack": stack, "register": register, "flow": register_to_flow(register, len(params))}, (params, block)


class _Strict(list):
    """Python lists allow negative indexes; the machines do not."""
    def __getitem__(self, i):
        assert isinstance(i, slice) or i >= 0
        return super().__getitem__(i)

    def __setitem__(self, i, v):
        assert i >= 0
        super().__setitem__(i, v)


def oracle(name, args, mem):
    """What Python itself makes of the source."""
    memory = _Strict(mem)
    space = {"m": memory}
    exec(source(name), space)
    return "ok", int(space[name](*args)), tuple(map(int, memory))
