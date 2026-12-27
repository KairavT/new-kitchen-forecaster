"""Download the bakery and restaurant data into data/ (7 MB)."""

from new_kitchen.data import DATA_DIR, download

if __name__ == "__main__":
    download()
    print(f"ready in {DATA_DIR}")
