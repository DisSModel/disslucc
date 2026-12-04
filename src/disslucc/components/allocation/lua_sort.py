"""
disslucc.allocation.lua_sort
----------------------------
Lua 5.3's ``table.sort`` (``ltablib.c``: ``auxsort`` / ``partition``), ported
step by step, so that cells with equal keys come out in the order TerraME 2.0.1
(Lua 5.3) puts them.

``table.sort`` is a quicksort and is not stable: among equal keys the result
depends on the algorithm's exact swaps. LuccME sorts cells this way (a
``Trajectory`` with ``greater`` calls ``table.sort(cells, greater)``), so a
model whose potentials have ties -- Lab10's neighbour shares take some 20
distinct values -- needs the same swaps to pick the same cells.

Checked against Lua 5.3 itself (``lupa``): identical order on random inputs with
many ties (``tests/test_lua_sort.py``), and identical cells on Lab10's own
potentials in all six years.

One part cannot be reproduced: when a partition comes out very unbalanced
(the smaller side under 1/128 of the range), Lua 5.3 switches to a pivot drawn
from ``clock()`` and ``time()`` for ranges of 100 elements or more. The result
then depends on when the program ran, in TerraME as well. This port keeps
choosing the middle element and records that it happened
(``LuaSort.randomized``); the caller can warn.
"""
from __future__ import annotations

from collections.abc import Callable, Sequence
from typing import Any

RANLIMIT = 100  # Lua 5.3's RANLIMIT


class LuaSort:
    """``table.sort(a, comp)`` of Lua 5.3, on a Python list (sorted in place)."""

    def __init__(self, comp: Callable[[Any, Any], bool]) -> None:
        self.comp = comp
        self.randomized = False  # True if Lua would have drawn a clock-based pivot

    def sort(self, a: list) -> list:
        # Lua arrays are 1-based: a[0] is a placeholder so indices match ltablib.c.
        self._a = [None, *a]
        n = len(a)
        if n > 1:
            self._auxsort(1, n, 0)
        a[:] = self._a[1:]
        return a

    def _partition(self, lo: int, up: int, pivot: Any) -> int:
        a, comp = self._a, self.comp
        i, j = lo, up - 1
        while True:
            i += 1
            while comp(a[i], pivot):                 # repeat ++i while a[i] < P
                if i == up - 1:
                    raise ValueError("invalid order function for sorting")
                i += 1
            j -= 1
            while comp(pivot, a[j]):                 # repeat --j while P < a[j]
                if j < i:
                    raise ValueError("invalid order function for sorting")
                j -= 1
            if j < i:                                # no elements to be exchanged
                a[up - 1], a[i] = a[i], pivot        # swap pivot (a[up - 1]) with a[i]
                return i
            a[i], a[j] = a[j], a[i]

    def _auxsort(self, lo: int, up: int, rnd: int) -> None:
        a, comp = self._a, self.comp
        while lo < up:                               # loop for tail recursion
            if comp(a[up], a[lo]):                   # a[up] < a[lo]?
                a[lo], a[up] = a[up], a[lo]
            if up - lo == 1:
                break
            # rnd != 0 only after an unbalanced partition; we keep the middle pivot (see module doc)
            p = (lo + up) // 2
            if comp(a[p], a[lo]):                    # a[p] < a[lo]?
                a[p], a[lo] = a[lo], a[p]
            elif comp(a[up], a[p]):                  # a[up] < a[p]?
                a[p], a[up] = a[up], a[p]
            if up - lo == 2:
                break
            pivot = a[p]
            a[p], a[up - 1] = a[up - 1], pivot       # a[p] = a[up - 1]; a[up - 1] = P
            p = self._partition(lo, up, pivot)
            if p - lo < up - p:                      # lower interval is shorter
                self._auxsort(lo, p - 1, rnd)
                n = p - lo
                lo = p + 1
            else:
                self._auxsort(p + 1, up, rnd)
                n = up - p
                up = p - 1
            if (up - lo) // 128 > n:                 # partition too imbalanced?
                rnd = 1
                if up - lo >= RANLIMIT:
                    self.randomized = True


def lua_sort_indices(keys: Sequence[float]) -> tuple[list[int], bool]:
    """Positions of ``keys`` after ``table.sort`` with ``greater = function(a, b) return a > b end``.

    Returns ``(order, randomized)``; ``order[0]`` is the position of the first
    element after sorting.
    """
    sorter = LuaSort(lambda i, j: keys[i] > keys[j])
    order = sorter.sort(list(range(len(keys))))
    return order, sorter.randomized
