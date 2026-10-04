# Laser MVP — автоматична обробка заявок на лазерну порізку металу

MVP системи, яка:

1. **Приймає заявку** (JSON; DXF-креслення — опційно).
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
.venv/bin/pip install -e '.[dev]'        # + '.[dxf]' для імпорту DXF
.venv/bin/laser-mvp process data/examples/order_ok.json --svg out/
.venv/bin/pytest
```

## Структура

| Шлях | Призначення |
|---|---|
| `src/laser_mvp/models.py` | Заявка, деталь, каталог матеріалів |
| `src/laser_mvp/validation.py` | Правила валідації (помилки / попередження) |
| `src/laser_mvp/nesting.py` | Розкрій листа (MaxRects BSSF) |
| `src/laser_mvp/estimate.py` | Час і вартість порізки |
| `src/laser_mvp/dxf_import.py` | Читання деталі з DXF (`ezdxf`) |
| `src/laser_mvp/pipeline.py` | Конвеєр заявка → результат |
| `src/laser_mvp/cli.py` | CLI `laser-mvp` |
| `data/materials.json` | Каталог матеріалів, листів, швидкостей, цін |
| `data/examples/` | Приклади заявок |

## Формат заявки

```json
{
  "order_id": "ORD-0001",
  "customer": "ТОВ Приклад",
  "material": "steel_s235",
  "thickness_mm": 3,
  "parts": [
    {"id": "bracket", "width_mm": 200, "height_mm": 120, "quantity": 40,
     "holes": [{"diameter_mm": 10, "count": 4}]}
  ]
}
```

Цифри в `data/materials.json` (швидкості, ціни) — орієнтовні, їх треба замінити на реальні дані виробництва.

Плани розвитку — у [docs/roadmap.md](docs/roadmap.md).
