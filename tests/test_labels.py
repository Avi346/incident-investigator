import os

# data/ creates the label file; scoring/ is the only code allowed to read it
ALLOWED = ("scoring", os.path.join("investigator", "data"), "tests")


def python_files():
    for folder in ["investigator", "scoring", "experiments"]:
        for root, _, files in os.walk(folder):
            for name in files:
                if name.endswith(".py"):
                    yield os.path.join(root, name)


def test_only_scoring_reads_labels():
    offenders = []
    for path in python_files():
        if path.startswith(ALLOWED):
            continue
        text = open(path, encoding="utf-8").read()
        if "cases.parquet" in text or "from scoring" in text or "import scoring" in text:
            offenders.append(path)
    assert offenders == []
