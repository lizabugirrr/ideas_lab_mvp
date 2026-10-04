"""Розумний розкрій: генетичний алгоритм + растровий декодер bottom-left.

Як це працює
------------
* **Декодер.** Лист (повний або залишок довільної форми) і кожна деталь (справжній контур,
  у 4 поворотах) растеризуються в сітку. Допустимі позиції деталі на листі — це кореляція
  маски деталі з маскою зайнятих клітинок (FFT). Деталь кладеться в найлівішу, потім
  найнижчу допустиму позицію; листи заповнюються по черзі (спершу залишки). Растеризація
  консервативна: деталь, розширена на половину зазору, завжди лежить у своїх клітинках,
  тож перекриття неможливі, а зазор між деталями — не менший за заданий.
* **Пошук.** Результат декодера залежить від порядку деталей. Генетичний алгоритм
  (OX-кросовер, мутації обміну та розвороту, турнірний відбір, елітизм) шукає порядок,
  за якого витрачається найменша площа металу: зайнята смуга кожного листа ліворуч від
  крайньої деталі. Так праворуч лишається суцільний діловий залишок. Пошук іде на грубій
  сітці в межах часового бюджету; найкращі порядки перераховуються на точній сітці.

Це метаевристика (еволюційний пошук), а не LLM чи нейромережа: вона швидка, пояснювана
й не потребує навчальних даних.
"""

from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import shapely
from scipy.signal import convolve, fftconvolve
from shapely import affinity
from shapely.geometry import Polygon, box

_HALF_DIAG = math.sqrt(2) / 2
_BIG = 1e12
MIN_REMNANT_AREA_MM2 = 100 * 100  # дрібніші шматки після порізки вважаємо відходом
ROTATIONS = (0, 90, 180, 270)


@dataclass
class NestItem:
    key: str  # ідентифікатор позиції кошика / замовлення
    geometry: Any  # shapely Polygon | MultiPolygon, мм
    quantity: int


@dataclass
class StockSheet:
    id: Any
    geometry: Any  # що залишилось від листа, shapely, мм
    is_new: bool = False  # віртуальний новий лист (передзамовлення)


@dataclass
class Placement:
    key: str
    rotation: int
    dx: float  # зсув після повороту навколо (0, 0)
    dy: float
    geometry: Any


@dataclass
class SheetUsage:
    sheet_id: Any
    is_new: bool
    geometry: Any
    placements: list[Placement] = field(default_factory=list)
    consumed_area: float = 0.0
    remnant: Any = None  # геометрія листа після вирізання деталей

    @property
    def part_area(self) -> float:
        return sum(p.geometry.area for p in self.placements)


@dataclass
class NestResult:
    sheets: list[SheetUsage]
    unplaced: dict[str, int]
    evaluations: int = 0
    generations: int = 0
    elapsed_s: float = 0.0

    @property
    def placements(self) -> list[Placement]:
        return [p for s in self.sheets for p in s.placements]

    @property
    def consumed_area(self) -> float:
        return sum(s.consumed_area for s in self.sheets)

    @property
    def part_area(self) -> float:
        return sum(s.part_area for s in self.sheets)

    @property
    def utilization(self) -> float:
        return self.part_area / self.consumed_area if self.consumed_area else 0.0

    @property
    def complete(self) -> bool:
        return not self.unplaced


# ------------------------------------------------------------------ растр


class _Shape:
    """Деталь певного типу в певному повороті, растеризована з урахуванням зазору."""

    def __init__(self, sid: int, type_idx: int, rotation: int, geom, norm: tuple[float, float],
                 res: float, gap: float):
        self.id, self.type_idx, self.rotation, self.geom = sid, type_idx, rotation, geom
        self.norm = norm  # на скільки зсунули повернуту деталь, щоб її bbox почався в (0, 0)
        dil = geom.buffer(gap / 2 + res * _HALF_DIAG + 1e-6)
        bx0, by0, bx1, by1 = dil.bounds
        nx, ny = math.ceil((bx1 - bx0) / res), math.ceil((by1 - by0) / res)
        xs = bx0 + (np.arange(nx) + 0.5) * res
        ys = by0 + (np.arange(ny) + 0.5) * res
        gx, gy = np.meshgrid(xs, ys, indexing="ij")
        shapely.prepare(dil)
        self.mask = shapely.contains_xy(dil, gx, gy)  # [x, y]
        self.maskf = self.mask.astype(np.float32)
        self.kernel = np.ascontiguousarray(self.maskf[::-1, ::-1])
        self.origin = (bx0, by0)
        self.nx, self.ny = nx, ny


class _Template:
    """Растр листа: які клітинки повністю в межах дозволеної зони."""

    def __init__(self, geometry, res: float, margin: float, gap: float):
        self.geometry, self.res = geometry, res
        x0, y0, x1, y1 = geometry.bounds
        self.x0, self.y0 = x0, y0
        nx, ny = max(int((x1 - x0) / res), 0), max(int((y1 - y0) / res), 0)
        allowed = geometry.buffer(-max(margin - gap / 2, 0) - res * _HALF_DIAG - 1e-6)
        if allowed.is_empty or nx == 0 or ny == 0:
            self.free = np.zeros((max(nx, 0), max(ny, 0)), dtype=bool)
        else:
            xs = x0 + (np.arange(nx) + 0.5) * res
            ys = y0 + (np.arange(ny) + 0.5) * res
            gx, gy = np.meshgrid(xs, ys, indexing="ij")
            shapely.prepare(allowed)
            self.free = shapely.contains_xy(allowed, gx, gy)
        self.blocked = (~self.free).astype(np.float32)
        self.colcum = np.concatenate([[0], np.cumsum(self.free.sum(axis=1))])
        self._initial: dict[int, np.ndarray] = {}

    def initial_map(self, shape: _Shape) -> np.ndarray:
        m = self._initial.get(shape.id)
        if m is None:
            fx, fy = self.free.shape[0] - shape.nx + 1, self.free.shape[1] - shape.ny + 1
            if fx <= 0 or fy <= 0 or not self.free.any():
                m = np.zeros((max(fx, 0), max(fy, 0)), dtype=bool)
            else:
                m = fftconvolve(self.blocked, shape.kernel, mode="valid") < 0.5
            self._initial[shape.id] = m
        return m


class _SheetState:
    def __init__(self, template: _Template, problem: _Level):
        self.t, self.problem = template, problem
        self.placed: list[tuple[_Shape, int, int]] = []
        self.maps: dict[int, list] = {}  # shape.id -> [feasible map, скільки розміщень враховано]

    def feasible(self, shape: _Shape) -> np.ndarray:
        entry = self.maps.get(shape.id)
        if entry is None:
            entry = self.maps[shape.id] = [self.t.initial_map(shape).copy(), 0]
        fmap, applied = entry
        for q, gx, gy in self.placed[applied:]:
            self.problem.block(fmap, shape, q, gx, gy)
        entry[1] = len(self.placed)
        return fmap

    def first_fit(self, shape: _Shape) -> tuple[int, int] | None:
        fmap = self.feasible(shape)
        if fmap.size == 0:
            return None
        flat = fmap.ravel()
        i = int(np.argmax(flat))
        if not flat[i]:
            return None
        return divmod(i, fmap.shape[1])

    @property
    def consumed_cells(self) -> int:
        if not self.placed:
            return 0
        right = max(gx + q.nx for q, gx, _ in self.placed)
        return int(self.t.colcum[min(right, len(self.t.colcum) - 1)])


class _Level:
    """Задача на одній роздільності сітки (груба — для пошуку, точна — для результату)."""

    def __init__(self, types: list, stock: list[StockSheet], new_sheet, res, margin, gap):
        self.res = res
        self.shapes: list[list[_Shape]] = []
        sid = 0
        for ti, geom in enumerate(types):
            variants: list[_Shape] = []
            for rot in ROTATIONS:
                g = affinity.rotate(geom, rot, origin=(0, 0))
                x0, y0, _, _ = g.bounds
                g = affinity.translate(g, -x0, -y0)
                s = _Shape(sid, ti, rot, g, (x0, y0), res, gap)
                if any(v.mask.shape == s.mask.shape and np.array_equal(v.mask, s.mask)
                       for v in variants):
                    continue  # симетрична деталь — поворот нічого не дає
                variants.append(s)
                sid += 1
            self.shapes.append(variants)
        self.templates = [_Template(s.geometry, res, margin, gap) for s in stock]
        self.new_template = _Template(new_sheet, res, margin, gap) if new_sheet is not None else None
        self._block_cache: dict[tuple[int, int], np.ndarray] = {}

    def block(self, fmap: np.ndarray, p: _Shape, q: _Shape, gx: int, gy: int) -> None:
        pattern = self._block_cache.get((p.id, q.id))
        if pattern is None:
            pattern = convolve(q.maskf, p.kernel, mode="full") > 0.5
            self._block_cache[(p.id, q.id)] = pattern
        x0, y0 = gx - p.nx + 1, gy - p.ny + 1
        fx0, fy0 = max(0, x0), max(0, y0)
        fx1 = min(fmap.shape[0], x0 + pattern.shape[0])
        fy1 = min(fmap.shape[1], y0 + pattern.shape[1])
        if fx0 < fx1 and fy0 < fy1:
            fmap[fx0:fx1, fy0:fy1] &= ~pattern[fx0 - x0:fx1 - x0, fy0 - y0:fy1 - y0]

    def decode(self, seq: list[int]) -> tuple[float, list[_SheetState], list[int]]:
        states = [_SheetState(t, self) for t in self.templates]
        unplaced: list[int] = []
        for t in seq:
            if not self._place(t, states):
                unplaced.append(t)
        cells = sum(s.consumed_cells for s in states)
        return len(unplaced) * _BIG + cells * self.res**2, states, unplaced

    def _place(self, t: int, states: list[_SheetState]) -> bool:
        for st in states:
            if self._place_on(t, st):
                return True
        if self.new_template is not None:
            st = _SheetState(self.new_template, self)
            if self._place_on(t, st):
                states.append(st)
                return True
        return False

    def _place_on(self, t: int, st: _SheetState) -> bool:
        best = None
        for shape in self.shapes[t]:
            pos = st.first_fit(shape)
            if pos is None:
                continue
            key = (pos[0] + shape.nx, pos[1])
            if best is None or key < best[0]:
                best = (key, shape, pos)
        if best is None:
            return False
        _, shape, (gx, gy) = best
        st.placed.append((shape, gx, gy))
        return True


# ------------------------------------------------------------------ генетичний алгоритм


def _order_crossover(a: list[int], b: list[int], rng: random.Random) -> list[int]:
    n = len(a)
    i, j = sorted(rng.sample(range(n), 2)) if n > 1 else (0, 0)
    child = [-1] * n
    child[i:j + 1] = a[i:j + 1]
    taken = set(a[i:j + 1])
    fill = [g for g in b if g not in taken]
    k = 0
    for pos in range(n):
        if child[pos] == -1:
            child[pos] = fill[k]
            k += 1
    return child


def _mutate(g: list[int], rng: random.Random) -> None:
    n = len(g)
    if n < 2:
        return
    if rng.random() < 0.6:
        i, j = rng.sample(range(n), 2)
        g[i], g[j] = g[j], g[i]
    else:
        i, j = sorted(rng.sample(range(n), 2))
        g[i:j + 1] = reversed(g[i:j + 1])


def nest(
    items: list[NestItem],
    stock: list[StockSheet],
    new_sheet_size: tuple[float, float] | None = None,
    gap: float = 5.0,
    margin: float = 10.0,
    time_budget_s: float = 3.0,
    seed: int = 0,
    kerf: float = 0.2,
) -> NestResult:
    """Розміщує всі деталі партії (один метал і товщина) на листах `stock`.

    `new_sheet_size` — якщо задано, при нестачі складу додаються нові листи такого розміру
    (режим передзамовлення). Порядок `stock` важливий: листи заповнюються по черзі.
    """
    started = time.monotonic()
    items = [i for i in items if i.quantity > 0]
    types = [shapely.simplify(i.geometry, 0.1) for i in items]
    instances = [ti for ti, it in enumerate(items) for _ in range(it.quantity)]
    new_sheet = box(0, 0, *new_sheet_size) if new_sheet_size else None
    if not instances:
        return NestResult([], {})
    if not stock and new_sheet is None:
        return NestResult([], {it.key: it.quantity for it in items})

    max_dim = max(
        [max(s.geometry.bounds[2] - s.geometry.bounds[0], s.geometry.bounds[3] - s.geometry.bounds[1])
         for s in stock] + ([max(new_sheet_size)] if new_sheet_size else [])
    )
    smallest_part = min(min(g.bounds[2] - g.bounds[0], g.bounds[3] - g.bounds[1]) for g in types)
    coarse_res = max(2.0, min(max_dim / 250, max(smallest_part / 4, 2.0)))
    fine_res = max(1.0, min(max_dim / 1200, coarse_res / 2))
    coarse = _Level(types, stock, new_sheet, coarse_res, margin, gap)

    rng = random.Random(seed)
    n = len(instances)
    area = [g.area for g in types]
    bbox_w = [g.bounds[2] - g.bounds[0] for g in types]
    bbox_h = [g.bounds[3] - g.bounds[1] for g in types]
    seeds = [
        sorted(range(n), key=lambda i: -area[instances[i]]),
        sorted(range(n), key=lambda i: -max(bbox_w[instances[i]], bbox_h[instances[i]])),
        sorted(range(n), key=lambda i: -bbox_h[instances[i]]),
        sorted(range(n), key=lambda i: -bbox_w[instances[i]]),
    ]
    pop_size = max(6, min(24, n * 2))
    while len(seeds) < pop_size:
        g = list(range(n))
        rng.shuffle(g)
        seeds.append(g)

    cache: dict[tuple, float] = {}
    evaluations = 0

    def fitness(genome: list[int]) -> float:
        nonlocal evaluations
        key = tuple(instances[i] for i in genome)
        f = cache.get(key)
        if f is None:
            f, _, _ = coarse.decode(list(key))
            cache[key] = f
            evaluations += 1
        return f

    population = [(fitness(g), g) for g in seeds]
    generations = 0
    deadline = started + time_budget_s
    stale = 0
    best_f = min(f for f, _ in population)
    # З одним типом деталей порядок нічого не змінює — шукати нема чого
    while time.monotonic() < deadline and stale < 25 and len(set(instances)) > 1:
        generations += 1
        population.sort(key=lambda x: x[0])
        nxt = population[:2]  # елітизм
        while len(nxt) < pop_size and time.monotonic() < deadline:
            pa = min(rng.sample(population, min(3, len(population))), key=lambda x: x[0])[1]
            pb = min(rng.sample(population, min(3, len(population))), key=lambda x: x[0])[1]
            child = _order_crossover(pa, pb, rng) if rng.random() < 0.9 else list(pa)
            if rng.random() < 0.5:
                _mutate(child, rng)
            nxt.append((fitness(child), child))
        population = nxt
        cur = min(f for f, _ in population)
        stale = 0 if cur < best_f - 1e-6 else stale + 1
        best_f = min(best_f, cur)

    # Точна сітка для кількох найкращих порядків
    population.sort(key=lambda x: x[0])
    fine = _Level(types, stock, new_sheet, fine_res, margin, gap)
    best = None
    seen: set[tuple] = set()
    for _, g in population:
        key = tuple(instances[i] for i in g)
        if key in seen:
            continue
        seen.add(key)
        decoded = fine.decode(list(key))
        if best is None or decoded[0] < best[0]:
            best = decoded
        if len(seen) >= 3:
            break
    assert best is not None
    _, states, unplaced_types = best

    sheets: list[SheetUsage] = []
    new_count = 0
    for k, st in enumerate(states):
        if not st.placed:
            continue
        if k < len(stock):
            src = stock[k]
            usage = SheetUsage(src.id, src.is_new, src.geometry)
        else:
            new_count += 1
            usage = SheetUsage(f"new-{new_count}", True, new_sheet)
        for shape, gx, gy in st.placed:
            # Зсув для нормалізованої повернутої деталі → зсув для вихідної геометрії,
            # повернутої навколо (0, 0). Спрощення контуру (≤0.1 мм) покриває зазор.
            total_dx = st.t.x0 + gx * fine.res - shape.origin[0] - shape.norm[0]
            total_dy = st.t.y0 + gy * fine.res - shape.origin[1] - shape.norm[1]
            g0 = affinity.rotate(items[shape.type_idx].geometry, shape.rotation, origin=(0, 0))
            usage.placements.append(Placement(
                items[shape.type_idx].key, shape.rotation, total_dx, total_dy,
                affinity.translate(g0, total_dx, total_dy),
            ))
        _finish_usage(usage, gap, kerf)
        sheets.append(usage)

    unplaced: dict[str, int] = {}
    for t in unplaced_types:
        unplaced[items[t].key] = unplaced.get(items[t].key, 0) + 1
    return NestResult(sheets, unplaced, evaluations, generations, time.monotonic() - started)


def _finish_usage(usage: SheetUsage, gap: float, kerf: float) -> None:
    g = usage.geometry
    x0, y0, _, y1 = g.bounds
    right = max(p.geometry.bounds[2] for p in usage.placements) + gap
    usage.consumed_area = g.intersection(box(x0, y0, right, y1)).area
    usage.remnant = cut_parts(g, [p.geometry for p in usage.placements], kerf)


def cut_parts(sheet_geometry, parts: list, kerf: float = 0.2):
    """Що лишиться від листа після вирізання деталей: лист мінус зовнішні контури деталей
    (вміст отворів — відхід). Дрібні шматки відкидаються."""
    outlines = []
    for p in parts:
        for poly in getattr(p, "geoms", [p]):
            outlines.append(Polygon(poly.exterior).buffer(kerf / 2))
    rest = sheet_geometry.difference(shapely.union_all(outlines)) if outlines else sheet_geometry
    pieces = [q for q in getattr(rest, "geoms", [rest]) if q.area >= MIN_REMNANT_AREA_MM2]
    if not pieces:
        return Polygon()
    return shapely.simplify(shapely.union_all(pieces), 0.2)
