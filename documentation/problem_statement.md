# Problem Statement & System Architecture

## 1. Problem Statement

Academic institutions frequently maintain student examination scores and semester attendance logs in separate, unvalidated files or legacy spreadsheets. Because these sources lack shared validation rules and referential integrity:

- **At-risk students** (low attendance or failing grades) are identified too late for academic intervention.
- **Data defects**—such as missing marks silently treated as `0`, out-of-range scores, duplicate entries, and attendance percentages exceeding 100%—distort GPA, pass rates, and rankings.
- **Departmental comparisons** and correlation analysis between attendance and academic performance require manual, error-prone reconciliation.

## 2. Project Goal

Design and implement an end-to-end **Student Performance & Attendance Analytics Platform** that ingests synthetic marks and attendance records, enforces a single set of business rules across Python, Oracle Database (SQL + PL/SQL), and Power BI, and delivers verified, interactive insights for faculty and academic administrators.

## 3. Scope

### In Scope
1. Reproducible synthetic dataset generation (`>= 100` students, seed `42`) with 8 controlled data-quality defect types (`DQ-01` to `DQ-08`).
2. Python data profiling, validation, cleaning, merging, and exploratory visual analysis.
3. Normalized (3NF) Oracle relational schema with integrity constraints, indexes, analytical queries, and reporting views.
4. Idempotent PL/SQL grading engine (`PRC_CALCULATE_GRADES`, `FN_GET_GRADE`) driven by a `GRADE_CONFIG` table and logging to `DQ_LOG`.
5. Interactive Power BI Desktop dashboard built on a star schema with documented DAX measures.
6. Cross-layer verification matrix (`Manual vs. Python vs. Oracle vs. Power BI`) across `>= 20` test cases.
7. Technical documentation and public GitHub repository.

### Out of Scope
- Live web application, authentication, or user management
- Real student data (synthetic data only)
- Real-time or streaming ingestion

## 4. End-to-End Architecture

```mermaid
flowchart LR
    A["generate_dataset.py (Seed 42)"] --> B["dataset/raw/student_marks.csv"]
    A --> C["dataset/raw/student_attendance.csv"]
    B --> D["Python Cleaning & Profiling (data_cleaning.ipynb)"]
    C --> D
    D --> E["dataset/processed/cleaned_student_data.csv"]
    D --> F["python/data_quality_report.csv"]
    E --> G["Oracle Database (3NF Tables)"]
    F --> G
    G --> H["PL/SQL Engine (PRC_CALCULATE_GRADES & FN_GET_GRADE)"]
    H --> I["Oracle Analytical Views (Star Schema Shape)"]
    I --> J["Power BI Desktop (Star Schema & DAX Dashboard)"]
```

## 5. Single Source of Truth — Business Rules Summary

| Rule | Definition |
|---|---|
| `BR-01` | `Total_Marks = Internal_Marks + External_Marks` |
| `BR-02` | Internal: `0–30`, External: `0–70`, Maximum: `100` per subject |
| `BR-03` | `Subject_Percentage = ROUND((Total_Marks / Maximum_Marks) * 100, 2)` |
| `BR-04` | `Overall_Percentage = ROUND((SUM(valid Total_Marks) / SUM(corresponding Maximum_Marks)) * 100, 2)` |
| `BR-05` | Grade Scale (`GRADE_CONFIG`): `>=90 A+`, `>=80 A`, `>=70 B`, `>=60 C`, `>=50 D`, `<50 F` |
| `BR-06` | Subject Pass if Grade != `F`; Overall Pass if all subjects with valid marks are passed (see design decisions below) |
| `BR-07` | Missing Marks: preserve `NULL/NaN`, Grade = `INCOMPLETE`, exclude from averages |
| `BR-08` | Invalid Marks: out-of-range flagged, quarantined, Grade = `INVALID` |
| `BR-09` | `Attendance_Percentage = ROUND((Classes_Attended / Total_Classes) * 100, 2)` (grain: student × semester) |
| `BR-10` | `Attendance_Percentage < 75.00` -> `Low Attendance` (`75.00%` is compliant) |
| `BR-11` | `Classes_Attended > Total_Classes`, negative values, `Total_Classes <= 0`, or `% > 100` -> `INVALID`, excluded from attendance KPIs |
| `BR-12` | `DENSE_RANK()` on `Overall_Percentage` descending; only students with complete, valid marks are ranked |

## 6. Design Decisions & Resolved Ambiguities

1. **Partial Missing Marks (`BR-01` + `BR-07`)**: If *either* `Internal_Marks` or `External_Marks` is `NULL`, `Total_Marks` is kept `NULL` (never coerced to `0`) and the subject grade is `INCOMPLETE`.
2. **Overall Pass/Fail with Incomplete or Invalid Subjects (`BR-06` + `BR-12`)**: Subject status (`PASS`, `FAIL`, `INCOMPLETE`, `INVALID`) is tracked separately from overall student status (`PASS`, `FAIL`, `INCOMPLETE`, `INVALID`). A student with any `FAIL` is `FAIL`; a student with no `FAIL` but with `INCOMPLETE`/`INVALID` subjects is marked `INCOMPLETE`/`INVALID` (not promoted to `PASS`) and excluded from `DENSE_RANK()`.
3. **Attendance-Only Students (`DQ-08: NO_EXAM_RECORD`)**: Because `student_attendance.csv` contains only `Student_ID` and `Semester` (no `Student_Name` or `Department`), students with `NO_EXAM_RECORD` will be linked to student master metadata or explicitly tagged with `Department = 'UNASSIGNED'` / `Student_Name = 'Unknown'` during reconciliation so referential integrity in Oracle is preserved.
4. **Power BI ↔ Oracle Connectivity**: Power BI Desktop requires 64-bit Oracle Data Access Components (ODAC) to connect directly to Oracle Database. If ODAC cannot be installed on the workstation, the fallback within the fixed stack is exporting the Oracle reporting views (`04_views.sql`) to CSV for Power BI ingestion while keeping Oracle SQL as the source of truth.
