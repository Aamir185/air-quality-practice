"""Plays the part of an upstream system misbehaving, for the Check step."""

import shutil

from ingest import RAW_DIR, load_cities

city_folder = RAW_DIR / f"city_id={load_cities()[0]['city_id']}"
newest = max(p for p in city_folder.glob("*.json") if "copy" not in p.name)
shutil.copy(newest, newest.with_name(f"{newest.stem}-copy.json"))
print("Something just went wrong upstream. Run 'make run' and find out what.")
