from pathlib import Path

for root_name in ("tools",):
    total = 0
    count = 0
    for path in Path(root_name).rglob("*"):
        if path.is_file():
            count += 1
            total += path.stat().st_size
    print(f"{root_name}: {count} files, {total / 1024 / 1024:.2f} MB")
