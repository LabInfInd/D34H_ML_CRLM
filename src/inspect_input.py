#
import argparse
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("--input_folder", required=True)
args = parser.parse_args()

root = Path(args.input_folder)

print("=== INPUT FOLDER ===")
print(root)
print("Exists:", root.exists())

print("\n=== TOP LEVEL CONTENT ===")
try:
    for p in sorted(root.iterdir()):
        print(p)
except Exception as e:
    print("ERROR listing root:", repr(e))

dicom_root = root / "images" / "orthanc" / "dicom"

print("\n=== DICOM ROOT ===")
print(dicom_root)
print("Exists:", dicom_root.exists())

if dicom_root.exists():
    studies = [p for p in dicom_root.iterdir() if p.is_dir()]
    print("Number of study/patient folders:", len(studies))

    for study in sorted(studies)[:20]:
        print("\nSTUDY/PATIENT:", study.name)
        series_dirs = [p for p in study.iterdir() if p.is_dir()]
        print("Number of series:", len(series_dirs))

        for series in sorted(series_dirs)[:10]:
            files = [f for f in series.iterdir() if f.is_file()]
            print("  SERIES:", series.name, "| files:", len(files))
            for f in files[:3]:
                print("    file:", f.name)
else:
    print("\nDICOM root not found. Searching first 3 levels...")

    def walk_limited(path, max_depth=3, current_depth=0):
        if current_depth > max_depth:
            return
        try:
            for item in sorted(path.iterdir()):
                print("  " * current_depth + str(item))
                if item.is_dir():
                    walk_limited(item, max_depth, current_depth + 1)
        except Exception as e:
            print("  " * current_depth + "ERROR:", repr(e))

    walk_limited(root, max_depth=3)