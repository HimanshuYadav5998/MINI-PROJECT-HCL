"""
generate_dataset.py
-------------------
Generates two synthetic, realistic datasets for the
Student Performance & Attendance Dashboard project:

    dataset/raw/student_marks.csv       (grain: student x subject x exam)
    dataset/raw/student_attendance.csv  (grain: student x semester)

It deliberately injects the data-quality defects DQ-01 to DQ-08 defined in
the project specification, and writes a ground-truth log of every injected
defect to python/injected_defects_log.csv (used for testing in Phase 6).

Run from the repository root:
    python python/generate_dataset.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

# ---------------------------------------------------------------------------
# 1. Configuration
# ---------------------------------------------------------------------------
SEED = 42                 # fixed seed -> the same data on every run
N_STUDENTS = 110          # STU001..STU110
NO_EXAM_STUDENTS = 4      # last 4 students get attendance only (DQ-08)

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "dataset" / "raw"
LOG_PATH = ROOT / "python" / "injected_defects_log.csv"

rng = np.random.default_rng(SEED)

FIRST_NAMES = [
    "Aarav", "Vivaan", "Aditya", "Arjun", "Sai", "Reyansh", "Krishna", "Ishaan",
    "Rohan", "Kabir", "Ananya", "Diya", "Saanvi", "Aadhya", "Kavya", "Priya",
    "Riya", "Sneha", "Pooja", "Neha", "Rahul", "Amit", "Vikas", "Manish",
    "Deepak", "Nikhil", "Shivam", "Harsh", "Tanvi", "Muskan", "Simran", "Khushi",
    "Yash", "Ayush", "Kunal", "Sakshi", "Anjali", "Mohit", "Ritika", "Gaurav",
]
LAST_NAMES = [
    "Sharma", "Verma", "Gupta", "Yadav", "Singh", "Kumar", "Agarwal", "Mishra",
    "Chauhan", "Tiwari", "Pandey", "Jain", "Saxena", "Srivastava", "Rawat",
    "Tyagi", "Mehta", "Patel", "Reddy", "Nair", "Joshi", "Bansal", "Malhotra",
]

DEPARTMENTS = ["CSE", "IT", "ECE", "ME"]
DEPT_WEIGHTS = [0.35, 0.25, 0.20, 0.20]
SEMESTERS = [3, 5]

# 4 subjects for each (department, semester)
SUBJECTS = {
    ("CSE", 3): ["Data Structures", "Discrete Mathematics",
                 "Computer Organization and Architecture", "Python Programming"],
    ("CSE", 5): ["Database Management Systems", "Design and Analysis of Algorithms",
                 "Compiler Design", "Web Technology"],
    ("IT", 3):  ["Data Structures", "Discrete Mathematics",
                 "Digital Electronics", "Object Oriented Programming"],
    ("IT", 5):  ["Database Management Systems", "Computer Networks",
                 "Software Engineering", "Web Technology"],
    ("ECE", 3): ["Electronic Devices", "Signals and Systems",
                 "Network Analysis", "Digital System Design"],
    ("ECE", 5): ["Analog Communication", "Microprocessors and Microcontrollers",
                 "Control Systems", "Electromagnetic Field Theory"],
    ("ME", 3):  ["Engineering Mechanics", "Thermodynamics",
                 "Materials Engineering", "Fluid Mechanics"],
    ("ME", 5):  ["Heat and Mass Transfer", "Machine Design",
                 "Manufacturing Processes", "Theory of Machines"],
}

EXAM_START = pd.Timestamp("2026-11-16")   # end-semester exams, one paper every 2 days
INTERNAL_MAX, EXTERNAL_MAX, MAXIMUM_MARKS = 30, 70, 100

defect_log = []   # ground truth of every injected defect


def log_defect(defect_id, student_id, subject, description):
    """Record one injected defect so tests can verify it was detected later."""
    defect_log.append({"Defect_ID": defect_id, "Student_ID": student_id,
                       "Subject": subject, "Description": description})


# ---------------------------------------------------------------------------
# 2. Students
# ---------------------------------------------------------------------------
def build_students():
    """Create the student master list with a hidden 'ability' score.

    'ability' drives both marks and attendance, so the dashboard later shows
    a realistic positive relationship between attendance and performance.
    It is NOT written to the CSV files.
    """
    # A dict keeps insertion order (a set would not), so runs are reproducible
    names = {}
    while len(names) < N_STUDENTS:
        names[f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"] = None

    students = pd.DataFrame({
        "Student_ID": [f"STU{i:03d}" for i in range(1, N_STUDENTS + 1)],
        "Student_Name": list(names),
        "Department": rng.choice(DEPARTMENTS, size=N_STUDENTS, p=DEPT_WEIGHTS),
        "Semester": rng.choice(SEMESTERS, size=N_STUDENTS),
        "ability": rng.normal(0, 1, size=N_STUDENTS),
    })
    return students


# ---------------------------------------------------------------------------
# 3. Attendance (clean version first, defects injected later)
# ---------------------------------------------------------------------------
def build_attendance(students):
    # Every (department, semester) group has the same number of classes.
    # Multiples of 4 make an exact 75.00% possible (needed for boundary tests).
    group_classes = {key: int(rng.choice([72, 76, 80, 84, 88])) for key in SUBJECTS}

    rows = []
    for s in students.itertuples():
        total = group_classes[(s.Department, s.Semester)]
        pct = np.clip(82 + 5.5 * s.ability + rng.normal(0, 7), 45, 99)
        attended = int(round(total * pct / 100))
        rows.append({"Student_ID": s.Student_ID, "Semester": s.Semester,
                     "Total_Classes": total, "Classes_Attended": attended})
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 4. Marks (clean version first)
# ---------------------------------------------------------------------------
def build_marks(students, attendance):
    att_pct = attendance.set_index("Student_ID")
    att_pct = att_pct["Classes_Attended"] / att_pct["Total_Classes"] * 100

    rows = []
    exam_students = students.iloc[:N_STUDENTS - NO_EXAM_STUDENTS]   # DQ-08 excluded
    for s in exam_students.itertuples():
        # Base performance from ability plus a small attendance effect
        base = 0.62 + 0.12 * s.ability + 0.004 * (att_pct[s.Student_ID] - 82)
        for i, subject in enumerate(SUBJECTS[(s.Department, s.Semester)]):
            frac = base + rng.normal(0, 0.07)                  # subject-level noise
            internal = int(round(INTERNAL_MAX * np.clip(frac + rng.normal(0, 0.05), 0.2, 1)))
            external = int(round(EXTERNAL_MAX * np.clip(frac + rng.normal(0, 0.07), 0.1, 1)))
            rows.append({
                "Student_ID": s.Student_ID, "Student_Name": s.Student_Name,
                "Department": s.Department, "Semester": s.Semester,
                "Subject": subject,
                "Internal_Marks": float(internal), "External_Marks": float(external),
                "Maximum_Marks": MAXIMUM_MARKS,
                "Examination_Date": (EXAM_START + pd.Timedelta(days=2 * i)).date(),
            })
    return pd.DataFrame(rows)


# ---------------------------------------------------------------------------
# 5. Defect injection
# ---------------------------------------------------------------------------
def inject_defects(students, marks, attendance):
    protected = set()   # students reserved for one specific defect/test

    # DQ-07: identical marks -> two pairs of students with tied totals
    exam_ids = set(marks["Student_ID"])
    pairs_made = 0
    for _, grp in students[students["Student_ID"].isin(exam_ids)].groupby(["Department", "Semester"]):
        if pairs_made == 2 or len(grp) < 2:
            continue
        a, b = grp["Student_ID"].iloc[0], grp["Student_ID"].iloc[1]
        src = marks[marks["Student_ID"] == a].set_index("Subject")
        for idx in marks.index[marks["Student_ID"] == b]:
            subj = marks.at[idx, "Subject"]
            marks.at[idx, "Internal_Marks"] = src.at[subj, "Internal_Marks"]
            marks.at[idx, "External_Marks"] = src.at[subj, "External_Marks"]
        log_defect("DQ-07", f"{a}+{b}", "ALL", "Identical marks in every subject (tied rank)")
        protected.update([a, b])
        pairs_made += 1

    available = [sid for sid in sorted(exam_ids) if sid not in protected]

    # BOUNDARY: grade-boundary totals 90 / 50 / 49 for one student
    b_id = available.pop(0)
    protected.add(b_id)
    for idx, (inte, ext) in zip(marks.index[marks["Student_ID"] == b_id],
                                [(27, 63), (20, 30), (19, 30)]):
        marks.loc[idx, ["Internal_Marks", "External_Marks"]] = [float(inte), float(ext)]
        log_defect("BOUNDARY", b_id, marks.at[idx, "Subject"],
                   f"Total set to exactly {inte + ext}")

    # BOUNDARY: attendance exactly 75.00%
    a_id = available.pop(0)
    protected.add(a_id)
    i = attendance.index[attendance["Student_ID"] == a_id][0]
    attendance.at[i, "Classes_Attended"] = attendance.at[i, "Total_Classes"] * 3 // 4
    log_defect("BOUNDARY", a_id, None, "Attendance exactly 75.00%")

    pool = marks[~marks["Student_ID"].isin(protected)].index

    # DQ-01: missing marks (kept as NaN, never zero)
    missing_idx = rng.choice(pool, size=10, replace=False)
    for k, idx in enumerate(missing_idx):
        cols = [["Internal_Marks"], ["External_Marks"], ["Internal_Marks", "External_Marks"]][k % 3]
        marks.loc[idx, cols] = np.nan
        log_defect("DQ-01", marks.at[idx, "Student_ID"], marks.at[idx, "Subject"],
                   f"Missing {', '.join(cols)}")

    # DQ-04: invalid marks (negative or above the component maximum)
    invalid_pool = pool.difference(missing_idx)
    invalid_values = [("Internal_Marks", -4.0), ("Internal_Marks", 34.0),
                      ("External_Marks", 78.0), ("External_Marks", -10.0),
                      ("Internal_Marks", 45.0), ("External_Marks", 92.0)]
    for idx, (col, val) in zip(rng.choice(invalid_pool, size=6, replace=False), invalid_values):
        marks.at[idx, col] = val
        log_defect("DQ-04", marks.at[idx, "Student_ID"], marks.at[idx, "Subject"],
                   f"{col} = {val} (out of range)")

    # Total_Marks is computed as recorded by the source system (NaN if a part is NaN)
    marks["Total_Marks"] = marks["Internal_Marks"] + marks["External_Marks"]

    # DQ-02: exact duplicate rows
    dup_idx = rng.choice(marks.index, size=6, replace=False)
    for idx in dup_idx:
        log_defect("DQ-02", marks.at[idx, "Student_ID"], marks.at[idx, "Subject"],
                   "Exact duplicate marks row")
    marks = pd.concat([marks, marks.loc[dup_idx]], ignore_index=True)

    att_available = [sid for sid in available if sid in exam_ids]

    # DQ-05: invalid attendance (attended > total -> percentage > 100)
    for sid in att_available[:3]:
        i = attendance.index[attendance["Student_ID"] == sid][0]
        attendance.at[i, "Classes_Attended"] = attendance.at[i, "Total_Classes"] + int(rng.integers(3, 9))
        log_defect("DQ-05", sid, None, "Classes_Attended > Total_Classes")

    # DQ-03: missing attendance records
    for sid in att_available[3:8]:
        log_defect("DQ-03", sid, None, "No attendance record")
    attendance = attendance[~attendance["Student_ID"].isin(att_available[3:8])].copy()

    # Derived attendance columns, as recorded by the source system
    attendance["Classes_Absent"] = attendance["Total_Classes"] - attendance["Classes_Attended"]
    attendance["Attendance_Percentage"] = (
        attendance["Classes_Attended"] / attendance["Total_Classes"] * 100).round(2)

    # DQ-02 (attendance): exact duplicate attendance rows
    att_dup = attendance.sample(2, random_state=SEED)
    for sid in att_dup["Student_ID"]:
        log_defect("DQ-02", sid, None, "Exact duplicate attendance row")
    attendance = pd.concat([attendance, att_dup], ignore_index=True)

    # DQ-06: low attendance (occurs naturally; logged as ground truth)
    low = attendance.drop_duplicates()
    low = low[low["Attendance_Percentage"] < 75]
    for sid in low["Student_ID"]:
        log_defect("DQ-06", sid, None, "Attendance below 75%")

    # DQ-08: students with attendance but no exam record
    for sid in students["Student_ID"].iloc[N_STUDENTS - NO_EXAM_STUDENTS:]:
        log_defect("DQ-08", sid, None, "No examination record")

    return marks, attendance


# ---------------------------------------------------------------------------
# 6. Main
# ---------------------------------------------------------------------------
def main():
    students = build_students()
    attendance = build_attendance(students)
    marks = build_marks(students, attendance)
    marks, attendance = inject_defects(students, marks, attendance)

    # Shuffle rows so defects are not grouped together (as in real exports)
    marks = marks.sample(frac=1, random_state=SEED).reset_index(drop=True)
    attendance = attendance.sample(frac=1, random_state=SEED).reset_index(drop=True)

    marks = marks[["Student_ID", "Student_Name", "Department", "Semester", "Subject",
                   "Internal_Marks", "External_Marks", "Total_Marks",
                   "Maximum_Marks", "Examination_Date"]]
    attendance = attendance[["Student_ID", "Semester", "Total_Classes", "Classes_Attended",
                             "Classes_Absent", "Attendance_Percentage"]]

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    marks.to_csv(RAW_DIR / "student_marks.csv", index=False)
    attendance.to_csv(RAW_DIR / "student_attendance.csv", index=False)
    log = pd.DataFrame(defect_log)
    log.to_csv(LOG_PATH, index=False)

    print(f"student_marks.csv      : {len(marks)} rows, {marks['Student_ID'].nunique()} students")
    print(f"student_attendance.csv : {len(attendance)} rows, {attendance['Student_ID'].nunique()} students")
    print(f"injected_defects_log   : {len(log)} entries")
    print(log["Defect_ID"].value_counts().sort_index().to_string())


if __name__ == "__main__":
    main()
