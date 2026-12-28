"""R17.7：起算日後的新交易日，第一次執行就要能寫出結果檔，且與重跑一致。合成資料，不連網。"""
import copy
import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from desk_ui import classic as C, classic_job as J
from test_r140_classic import walk

DUMP = dict(ensure_ascii=False, allow_nan=False)


def _wanted():
    w = J.universe()[:14]
    return w if J.BENCH in {x[0] for x in w} else w[:13] + [x for x in J.universe() if x[0] == J.BENCH]


def _frames(wanted, end):
    full = {}
    for i, x in enumerate(wanted):
        f = walk(i, 720)
        f.index = pd.bdate_range(end="2027-01-08", periods=len(f))
        full[x[0]] = C.prepare(f[f.index <= end])
    return full


@pytest.mark.parametrize("cut", [False, True])
def test_each_new_day_is_written_on_the_first_run(cut):
    wanted, book, held = _wanted(), None, 0
    book = J.read_state("/nonexistent/state.json")
    for day in pd.bdate_range("2026-12-28", "2027-01-08"):
        frames = _frames(wanted, day)
        if cut and day == pd.Timestamp("2027-01-05"):           # 大跌日：觸發暫停進場
            for f in frames.values():
                f.loc[day, ["Open", "High", "Low", "Close"]] *= 0.93
        now = datetime(day.year, day.month, day.day, 10, tzinfo=timezone.utc)
        first = J.build(frames, {"events": []}, now, wanted, book)
        text = json.dumps(first, **DUMP)
        book = json.loads(json.dumps(book, **DUMP))
        held += sum(len(s["live"]["holdings"]) for s in first["strategies"].values())
        assert all(type(s["live"]["paused"]) is bool for s in first["strategies"].values())
        again = J.build(frames, {"events": []}, now, wanted, copy.deepcopy(book))
        assert json.dumps(again, **DUMP) == text
    assert held
