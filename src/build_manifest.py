#
import argparse
from pathlib import Path
import pandas as pd
import pydicom


IMAGE_MASK_EXTENSIONS = (
    ".nii",
    ".nii.gz",
    ".nrrd",
    ".mha",
    ".mhd",
    ".dcm"
)


def safe_get(ds, field, default=""):
    try:
        return str(getattr(ds, field, default))
    except Exception:
        return default


def is_dicom_file(path: Path) -> bool:
    if not path.is_file():
        return False

    try:
        pydicom.dcmread(str(path), stop_before_pixels=True, force=True)
        return True
    except Exception:
        return False


def read_first_dicom(series_dir: Path):
    files = [p for p in series_dir.iterdir() if p.is_file()]

    if not files:
        return None, []

    for f in sorted(files):
        try:
            ds = pydicom.dcmread(str(f), stop_before_pixels=True, force=True)
            return ds, files
        except Exception:
            continue

    return None, files


def looks_like_dicom_series(path: Path) -> bool:
    if not path.is_dir():
        return False

    try:
        files = [p for p in path.iterdir() if p.is_file()]
    except Exception:
        return False

    if not files:
        return False

    for f in files[:10]:
        if is_dicom_file(f):
            return True

    return False


def discover_dicom_series_dirs(search_root: Path):
    series_dirs = []

    def walk(path: Path):
        if looks_like_dicom_series(path):
            series_dirs.append(path)
            return

        try:
            children = [p for p in path.iterdir() if p.is_dir()]
        except Exception:
            return

        for child in children:
            walk(child)

    if search_root.exists():
        walk(search_root)

    return series_dirs


def discover_mask_files(search_root: Path):
    mask_files = []

    if not search_root.exists():
        return mask_files

    for p in search_root.rglob("*"):
        if not p.is_file():
            continue

        name = p.name.lower()

        if name.endswith(IMAGE_MASK_EXTENSIONS):
            mask_files.append(p)

    return mask_files


def infer_study_folder(root: Path, path: Path):
    rel = path.relative_to(root)
    parts = rel.parts

    # Orthanc:
    # images/orthanc/dicom/<patient___studyuid>/<seriesuid>
    if (
        len(parts) >= 5
        and parts[0] == "images"
        and parts[1] == "orthanc"
        and parts[2] == "dicom"
    ):
        return parts[3]

    # TotalSegmentator:
    # images/external/totalsegmentator/<patient_or_study>/...
    if (
        len(parts) >= 4
        and parts[0] == "images"
        and parts[1] == "external"
        and parts[2] == "totalsegmentator"
    ):
        return parts[3]

    return ""


def infer_patient_id_from_study_folder(study_folder: str):
    if not study_folder:
        return ""

    # Caso tipo:
    # Paz20_D34H___2.16.840...
    if "___" in study_folder:
        return study_folder.split("___")[0]

    return study_folder


def infer_mask_type(path: Path):
    name = path.name.lower()
    full = str(path).lower()

    if "tumor_revised" in full or "tumour_revised" in full:
        return "liver_tumor_revised"

    if "liver_tumor" in full or "liver_tumour" in full or "tumor" in full or "tumour" in full:
        return "liver_tumor"

    if "vessel" in full:
        return "liver_vessels"

    if "liver" in full:
        return "liver"

    return "mask"


def try_get_referenced_series_uid(ds):
    referenced_series_uid = ""
    referenced_study_uid = ""

    try:
        if hasattr(ds, "ReferencedFrameOfReferenceSequence"):
            rfor = ds.ReferencedFrameOfReferenceSequence[0]

            if hasattr(rfor, "RTReferencedStudySequence"):
                rstudy = rfor.RTReferencedStudySequence[0]
                referenced_study_uid = safe_get(rstudy, "ReferencedSOPInstanceUID")

                if hasattr(rstudy, "RTReferencedSeriesSequence"):
                    rseries = rstudy.RTReferencedSeriesSequence[0]
                    referenced_series_uid = safe_get(rseries, "SeriesInstanceUID")
    except Exception:
        pass

    try:
        if not referenced_series_uid and hasattr(ds, "ReferencedSeriesSequence"):
            referenced_series_uid = safe_get(
                ds.ReferencedSeriesSequence[0],
                "SeriesInstanceUID",
            )
    except Exception:
        pass

    return referenced_series_uid, referenced_study_uid


def scan_dicom_series(root: Path, candidate_roots):
    rows = []

    for candidate in candidate_roots:
        search_root = root / candidate

        print(f"\n=== Searching DICOM root: {search_root} ===")
        print("Exists:", search_root.exists())

        if not search_root.exists():
            continue

        series_dirs = discover_dicom_series_dirs(search_root)
        print("DICOM series-like folders found:", len(series_dirs))

        for series_dir in sorted(series_dirs):
            ds, files = read_first_dicom(series_dir)

            study_folder = infer_study_folder(root, series_dir)
            inferred_patient_id = infer_patient_id_from_study_folder(study_folder)

            row = {
                "record_type": "dicom_series",
                "search_root": candidate,
                "study_folder": study_folder,
                "series_folder": series_dir.name,
                "n_files": len(files),
                "relative_path": str(series_dir.relative_to(root)),
                "absolute_path_on_compute": str(series_dir),
                "mask_type": "",
            }

            if ds is None:
                row.update({
                    "read_status": "error_no_readable_dicom",
                    "patient_id": inferred_patient_id,
                    "patient_name": "",
                    "study_date": "",
                    "modality": "",
                    "study_description": "",
                    "series_description": "",
                    "study_uid": "",
                    "series_uid": "",
                    "sop_class_uid": "",
                    "series_number": "",
                    "referenced_series_uid": "",
                    "referenced_study_uid": "",
                })
            else:
                referenced_series_uid, referenced_study_uid = try_get_referenced_series_uid(ds)

                patient_id = safe_get(ds, "PatientID")
                if not patient_id:
                    patient_id = inferred_patient_id

                row.update({
                    "read_status": "ok",
                    "patient_id": patient_id,
                    "patient_name": safe_get(ds, "PatientName"),
                    "study_date": safe_get(ds, "StudyDate"),
                    "modality": safe_get(ds, "Modality"),
                    "study_description": safe_get(ds, "StudyDescription"),
                    "series_description": safe_get(ds, "SeriesDescription"),
                    "study_uid": safe_get(ds, "StudyInstanceUID"),
                    "series_uid": safe_get(ds, "SeriesInstanceUID"),
                    "sop_class_uid": safe_get(ds, "SOPClassUID"),
                    "series_number": safe_get(ds, "SeriesNumber"),
                    "body_part_examined": safe_get(ds, "BodyPartExamined"),
                    "manufacturer": safe_get(ds, "Manufacturer"),
                    "manufacturer_model_name": safe_get(ds, "ManufacturerModelName"),
                    "slice_thickness": safe_get(ds, "SliceThickness"),
                    "spacing_between_slices": safe_get(ds, "SpacingBetweenSlices"),
                    "pixel_spacing": safe_get(ds, "PixelSpacing"),
                    "rows": safe_get(ds, "Rows"),
                    "columns": safe_get(ds, "Columns"),
                    "referenced_series_uid": referenced_series_uid,
                    "referenced_study_uid": referenced_study_uid,
                })

            rows.append(row)

    return rows


def scan_totalsegmentator_masks(root: Path, candidate_roots):
    rows = []

    for candidate in candidate_roots:
        search_root = root / candidate

        print(f"\n=== Searching mask root: {search_root} ===")
        print("Exists:", search_root.exists())

        if not search_root.exists():
            continue

        mask_files = discover_mask_files(search_root)
        print("Mask files found:", len(mask_files))

        for mask_file in sorted(mask_files):
            study_folder = infer_study_folder(root, mask_file)
            patient_id = infer_patient_id_from_study_folder(study_folder)

            mask_type = infer_mask_type(mask_file)

            rows.append({
                "record_type": "mask_file",
                "search_root": candidate,
                "study_folder": study_folder,
                "series_folder": "",
                "n_files": 1,
                "relative_path": str(mask_file.relative_to(root)),
                "absolute_path_on_compute": str(mask_file),
                "read_status": "ok",
                "patient_id": patient_id,
                "patient_name": "",
                "study_date": "",
                "modality": "MASK",
                "study_description": "",
                "series_description": mask_file.name,
                "study_uid": "",
                "series_uid": "",
                "sop_class_uid": "",
                "series_number": "",
                "body_part_examined": "",
                "manufacturer": "",
                "manufacturer_model_name": "",
                "slice_thickness": "",
                "spacing_between_slices": "",
                "pixel_spacing": "",
                "rows": "",
                "columns": "",
                "referenced_series_uid": "",
                "referenced_study_uid": "",
                "mask_type": mask_type,
            })

    return rows


def pick_best_mask(mask_df, preferred_types):
    if mask_df.empty:
        return None

    tmp = mask_df.copy()
    tmp["score"] = 0

    for idx, mask_type in enumerate(preferred_types):
        score = 100 - idx * 10
        tmp.loc[tmp["mask_type"] == mask_type, "score"] = score

    tmp = tmp.sort_values(["score", "relative_path"], ascending=[False, True])

    if tmp.iloc[0]["score"] <= 0:
        return None

    return tmp.iloc[0]


def pick_best_dicom_annotation(ann_df):
    if ann_df.empty:
        return None

    tmp = ann_df.copy()
    tmp["desc_lower"] = tmp["series_description"].fillna("").str.lower()
    tmp["score"] = 0

    tmp.loc[tmp["modality"] == "RTSTRUCT", "score"] += 20
    tmp.loc[tmp["modality"] == "SEG", "score"] += 30

    tmp.loc[tmp["desc_lower"].str.contains("revised", na=False), "score"] += 100
    tmp.loc[tmp["desc_lower"].str.contains("tumor|tumour|lesion|metast", regex=True, na=False), "score"] += 60
    tmp.loc[tmp["desc_lower"].str.contains("liver", na=False), "score"] += 30

    tmp = tmp.sort_values(["score", "n_files"], ascending=[False, False])
    return tmp.iloc[0]


def build_patient_manifest(df):
    rows = []

    ct_df = df[df["modality"] == "CT"].copy()

    dicom_ann_df = df[df["modality"].isin(["RTSTRUCT", "SEG"])].copy()
    mask_df = df[df["modality"] == "MASK"].copy()

    for _, ct in ct_df.iterrows():
        patient_id = ct.get("patient_id", "")
        study_uid = ct.get("study_uid", "")
        study_folder = ct.get("study_folder", "")
        ct_series_uid = ct.get("series_uid", "")

        # Matching annotazioni DICOM
        matched_dicom = dicom_ann_df[
            dicom_ann_df["referenced_series_uid"].fillna("") == ct_series_uid
        ].copy()

        dicom_match_strategy = "referenced_series_uid"

        if matched_dicom.empty and patient_id and study_uid:
            matched_dicom = dicom_ann_df[
                (dicom_ann_df["patient_id"].fillna("") == patient_id)
                & (dicom_ann_df["study_uid"].fillna("") == study_uid)
            ].copy()
            dicom_match_strategy = "patient_id_and_study_uid"

        if matched_dicom.empty and patient_id:
            matched_dicom = dicom_ann_df[
                dicom_ann_df["patient_id"].fillna("") == patient_id
            ].copy()
            dicom_match_strategy = "patient_id"

        if matched_dicom.empty and study_folder:
            matched_dicom = dicom_ann_df[
                dicom_ann_df["study_folder"].fillna("") == study_folder
            ].copy()
            dicom_match_strategy = "study_folder"

        chosen_dicom = pick_best_dicom_annotation(matched_dicom)

        # Matching maschere TotalSegmentator
        matched_masks = pd.DataFrame()

        if study_folder:
            matched_masks = mask_df[
                mask_df["study_folder"].fillna("") == study_folder
            ].copy()

        if matched_masks.empty and patient_id:
            matched_masks = mask_df[
                mask_df["patient_id"].fillna("") == patient_id
            ].copy()

        liver_mask = pick_best_mask(
            matched_masks,
            preferred_types=["liver"],
        )

        tumor_mask = pick_best_mask(
            matched_masks,
            preferred_types=[
                "liver_tumor_revised",
                "liver_tumor",
            ],
        )

        vessels_mask = pick_best_mask(
            matched_masks,
            preferred_types=["liver_vessels"],
        )

        has_dicom_annotation = chosen_dicom is not None
        has_liver_mask = liver_mask is not None
        has_tumor_mask = tumor_mask is not None
        has_any_mask = has_liver_mask or has_tumor_mask or vessels_mask is not None

        if has_liver_mask or has_tumor_mask:
            status = "ready_for_radiomics_masks"
        elif has_dicom_annotation:
            status = "ready_for_conversion_dicom_annotation"
        else:
            status = "missing_annotation"

        row = {
            "patient_id": patient_id,
            "study_uid": study_uid,
            "study_folder": study_folder,
            "ct_series_uid": ct_series_uid,
            "ct_series_description": ct.get("series_description", ""),
            "ct_relative_path": ct.get("relative_path", ""),
            "ct_n_files": ct.get("n_files", ""),
            "has_dicom_annotation": has_dicom_annotation,
            "has_mask_files": has_any_mask,
            "has_liver_mask": has_liver_mask,
            "has_tumor_mask": has_tumor_mask,
            "status": status,
            "n_dicom_annotations_matched": len(matched_dicom),
            "n_masks_matched": len(matched_masks),
            "dicom_annotation_match_strategy": dicom_match_strategy if has_dicom_annotation else "",
        }

        if chosen_dicom is not None:
            row.update({
                "dicom_annotation_type": chosen_dicom.get("modality", ""),
                "dicom_annotation_series_uid": chosen_dicom.get("series_uid", ""),
                "dicom_annotation_series_description": chosen_dicom.get("series_description", ""),
                "dicom_annotation_relative_path": chosen_dicom.get("relative_path", ""),
            })
        else:
            row.update({
                "dicom_annotation_type": "",
                "dicom_annotation_series_uid": "",
                "dicom_annotation_series_description": "",
                "dicom_annotation_relative_path": "",
            })

        if liver_mask is not None:
            row["liver_mask_relative_path"] = liver_mask.get("relative_path", "")
        else:
            row["liver_mask_relative_path"] = ""

        if tumor_mask is not None:
            row["tumor_mask_relative_path"] = tumor_mask.get("relative_path", "")
            row["tumor_mask_type"] = tumor_mask.get("mask_type", "")
        else:
            row["tumor_mask_relative_path"] = ""
            row["tumor_mask_type"] = ""

        if vessels_mask is not None:
            row["vessels_mask_relative_path"] = vessels_mask.get("relative_path", "")
        else:
            row["vessels_mask_relative_path"] = ""

        rows.append(row)

    return pd.DataFrame(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input_folder", required=True)
    parser.add_argument("--output_folder", required=True)
    parser.add_argument(
        "--dicom_roots",
        nargs="+",
        default=["images/orthanc/dicom"],
    )
    parser.add_argument(
        "--mask_roots",
        nargs="+",
        default=["images/external/totalsegmentator"],
    )

    args = parser.parse_args()

    root = Path(args.input_folder)
    output_folder = Path(args.output_folder)
    output_folder.mkdir(parents=True, exist_ok=True)

    print("INPUT FOLDER:", root)
    print("EXISTS:", root.exists())
    print("DICOM ROOTS:", args.dicom_roots)
    print("MASK ROOTS:", args.mask_roots)

    dicom_rows = scan_dicom_series(root, args.dicom_roots)
    mask_rows = scan_totalsegmentator_masks(root, args.mask_roots)

    rows = dicom_rows + mask_rows

    df = pd.DataFrame(rows)

    all_csv = output_folder / "manifest_all_series_and_masks.csv"
    df.to_csv(all_csv, index=False)

    print("\nSaved:", all_csv)
    print("Total records:", len(df))

    print("\n=== Modality count ===")
    print(df["modality"].value_counts(dropna=False).to_string())

    print("\n=== Record type count ===")
    print(df["record_type"].value_counts(dropna=False).to_string())

    print("\n=== Mask type count ===")
    if "mask_type" in df.columns:
        print(df["mask_type"].value_counts(dropna=False).to_string())

    patient_manifest = build_patient_manifest(df)

    patient_csv = output_folder / "radiomics_patient_manifest.csv"
    patient_manifest.to_csv(patient_csv, index=False)

    print("\nSaved:", patient_csv)

    print("\n=== Patient manifest status ===")
    print(patient_manifest["status"].value_counts(dropna=False).to_string())

    print("\n=== Mask availability ===")
    print("has_liver_mask:")
    print(patient_manifest["has_liver_mask"].value_counts(dropna=False).to_string())
    print("has_tumor_mask:")
    print(patient_manifest["has_tumor_mask"].value_counts(dropna=False).to_string())

    print("\n=== First ready cases ===")
    ready = patient_manifest[
        patient_manifest["status"].isin([
            "ready_for_radiomics_masks",
            "ready_for_conversion_dicom_annotation",
        ])
    ]

    cols = [
        "patient_id",
        "status",
        "ct_series_description",
        "ct_relative_path",
        "liver_mask_relative_path",
        "tumor_mask_relative_path",
        "dicom_annotation_type",
        "dicom_annotation_relative_path",
    ]

    print(ready[cols].head(50).to_string(index=False))


if __name__ == "__main__":
    main()