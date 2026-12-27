from store import R, D, DATA, cities, menus, load
import csv

for name, records, size in [("restaurants", R, 120), ("dishes", D, 3000)]:
    rows = list(csv.DictReader((DATA / (name + ".csv")).open()))
    assert len(records) == len(rows) == size and set(records) == {r["id"] for r in rows}
    for row in rows:
        for k, v in records[row["id"]].items():
            assert row[k] == (";".join(v) if isinstance(v, list) else str(v)), (
                row["id"],
                k,
                row[k],
                v,
            )
assert len(cities) == 6 and all(len(ds) == 25 for ds in menus.values())
assert len(load("intents")) == 40
print("All catalogue fields verified")
