"""
cleaning_utils.py
-----------------
Reusable data profiling, validation, cleaning, grading, merging, and
data-quality reporting functions for the Student Performance & Attendance
Analytics Platform.

Business rules BR-01 through BR-12 are implemented here as Python functions so
both ``python/data_cleaning.ipynb`` (Phase 3) and the automated ``pytest``
suite (Phase 6) share one verified implementation.
"""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# Configuration (mirrors GRADE_CONFIG table in Phase 4 / Oracle)
# Each tuple: (min_pct_inclusive, max_pct_exclusive_or_top, grade, is_pass)
# ---------------------------------------------------------------------------
GRADE_CONFIG = [
    (90.00, 100.01, "A+", True),
    (80.00, 90.00, "A", True),
    (70.00, 80.00, "B", True),
    (60.00, 70.00, "C", True),
    (50.00, 60.00, "D", True),
    (0.00, 50.00, "F", False),
]

INTERNAL_MIN, INTERNAL_MAX = 0.0, 30.0
EXTERNAL_MIN, EXTERNAL_MAX = 0.0, 70.0
ATTENDANCE_THRESHOLD = 75.00


def load_raw_marks(path: Path) -> pd.DataFrame:
    """Load raw student_marks.csv with explicit dtypes and parsed dates."""
    return pd.read_csv(
        path,
        dtype={
            "Student_ID": "string",
            "Student_Name": "string",
            "Department": "string",
            "Semester": "Int64",
            "Subject": "string",
            "Internal_Marks": "float64",
            "External_Marks": "float64",
            "Total_Marks": "float64",
            "Maximum_Marks": "Int64",
        },
        parse_dates=["Examination_Date"],
    )


def load_raw_attendance(path: Path) -> pd.DataFrame:
    """Load raw student_attendance.csv with explicit dtypes."""
    return pd.read_csv(
        path,
        dtype={
            "Student_ID": "string",
            "Semester": "Int64",
            "Total_Classes": "Int64",
            "Classes_Attended": "Int64",
            "Classes_Absent": "Int64",
            "Attendance_Percentage": "float64",
        },
    )


def deduplicate_dataframe(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Remove exact duplicate rows while returning removed copies for audit.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame]
        (deduplicated_df, removed_duplicates_df)
    """
    dup_mask = df.duplicated(keep="first")
    removed = df.loc[dup_mask].copy().reset_index(drop=True)
    cleaned = df.loc[~dup_mask].copy().reset_index(drop=True)
    return cleaned, removed


def assign_grade(percentage: float, dq_status: str = "VALID") -> str:
    """Assign a letter grade from GRADE_CONFIG or a data-quality sentinel.

    Implements BR-05, BR-07, and BR-08:
    - MISSING_MARKS -> 'INCOMPLETE'
    - INVALID_MARKS -> 'INVALID'
    - Valid percentage -> configurable lookup from GRADE_CONFIG
    """
    if dq_status == "MISSING_MARKS":
        return "INCOMPLETE"
    if dq_status == "INVALID_MARKS" or pd.isna(percentage):
        return "INVALID"

    for min_pct, max_pct, grade, _ in GRADE_CONFIG:
        if min_pct <= percentage < max_pct:
            return grade
    return "INVALID"


def assign_pass_status(grade: str) -> str:
    """Derive subject-level pass status from grade (BR-06, BR-07, BR-08)."""
    if grade == "INCOMPLETE":
        return "INCOMPLETE"
    if grade == "INVALID":
        return "INVALID"
    if grade == "F":
        return "FAIL"
    return "PASS"


def validate_and_clean_marks(marks_df: pd.DataFrame) -> pd.DataFrame:
    """Recompute totals, validate ranges, flag DQ_Status, and compute grades.

    Never alters invalid scores or converts NaN marks to 0 (BR-01..BR-08).
    """
    df = marks_df.copy()

    # BR-01: Recompute Total_Marks from Internal_Marks + External_Marks.
    # Addition with NaN naturally yields NaN (BR-07).
    df["Total_Marks"] = df["Internal_Marks"] + df["External_Marks"]

    missing_mask = df["Internal_Marks"].isna() | df["External_Marks"].isna()
    invalid_mask = (~missing_mask) & (
        (df["Internal_Marks"] < INTERNAL_MIN)
        | (df["Internal_Marks"] > INTERNAL_MAX)
        | (df["External_Marks"] < EXTERNAL_MIN)
        | (df["External_Marks"] > EXTERNAL_MAX)
        | (df["Maximum_Marks"].isna())
        | (df["Maximum_Marks"] <= 0)
    )

    df["DQ_Status"] = np.select(
        [missing_mask, invalid_mask],
        ["MISSING_MARKS", "INVALID_MARKS"],
        default="VALID",
    )

    # BR-03: Subject_Percentage is computed ONLY for VALID rows; quarantined
    # and incomplete rows stay NaN so they never leak into averages.
    valid_mask = df["DQ_Status"] == "VALID"
    df["Subject_Percentage"] = np.nan
    df.loc[valid_mask, "Subject_Percentage"] = (
        df.loc[valid_mask, "Total_Marks"]
        / df.loc[valid_mask, "Maximum_Marks"].astype("float64")
        * 100.0
    ).round(2)

    df["Grade"] = [
        assign_grade(pct, status)
        for pct, status in zip(df["Subject_Percentage"], df["DQ_Status"])
    ]
    df["Pass_Status"] = [assign_pass_status(g) for g in df["Grade"]]

    return df


def validate_and_clean_attendance(att_df: pd.DataFrame) -> pd.DataFrame:
    """Recompute attendance metrics and flag invalid or low-attendance records.

    Implements BR-09, BR-10, and BR-11.
    """
    df = att_df.copy()

    # Recompute derived columns rather than trusting raw CSV values.
    df["Classes_Absent"] = df["Total_Classes"] - df["Classes_Attended"]

    valid_denom = df["Total_Classes"].notna() & (df["Total_Classes"] > 0)
    df["Attendance_Percentage"] = np.nan
    df.loc[valid_denom, "Attendance_Percentage"] = (
        df.loc[valid_denom, "Classes_Attended"].astype("float64")
        / df.loc[valid_denom, "Total_Classes"].astype("float64")
        * 100.0
    ).round(2)

    invalid_mask = (
        df["Total_Classes"].isna()
        | df["Classes_Attended"].isna()
        | (df["Total_Classes"] <= 0)
        | (df["Classes_Attended"] < 0)
        | (df["Classes_Attended"] > df["Total_Classes"])
        | (df["Attendance_Percentage"] > 100.0)
    )

    df["DQ_Status"] = np.where(invalid_mask, "INVALID_ATTENDANCE", "VALID")

    # BR-10 & BR-11: Low_Attendance is evaluated only on VALID rows.
    # Invalid rows get pd.NA so they are excluded from attendance KPIs.
    df["Low_Attendance"] = pd.Series(pd.NA, index=df.index, dtype="boolean")
    valid_att = df["DQ_Status"] == "VALID"
    df.loc[valid_att, "Low_Attendance"] = (
        df.loc[valid_att, "Attendance_Percentage"] < ATTENDANCE_THRESHOLD
    )

    return df


def _determine_overall_result(row: pd.Series) -> str:
    """Assign student-level Overall_Result using consistent precedence.

    Precedence:
    1. NO_EXAM_RECORD if Subjects_Enrolled == 0
    2. FAIL if any valid subject was failed (Subjects_Failed > 0)
    3. INCOMPLETE if any subject is missing marks (Has_Incomplete)
    4. INVALID if any subject has out-of-range marks (Has_Invalid_Marks)
    5. PASS only when all enrolled subjects are valid and passed
    """
    if row["Subjects_Enrolled"] == 0:
        return "NO_EXAM_RECORD"
    if row["Subjects_Failed"] > 0:
        return "FAIL"
    if row["Has_Incomplete"]:
        return "INCOMPLETE"
    if row["Has_Invalid_Marks"]:
        return "INVALID"
    return "PASS"


def build_student_summary(
    cleaned_marks: pd.DataFrame, cleaned_attendance: pd.DataFrame
) -> pd.DataFrame:
    """Aggregate marks to student-semester grain and outer-join attendance.

    An OUTER join on (Student_ID, Semester) guarantees that neither DQ-03
    students (marks without attendance) nor DQ-08 students (attendance without
    marks) are silently dropped — all 110 students survive.
    """
    valid_marks = cleaned_marks.assign(
        _valid_total=np.where(
            cleaned_marks["DQ_Status"] == "VALID", cleaned_marks["Total_Marks"], 0.0
        ),
        _valid_max=np.where(
            cleaned_marks["DQ_Status"] == "VALID",
            cleaned_marks["Maximum_Marks"].astype("float64"),
            0.0,
        ),
        _is_valid=(cleaned_marks["DQ_Status"] == "VALID").astype(int),
        _is_pass=(cleaned_marks["Pass_Status"] == "PASS").astype(int),
        _is_fail=(cleaned_marks["Pass_Status"] == "FAIL").astype(int),
        _is_incomplete=(cleaned_marks["DQ_Status"] == "MISSING_MARKS"),
        _is_invalid=(cleaned_marks["DQ_Status"] == "INVALID_MARKS"),
    )

    marks_agg = (
        valid_marks.groupby(["Student_ID", "Semester"], as_index=False)
        .agg(
            Student_Name=("Student_Name", "first"),
            Department=("Department", "first"),
            Subjects_Enrolled=("Subject", "count"),
            Subjects_Valid=("_is_valid", "sum"),
            Subjects_Passed=("_is_pass", "sum"),
            Subjects_Failed=("_is_fail", "sum"),
            Has_Incomplete=("_is_incomplete", "any"),
            Has_Invalid_Marks=("_is_invalid", "any"),
            Valid_Total_Marks=("_valid_total", "sum"),
            Valid_Max_Marks=("_valid_max", "sum"),
        )
    )

    # BR-04: Overall_Percentage over valid subjects only.
    marks_agg["Overall_Percentage"] = np.where(
        marks_agg["Valid_Max_Marks"] > 0,
        (marks_agg["Valid_Total_Marks"] / marks_agg["Valid_Max_Marks"] * 100.0).round(2),
        np.nan,
    )

    att_cols = cleaned_attendance[
        [
            "Student_ID",
            "Semester",
            "Total_Classes",
            "Classes_Attended",
            "Classes_Absent",
            "Attendance_Percentage",
            "Low_Attendance",
            "DQ_Status",
        ]
    ].rename(columns={"DQ_Status": "Attendance_DQ_Status"})

    # OUTER JOIN preserves both marks-only (DQ-03) and attendance-only (DQ-08) students.
    merged = pd.merge(
        marks_agg,
        att_cols,
        on=["Student_ID", "Semester"],
        how="outer",
    )

    # Fill fallback metadata for DQ-08 (NO_EXAM_RECORD) students so downstream
    # relational loads (Phase 4) do not fail NOT NULL / FK constraints.
    no_exam_mask = merged["Subjects_Enrolled"].isna()
    merged["Student_Name"] = merged["Student_Name"].fillna("Unknown")
    merged["Department"] = merged["Department"].fillna("UNASSIGNED")
    for col in [
        "Subjects_Enrolled",
        "Subjects_Valid",
        "Subjects_Passed",
        "Subjects_Failed",
    ]:
        merged[col] = merged[col].fillna(0).astype("Int64")

    merged["Has_Incomplete"] = merged["Has_Incomplete"].fillna(False).astype(bool)
    merged["Has_Invalid_Marks"] = merged["Has_Invalid_Marks"].fillna(False).astype(bool)

    merged["Exam_Flag"] = np.select(
        [
            no_exam_mask,
            merged["Has_Incomplete"] | merged["Has_Invalid_Marks"],
        ],
        ["NO_EXAM_RECORD", "HAS_DEFECTS"],
        default="COMPLETE",
    )

    merged["Attendance_Flag"] = np.select(
        [
            merged["Attendance_DQ_Status"].isna(),
            merged["Attendance_DQ_Status"] == "INVALID_ATTENDANCE",
        ],
        ["NO_ATTENDANCE", "INVALID"],
        default="VALID",
    )

    merged["Overall_Result"] = merged.apply(_determine_overall_result, axis=1)

    # BR-12: DENSE_RANK descending on Overall_Percentage ONLY for students
    # with complete, valid marks (no missing, no invalid, and >= 1 exam).
    rank_eligible = (
        (merged["Subjects_Enrolled"] > 0)
        & (~merged["Has_Incomplete"])
        & (~merged["Has_Invalid_Marks"])
    )
    merged["Rank"] = pd.Series(pd.NA, index=merged.index, dtype="Int64")
    merged.loc[rank_eligible, "Rank"] = (
        merged.loc[rank_eligible, "Overall_Percentage"]
        .rank(method="dense", ascending=False)
        .astype("Int64")
    )

    ordered_cols = [
        "Student_ID",
        "Student_Name",
        "Department",
        "Semester",
        "Subjects_Enrolled",
        "Subjects_Valid",
        "Subjects_Passed",
        "Subjects_Failed",
        "Has_Incomplete",
        "Has_Invalid_Marks",
        "Overall_Percentage",
        "Overall_Result",
        "Rank",
        "Total_Classes",
        "Classes_Attended",
        "Classes_Absent",
        "Attendance_Percentage",
        "Low_Attendance",
        "Attendance_Flag",
        "Exam_Flag",
    ]
    return merged[ordered_cols].sort_values("Student_ID").reset_index(drop=True)


def build_dq_report(
    marks_dupes: pd.DataFrame,
    att_dupes: pd.DataFrame,
    cleaned_marks: pd.DataFrame,
    cleaned_attendance: pd.DataFrame,
    merged_students: pd.DataFrame,
) -> pd.DataFrame:
    """Compile one audit row per detected data-quality issue (DQ-01..DQ-08)."""
    issues = []

    # DQ-01: Missing marks
    for row in cleaned_marks[cleaned_marks["DQ_Status"] == "MISSING_MARKS"].itertuples():
        missing_parts = []
        if pd.isna(row.Internal_Marks):
            missing_parts.append("Internal_Marks")
        if pd.isna(row.External_Marks):
            missing_parts.append("External_Marks")
        issues.append(
            {
                "Defect_ID": "DQ-01",
                "Student_ID": row.Student_ID,
                "Subject": row.Subject,
                "Issue": f"Missing {', '.join(missing_parts)}",
                "Action_Taken": "Kept NaN (never converted to 0); graded INCOMPLETE; excluded from averages and rank",
            }
        )

    # DQ-02: Exact duplicate rows (marks + attendance)
    for row in marks_dupes.itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-02",
                "Student_ID": row.Student_ID,
                "Subject": row.Subject,
                "Issue": "Exact duplicate marks row",
                "Action_Taken": "Removed duplicate row; kept first occurrence",
            }
        )
    for row in att_dupes.itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-02",
                "Student_ID": row.Student_ID,
                "Subject": "",
                "Issue": "Exact duplicate attendance row",
                "Action_Taken": "Removed duplicate row; kept first occurrence",
            }
        )

    # DQ-03: Marks present, no attendance record
    for row in merged_students[merged_students["Attendance_Flag"] == "NO_ATTENDANCE"].itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-03",
                "Student_ID": row.Student_ID,
                "Subject": "",
                "Issue": "No attendance record found for student",
                "Action_Taken": "Retained student via outer join; flagged Attendance_Flag=NO_ATTENDANCE",
            }
        )

    # DQ-04: Out-of-range marks
    for row in cleaned_marks[cleaned_marks["DQ_Status"] == "INVALID_MARKS"].itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-04",
                "Student_ID": row.Student_ID,
                "Subject": row.Subject,
                "Issue": (
                    f"Out-of-range marks (Internal={row.Internal_Marks}, "
                    f"External={row.External_Marks})"
                ),
                "Action_Taken": "Quarantined; graded INVALID; excluded from averages and rank",
            }
        )

    # DQ-05: Invalid attendance
    for row in cleaned_attendance[
        cleaned_attendance["DQ_Status"] == "INVALID_ATTENDANCE"
    ].itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-05",
                "Student_ID": row.Student_ID,
                "Subject": "",
                "Issue": (
                    f"Invalid attendance (Attended={row.Classes_Attended}, "
                    f"Total={row.Total_Classes}, Pct={row.Attendance_Percentage})"
                ),
                "Action_Taken": "Flagged INVALID; excluded from attendance KPIs",
            }
        )

    # DQ-06: Low attendance (< 75.00% on valid records)
    low_mask = (cleaned_attendance["DQ_Status"] == "VALID") & (
        cleaned_attendance["Low_Attendance"].fillna(False)
    )
    for row in cleaned_attendance[low_mask].itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-06",
                "Student_ID": row.Student_ID,
                "Subject": "",
                "Issue": f"Attendance {row.Attendance_Percentage:.2f}% (< 75.00%)",
                "Action_Taken": "Flagged Low_Attendance=True",
            }
        )

    # DQ-07: Identical marks across all subjects within same (Department, Semester)
    complete_students = merged_students[
        (merged_students["Subjects_Enrolled"] > 0)
        & (~merged_students["Has_Incomplete"])
        & (~merged_students["Has_Invalid_Marks"])
    ]["Student_ID"]
    valid_complete = cleaned_marks[cleaned_marks["Student_ID"].isin(complete_students)]
    pivot = valid_complete.pivot_table(
        index=["Department", "Semester", "Student_ID"],
        columns="Subject",
        values="Total_Marks",
    )
    for (dept, sem), dept_grp in pivot.groupby(level=[0, 1]):
        # Drop subjects belonging to other (Department, Semester) groups
        grp = dept_grp.dropna(axis=1, how="all")
        # Group students having identical mark tuples across all subjects
        tuple_to_ids = {}
        for (_, _, sid), row_vals in grp.iterrows():
            key = tuple(row_vals.tolist())
            tuple_to_ids.setdefault(key, []).append(sid)
        for sids in tuple_to_ids.values():
            if len(sids) > 1:
                pair_str = "+".join(sorted(sids))
                issues.append(
                    {
                        "Defect_ID": "DQ-07",
                        "Student_ID": pair_str,
                        "Subject": "ALL",
                        "Issue": f"Identical marks across all subjects in {dept} Sem {sem}",
                        "Action_Taken": "Verified tied students receive identical DENSE_RANK()",
                    }
                )

    # DQ-08: Attendance present, no exam record
    for row in merged_students[merged_students["Exam_Flag"] == "NO_EXAM_RECORD"].itertuples():
        issues.append(
            {
                "Defect_ID": "DQ-08",
                "Student_ID": row.Student_ID,
                "Subject": "",
                "Issue": "No examination record found for student",
                "Action_Taken": "Retained student via outer join; flagged Exam_Flag=NO_EXAM_RECORD; excluded from rank",
            }
        )

    report_df = pd.DataFrame(
        issues, columns=["Defect_ID", "Student_ID", "Subject", "Issue", "Action_Taken"]
    )
    return report_df.sort_values(["Defect_ID", "Student_ID", "Subject"]).reset_index(drop=True)


def reconcile_with_ground_truth(
    dq_report: pd.DataFrame, ground_truth_path: Path
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Reconcile detected defects against injected_defects_log.csv.

    Returns
    -------
    tuple[pd.DataFrame, pd.DataFrame]
        (reconciliation_summary_by_defect_id, boundary_cases_df)
    """
    gt = pd.read_csv(ground_truth_path, dtype=str).fillna("")
    boundary_cases = gt[gt["Defect_ID"] == "BOUNDARY"].copy().reset_index(drop=True)
    gt_defects = gt[gt["Defect_ID"] != "BOUNDARY"].copy()

    det = dq_report.copy()
    det["Subject"] = det["Subject"].fillna("")

    gt_keys = set(zip(gt_defects["Defect_ID"], gt_defects["Student_ID"], gt_defects["Subject"]))
    det_keys = set(zip(det["Defect_ID"], det["Student_ID"], det["Subject"]))

    all_ids = sorted(set(gt_defects["Defect_ID"]) | set(det["Defect_ID"]))
    rows = []
    for defect_id in all_ids:
        g_sub = {k for k in gt_keys if k[0] == defect_id}
        d_sub = {k for k in det_keys if k[0] == defect_id}
        rows.append(
            {
                "Defect_ID": defect_id,
                "Expected": len(g_sub),
                "Detected": len(d_sub),
                "Matched": len(g_sub & d_sub),
                "Missed": len(g_sub - d_sub),
                "Unexpected": len(d_sub - g_sub),
            }
        )
    return pd.DataFrame(rows), boundary_cases
