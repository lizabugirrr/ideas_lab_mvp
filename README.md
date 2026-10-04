# Laser MVP — автоматична обробка заявок на лазерну порізку металу

MVP системи, яка:

0. **Миттєво перевіряє DXF-креслення**: знаходить розімкнені контури (де саме і на скільки мм
   роз'їхались кінці), подвійні лінії, текст і розміри, які не ріжуться, невказані одиниці,
   малі отвори; пропонує й застосовує **автоз'єднання розривів**; малює SVG з підсвіткою.
1. **Приймає заявку** (JSON; деталі — розмірами або DXF-кресленнями).
2. **Валідує її** за технологічними обмеженнями: матеріал і товщина є в каталозі,
   деталь вміщується на лист, коректні розміри й кількість, отвори не менші за товщину,
   немає незамкнених контурів.
3. **Робить розкрій (nesting)** — розкладає деталі на листи з мінімальними відходами
   (MaxRects + поворот на 90°, автоматичний вибір формату листа).
4. **Рахує кошторис** — довжина різу, час, маса металу, вартість.
5. **Видає статус**: `accepted` / `needs_review` / `rejected` + SVG-схеми розкрою.

## Швидкий старт

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev,dxf]'

# Перевірити креслення, отримати підсвітку і виправлений файл
.venv/bin/laser-mvp check-dxf data/examples/flange_broken.dxf --thickness 3 \
    --svg out/flange_broken.svg --fix out/flange_fixed.dxf

# Повна заявка: валідація → розкрій → кошторис
.venv/bin/laser-mvp process data/examples/order_dxf.json --svg out/
.venv/bin/pytest
```

## Структура

| Шлях | Призначення |
|---|---|
| `src/laser_mvp/models.py` | Заявка, деталь, каталог матеріалів |
| `src/laser_mvp/validation.py` | Правила валідації (помилки / попередження) |
| `src/laser_mvp/nesting.py` | Розкрій листа (MaxRects BSSF) |
| `src/laser_mvp/estimate.py` | Час і вартість порізки |
| `src/laser_mvp/dxf_check.py` | Аналіз DXF: контури, розриви, дублікати, автоз'єднання |
| `src/laser_mvp/dxf_import.py` | DXF → деталь заявки |
| `src/laser_mvp/svg.py` | SVG: схеми розкрою та креслення з підсвіткою |
| `src/laser_mvp/pipeline.py` | Конвеєр заявка → результат |
| `src/laser_mvp/cli.py` | CLI `laser-mvp` |
| `data/materials.json` | Каталог матеріалів, листів, швидкостей, цін |
| `data/examples/` | Приклади заявок і DXF (`scripts/make_example_dxf.py`) |
| `docs/` | Інтерв'ю з користувачами, roadmap |

## Формат заявки

```json
{
  "order_id": "ORD-0001",
  "customer": "ТОВ Приклад",
  "material": "steel_s235",
  "thickness_mm": 3,
  "parts": [
    {"id": "bracket", "width_mm": 200, "height_mm": 120, "quantity": 40,
     "holes": [{"diameter_mm": 10, "count": 4}]},
    {"id": "flange", "dxf": "flange_ok.dxf", "quantity": 12}
  ]
}
```

Цифри в `data/materials.json` (швидкості, ціни) — орієнтовні, їх треба замінити на реальні дані виробництва.

Шлях до `dxf` вказується відносно файлу заявки.

Плани розвитку — у [docs/roadmap.md](docs/roadmap.md), відгуки користувачів — у [docs/](docs/).
