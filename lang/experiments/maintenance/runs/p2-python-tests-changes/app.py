"""Line diff: turn the lines `old` into `new`."""

from host import Fail

ENUMS = {}
TABLES = {}
FLOWS = {}
EFFECTS = {}

OPERATIONS = []


def changes(db, old: "[text]", new: "[text]") -> "[text]":
    n = len(old)
    m = len(new)
    # lcs[i][j]: longest common subsequence of old[i:] and new[j:]
    lcs = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            if old[i] == new[j]:
                lcs[i][j] = lcs[i + 1][j + 1] + 1
            else:
                lcs[i][j] = max(lcs[i + 1][j], lcs[i][j + 1])
    out = []
    i = 0
    j = 0
    while i < n or j < m:
        if i < n and j < m and old[i] == new[j]:
            out.append("  " + old[i])
            i += 1
            j += 1
        elif j >= m or (i < n and lcs[i][j + 1] <= lcs[i + 1][j]):
            out.append("- " + old[i])
            i += 1
        else:
            out.append("+ " + new[j])
            j += 1
    return out


FUNCTIONS = [changes]
