"""Read-only replay of saved calendar learning; run from the repository root."""
import json
from pathlib import Path
import sys
from collections import Counter

sys.path.insert(0, str(Path("src").resolve()))
import pandas as pd
from tv_history.calendar import learn_calendar, shape
from tv_history.config import load_settings
from tv_history.storage import CsvStorage
from tv_history.calendar import expected_boundary
from tv_history.finality import completion_details, finalization_delay


def main():
    settings = load_settings()
    storage = CsvStorage(settings)
    for asset in ("RUS:SI1!", "RUS:MX1!"):
        saved = json.loads((storage.path_for(asset).parent / "calendar.json").read_text())
        frames = {tf: storage.read(asset, tf) for tf in ("1h", "4h", "1D", "1W")}
        captured = {}

        def trace(frame, event, arg):
            if frame.f_code is learn_calendar.__code__ and event == "return":
                captured.update(frame.f_locals)
            return trace

        sys.settrace(trace)
        try:
            rebuilt = learn_calendar(asset, frames, settings, pd.Timestamp(saved["built_at"]))
        finally:
            sys.settrace(None)
        zone = rebuilt["timezone"]
        print(json.dumps({"asset": asset, "replay_at": saved["built_at"],
                          "minimum_matches": settings.calendar_min_observations,
                          "templates_match_saved": set(rebuilt["session_templates"]) ==
                              {str(("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday").index(d)) for d in saved["sessions"]},
                          "rule_keys": list(rebuilt["rules"])}))
        for key, counter in captured["counts"].items():
            if key[0] == 2:
                print("Wednesday candidate patterns", key)
                for pattern, count in counter.most_common():
                    dates = [str(p.index[0].tz_convert(zone).date()) for p in captured["candidates"]
                             if (p.index[0].tz_convert(zone).weekday(), p.index[0].tz_convert(zone).hour,
                                 p.index[0].tz_convert(zone).minute) == key and shape(p.index, zone) == pattern
                             and p.index[0].tz_convert(zone).date() in captured["recent_dates"]]
                    print(json.dumps({"hours": len(pattern), "first": pattern[0], "last": pattern[-1],
                                      "count": count, "dates": dates}))
        for key in ("1h|1:23:00", "1h|2:23:00", "1h|4:23:00"):
            print(key, "observation counts", repr(Counter(captured["observations"].get(key, []))))
        raw = pd.Timestamp("2026-11-18T20:00Z")
        cutoff = pd.Timestamp("2026-11-18T21:00Z") + finalization_delay(settings, asset)
        target = frames["1h"].loc[[raw]].copy()
        target.attrs["completion_context"] = {
            "timeframe": "1h", "calendar": rebuilt, "raw_opens": [raw.isoformat()],
            "receipts": frames["1h"].attrs.get("receipts", {}),
        }
        detail = completion_details(target, pd.Timedelta(hours=1), cutoff,
                                    finalization_delay(settings, asset)).iloc[0].to_dict()
        assert expected_boundary(rebuilt, "1h", raw, cutoff) == pd.Timestamp("2026-11-18T21:00Z")
        assert detail["is_bar_complete"] and detail["completion_reason"] == "session_boundary_delay"
        print("Wednesday cached completion replay", json.dumps(detail))


if __name__ == "__main__":
    main()
