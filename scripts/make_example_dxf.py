"""Генерує демо-креслення в data/examples/: коректне і з типовими помилками."""

from pathlib import Path

import ezdxf

OUT = Path(__file__).resolve().parents[1] / "data/examples"


def flange(broken: bool) -> ezdxf.document.Drawing:
    doc = ezdxf.new()
    doc.header["$INSUNITS"] = 4
    msp = doc.modelspace()
    # Пластина 240x140 з заокругленими кутами R20, зібрана з окремих LINE/ARC
    msp.add_line((20, 0), (220, 0))
    msp.add_arc((220, 20), 20, 270, 360)
    msp.add_line((240, 20), (240, 120))
    msp.add_arc((220, 120), 20, 0, 90)
    msp.add_line((220, 140), (20, 140) if not broken else (28, 147))  # кінець «з'їхав» на ~10 мм
    msp.add_arc((20, 120), 20, 90, 180)
    msp.add_line((0, 120), (0, 20))
    msp.add_arc((20, 20), 20, 180, 270)
    for x in (40, 200):
        for y in (40, 100):
            msp.add_circle((x, y), 6)
    msp.add_lwpolyline([(90, 50), (150, 50), (150, 90), (90, 90)], close=True)
    if broken:
        msp.add_line((90, 50), (150, 50))  # подвійна лінія
        msp.add_circle((120, 120), 1)  # отвір Ø2 — менший за товщину
        msp.add_text("FLANGE v2", dxfattribs={"insert": (60, 20), "height": 8})
    return doc


if __name__ == "__main__":
    flange(False).saveas(OUT / "flange_ok.dxf")
    flange(True).saveas(OUT / "flange_broken.dxf")
    print("OK:", OUT)
