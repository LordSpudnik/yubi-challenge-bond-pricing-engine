from datetime import date

from .calendars import add_months, is_eom


def generate_dates(dated: date, maturity: date, freq: int, eom: bool) -> list[date]:
    if freq == 0:
        return [dated, maturity]
    step = 12 // freq
    snap = eom and is_eom(maturity)
    dates = [maturity]
    k = 1
    while True:
        d = add_months(maturity, -step * k, snap)
        if d <= dated:
            break
        dates.append(d)
        k += 1
    dates.append(dated)
    return dates[::-1]
