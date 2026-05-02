"""
=============================================================================
CLAIMS AUDIT AUTOMATION - NPHIES ONLY
=============================================================================
Requirements:
    pip install playwright openpyxl pandas
    playwright install chromium

Usage:
    python audit_automation.py --excel "path/to/file.xlsx"
    python audit_automation.py --excel "path/to/file.xlsx" --dry-run
    python audit_automation.py --excel "path/to/file.xlsx" --limit 3
=============================================================================
"""

import asyncio
import argparse
import os
import sys
import io
import shutil
from datetime import datetime
from pathlib import Path
from collections import OrderedDict

import pandas as pd
from openpyxl import load_workbook
from openpyxl.styles import PatternFill, Font, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from playwright.async_api import async_playwright

# Fix Windows console encoding
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# ─────────────────────────────────────────────
# CONFIGURATION
# ─────────────────────────────────────────────
NPHIES_CLAIM_URL = "https://viewer.nphies.sa/LightFHIR/tracking/claim"
TEMP_DOWNLOAD_DIR = Path("temp_downloads")

# Excel column positions (1-indexed)
COL = {
    "LOT":              1,   # A
    "PROVIDER":         3,   # C
    "BUNDLE_ID":        6,   # F
    "GUID":             8,   # H
    "MEDICAL_FILE":     9,   # I
    "NATIONALITY_ID":  10,   # J
    "ACTUAL_ADM_DATE": 11,   # K
    "ADM_DATE":        12,   # L
    "DISCH_DATE":      13,   # M
    "ITEM_DESC":       16,   # P
    "ITEM_CODE":       21,   # U
    "QTY_CLAIMED":     27,   # AA
    "QTY_APPROVED":    33,   # AG
    "NET_APPROVED":    34,   # AH
    "REASON_CODE":     37,   # AK
    "REASON_DESC":     38,   # AL
    "DOCTOR_REMARK":   39,   # AM
    "GMS_VISA":        41,   # AO
}

# Known NPHIES reason codes (from VLookup sheet)
REASON_CODES = {
    "3054": "Adjusted as per agreed tariff",
    "3210": "Service fees settled by insured member",
    "3225": "Exceeding financial limitation",
    "3576": "LOS billed more than approved by TPA",
    "3118": "Policy procedure not followed",
    "3074": "Submitted twice (duplicate)",
    "3090": "Missing documents",
    "3305": "Policy General Exclusion",
    "3123": "Prior Approval not secured",
    "3082": "Contradictory information",
    "3272": "Pre-operative tests included in package",
    "3571": "Not medically necessary",
    "3209": "Included in package deal",
    "3242": "Missing doctor/hospital stamp",
    "3184": "Item/procedure billed not done",
    "3051": "Covered under Room & Board",
    "3414": "Work-related accident exclusion",
    "3659": "Duplicate medication (same active ingredient)",
    "3105": "Discharge report incompatible with service",
    "3041": "No pathology result - zero bill",
}

# Styling
FILL_HEADER  = PatternFill("solid", fgColor="1F4E79")
FILL_CHANGED = PatternFill("solid", fgColor="FFEB9C")  # Yellow = modified
FILL_REJECTED = PatternFill("solid", fgColor="FFC7CE") # Red = rejected (qty=0)
FONT_HEADER  = Font(bold=True, color="FFFFFF", name="Arial", size=10)
FONT_BODY    = Font(name="Arial", size=9)
THIN = Side(style="thin", color="AAAAAA")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


# ─────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────

def p(text):
    """Print with UTF-8 safe output."""
    print(text)


def show_reason_codes():
    """Print available reason codes."""
    p("\n  Available Reason Codes:")
    p(f"  {'Code':<6}  Description")
    p(f"  {'----':<6}  -----------")
    for code, desc in REASON_CODES.items():
        p(f"  {code:<6}  {desc}")
    p("")


# ─────────────────────────────────────────────
# EXCEL PROCESSING
# ─────────────────────────────────────────────

def read_excel(path: str):
    """Read Excel, return (workbook, sheet, patients_dict).
    patients_dict: OrderedDict {nationality_id: [row indices (1-indexed)]}
    """
    wb = load_workbook(path)
    ws = wb.active

    patients = OrderedDict()
    for row in range(2, ws.max_row + 1):
        nat_id = str(ws.cell(row, COL["NATIONALITY_ID"]).value or "").strip()
        if not nat_id:
            continue
        if nat_id not in patients:
            patients[nat_id] = []
        patients[nat_id].append(row)

    return wb, ws, patients


def get_patient_guids(ws, rows: list) -> list:
    """Get unique GUIDs for a patient's rows (preserving order)."""
    guids = []
    seen = set()
    for row in rows:
        guid = str(ws.cell(row, COL["GUID"]).value or "").strip()
        if guid and guid not in seen:
            guids.append(guid)
            seen.add(guid)
    return guids


def print_patient_summary(ws, nat_id: str, rows: list, patient_num: int, total: int):
    """Print formatted patient claim table."""
    guids = get_patient_guids(ws, rows)
    adm   = ws.cell(rows[0], COL["ACTUAL_ADM_DATE"]).value
    disch = ws.cell(rows[0], COL["DISCH_DATE"]).value
    prov  = ws.cell(rows[0], COL["PROVIDER"]).value

    p(f"\n{'='*80}")
    p(f"  PATIENT {patient_num}/{total}")
    p(f"{'='*80}")
    p(f"  Nationality ID : {nat_id}")
    p(f"  Provider       : {prov}")
    p(f"  Admission Date : {adm}")
    p(f"  Discharge Date : {disch}")
    p(f"  GUIDs          : {', '.join(guids)}")
    p(f"  Total Items    : {len(rows)}")
    p(f"{'─'*80}")
    p(f"  {'#':>3}  {'Row':>4}  {'Item Code':<14}  {'Description':<40}  {'Qty Clm':>7}  {'Qty App':>7}  {'Reason':<6}")
    p(f"  {'─'*3}  {'─'*4}  {'─'*14}  {'─'*40}  {'─'*7}  {'─'*7}  {'─'*6}")

    for i, row in enumerate(rows, 1):
        code   = str(ws.cell(row, COL["ITEM_CODE"]).value or "")[:14]
        desc   = str(ws.cell(row, COL["ITEM_DESC"]).value or "")[:40]
        qty_c  = ws.cell(row, COL["QTY_CLAIMED"]).value or ""
        qty_a  = ws.cell(row, COL["QTY_APPROVED"]).value or ""
        reason = str(ws.cell(row, COL["REASON_CODE"]).value or "")[:6]
        p(f"  {i:>3}  {row:>4}  {code:<14}  {desc:<40}  {qty_c:>7}  {qty_a:>7}  {reason:<6}")

    p(f"{'─'*80}")


# ─────────────────────────────────────────────
# NPHIES BROWSER AUTOMATION
# ─────────────────────────────────────────────

async def wait_for_login(page):
    """Open NPHIES and wait for manual login + OTP."""
    p("\n[BROWSER] Opening NPHIES portal...")
    p("  >> Please log in manually (username + password + OTP)")
    p("  >> Script will continue automatically after login.\n")

    await page.goto(NPHIES_CLAIM_URL, wait_until="domcontentloaded", timeout=60000)

    # Wait until on NPHIES domain (not SSO)
    while True:
        url = page.url
        if "viewer.nphies.sa" in url and "sso.nphies.sa" not in url:
            await page.wait_for_timeout(2000)
            if "viewer.nphies.sa" in page.url:
                break
        await page.wait_for_timeout(1500)

    p("[BROWSER] Login detected! Continuing...\n")
    await page.wait_for_timeout(3000)


async def search_by_guid(page, guid: str) -> bool:
    """Search NPHIES claim tracking by GUID (Bundle ID)."""
    p(f"  [NPHIES] Searching GUID: {guid}")

    # Navigate to claim page if needed
    if "/tracking/claim" not in page.url:
        await page.goto(NPHIES_CLAIM_URL, wait_until="domcontentloaded", timeout=30000)
        await page.wait_for_timeout(3000)

    # Set date range = Last 6 months
    try:
        dr = await page.wait_for_selector('mat-select', timeout=4000)
        if dr:
            await dr.click()
            await page.wait_for_timeout(500)
            opt = await page.query_selector('mat-option:has-text("6")')
            if opt:
                await opt.click()
                await page.wait_for_timeout(500)
    except Exception:
        pass

    # Add Bundle ID specifier
    try:
        add_btn = await page.wait_for_selector(
            'button:has-text("Add"), button:has-text("Specifier"), button:has-text("+")',
            timeout=4000)
        if add_btn:
            await add_btn.click()
            await page.wait_for_timeout(1000)

        # Select Bundle ID type
        type_sel = await page.query_selector('mat-select:last-of-type')
        if type_sel:
            await type_sel.click()
            await page.wait_for_timeout(500)
            bundle_opt = await page.query_selector('mat-option:has-text("Bundle")')
            if bundle_opt:
                await bundle_opt.click()
                await page.wait_for_timeout(500)

        # Enter GUID value
        inp = await page.query_selector('input[type="text"]:last-of-type')
        if inp:
            await inp.fill(guid)
            await page.wait_for_timeout(300)
    except Exception as e:
        p(f"  [WARN] Specifier error: {e}")

    # Click Search
    try:
        search_btn = await page.wait_for_selector(
            'button:has-text("Search"), button[type="submit"]', timeout=4000)
        if search_btn:
            await search_btn.click()
            await page.wait_for_timeout(3000)
    except Exception:
        pass

    # Click first result row
    try:
        first_row = await page.wait_for_selector(
            'table tbody tr:first-child, mat-row:first-child, .mat-mdc-row:first-child',
            timeout=6000)
        if first_row:
            await first_row.click()
            await page.wait_for_timeout(2000)
            p("  [NPHIES] Claim details opened")
            return True
    except Exception as e:
        p(f"  [WARN] Could not open result: {e}")

    return False


async def download_attachments(page, nat_id: str, guid: str) -> Path:
    """Navigate to Supporting Info and download attachments."""
    dl_dir = TEMP_DOWNLOAD_DIR / nat_id
    dl_dir.mkdir(parents=True, exist_ok=True)

    try:
        # Show More Details
        for sel in ['button:has-text("Show More")', 'button:has-text("More Detail")',
                    'mat-expansion-panel-header']:
            try:
                btn = await page.wait_for_selector(sel, timeout=3000)
                if btn:
                    await btn.click()
                    await page.wait_for_timeout(1500)
                    break
            except Exception:
                continue

        # Supporting Info tab
        for sel in ['mat-tab-header :has-text("Supporting")', 'a:has-text("Supporting")',
                    'div[role="tab"]:has-text("Supporting")']:
            try:
                tab = await page.wait_for_selector(sel, timeout=3000)
                if tab:
                    await tab.click()
                    await page.wait_for_timeout(1500)
                    break
            except Exception:
                continue

        # Download all attachments
        links = await page.query_selector_all(
            'a[href*="attachment"], a[download], button:has-text("Download"), '
            'a:has-text("Download"), a[href*=".pdf"]')

        count = 0
        for i, link in enumerate(links):
            try:
                async with page.expect_download(timeout=15000) as dl_info:
                    await link.click()
                dl = await dl_info.value
                dest = dl_dir / (dl.suggested_filename or f"attachment_{i+1}.pdf")
                await dl.save_as(str(dest))
                p(f"  [DL] {dest.name}")
                count += 1
            except Exception as e:
                p(f"  [WARN] Download {i+1} failed: {e}")

        if count == 0:
            p("  [WARN] No attachments downloaded")

    except Exception as e:
        p(f"  [WARN] Attachment section error: {e}")

    return dl_dir


# ─────────────────────────────────────────────
# INTERACTIVE AUDIT (row-by-row)
# ─────────────────────────────────────────────

def audit_patient(ws, nat_id: str, rows: list) -> list:
    """Interactive row-by-row audit. Returns list of change dicts."""
    changes = []

    # 1. Admission date correction (applies to ALL rows for this patient)
    current_adm = ws.cell(rows[0], COL["ACTUAL_ADM_DATE"]).value
    p(f"\n  [DATE] Current Actual Admission Date: {current_adm}")
    new_adm = input("  New Admission Date (Enter=keep, or type new date YYYY-MM-DD): ").strip()

    if new_adm:
        for row in rows:
            old = ws.cell(row, COL["ACTUAL_ADM_DATE"]).value
            ws.cell(row, COL["ACTUAL_ADM_DATE"]).value = new_adm
            ws.cell(row, COL["ACTUAL_ADM_DATE"]).fill = FILL_CHANGED
            changes.append({"row": row, "field": "Actual_Admission_Date",
                            "old": str(old), "new": new_adm})
        p(f"  >> Date updated to: {new_adm} on all {len(rows)} rows")

    # 2. Row-by-row service adjustments
    p(f"\n  [ITEMS] Row-by-row adjustment (Enter=keep, 0=reject, number=new qty)")
    p(f"  Type 'codes' to see reason code list\n")

    for row in rows:
        code   = str(ws.cell(row, COL["ITEM_CODE"]).value or "")
        desc   = str(ws.cell(row, COL["ITEM_DESC"]).value or "")[:50]
        qty_a  = ws.cell(row, COL["QTY_APPROVED"]).value
        net_a  = ws.cell(row, COL["NET_APPROVED"]).value
        r_code = str(ws.cell(row, COL["REASON_CODE"]).value or "")

        p(f"  Row {row}: [{code}] {desc}")
        p(f"    Qty Approved: {qty_a}  |  Net: {net_a}  |  Current Reason: {r_code}")

        new_qty = input(f"    New Qty (Enter=keep {qty_a}): ").strip()
        if new_qty == "codes":
            show_reason_codes()
            new_qty = input(f"    New Qty (Enter=keep {qty_a}): ").strip()

        if new_qty != "":
            try:
                new_qty_val = float(new_qty)
                old_qty = qty_a
                ws.cell(row, COL["QTY_APPROVED"]).value = new_qty_val
                ws.cell(row, COL["QTY_APPROVED"]).fill = FILL_REJECTED if new_qty_val == 0 else FILL_CHANGED
                changes.append({"row": row, "field": "Qty_Approved",
                                "old": str(old_qty), "new": str(new_qty_val)})

                # Reason code
                reason_input = input(f"    Reason Code (Enter=keep '{r_code}', or type code): ").strip()
                if reason_input == "codes":
                    show_reason_codes()
                    reason_input = input(f"    Reason Code: ").strip()
                if reason_input:
                    desc_lookup = REASON_CODES.get(reason_input, "")
                    old_rc = r_code
                    ws.cell(row, COL["REASON_CODE"]).value = reason_input
                    ws.cell(row, COL["REASON_DESC"]).value = desc_lookup
                    changes.append({"row": row, "field": "Reason_Code",
                                    "old": old_rc, "new": reason_input})
                    if desc_lookup:
                        p(f"    >> {reason_input}: {desc_lookup}")
            except ValueError:
                p(f"    Invalid number, keeping {qty_a}")
        p("")

    return changes


# ─────────────────────────────────────────────
# EXCEL OUTPUT
# ─────────────────────────────────────────────

def save_output(wb, original_path: str, all_changes: list) -> str:
    """Save audited workbook with summary sheet."""
    output_name = "AUDITED_" + Path(original_path).name
    output_path = str(Path(original_path).parent / output_name)

    ws = wb.active

    # Add backup columns for originals (if not already there)
    last_col = ws.max_column
    backup_headers = {
        "Orig_Actual_Adm_Date": False,
        "Orig_Qty_Approved": False,
        "Orig_Reason_Code": False,
    }
    for col in range(1, last_col + 1):
        h = str(ws.cell(1, col).value or "")
        if h in backup_headers:
            backup_headers[h] = True

    # Write backup header columns
    next_col = last_col + 1
    backup_col_map = {}
    for hdr, exists in backup_headers.items():
        if not exists:
            ws.cell(1, next_col).value = hdr
            ws.cell(1, next_col).fill = FILL_HEADER
            ws.cell(1, next_col).font = FONT_HEADER
            backup_col_map[hdr] = next_col
            next_col += 1

    # Audit Summary sheet
    if "Audit_Summary" in wb.sheetnames:
        del wb["Audit_Summary"]
    summ = wb.create_sheet("Audit_Summary")

    date_changes = [c for c in all_changes if c["field"] == "Actual_Admission_Date"]
    qty_changes  = [c for c in all_changes if c["field"] == "Qty_Approved"]
    rc_changes   = [c for c in all_changes if c["field"] == "Reason_Code"]

    rows_data = [
        ["AUDIT SUMMARY", ""],
        ["Generated", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Source File", Path(original_path).name],
        ["", ""],
        ["Total Changes", len(all_changes)],
        ["Date Corrections", len(date_changes)],
        ["Qty Adjustments", len(qty_changes)],
        ["Reason Codes Added", len(rc_changes)],
        ["", ""],
        ["CHANGE LOG", "", "", ""],
        ["Row", "Field", "Old Value", "New Value"],
    ]
    for c in all_changes:
        rows_data.append([c["row"], c["field"], c["old"], c["new"]])

    for rd in rows_data:
        summ.append(rd)

    for col_l in ["A", "B", "C", "D"]:
        summ.column_dimensions[col_l].width = 32

    wb.save(output_path)
    p(f"\n>> Saved: {output_path}")
    return output_path


# ─────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────

async def run_audit(excel_path: str, dry_run: bool = False, limit: int = 0):
    # Step 1: Read Excel
    p("\n[EXCEL] Reading file...")
    wb, ws, patients = read_excel(excel_path)
    total = len(patients)
    p(f"  Rows: {ws.max_row - 1}")
    p(f"  Patients (Nationality IDs): {total}")

    if limit > 0:
        keys = list(patients.keys())[:limit]
        patients = OrderedDict((k, patients[k]) for k in keys)
        p(f"  Limited to: {limit} patients")

    # Step 2: Browser login
    browser = page = pw_inst = None
    if not dry_run:
        pw_inst = await async_playwright().start()
        browser = await pw_inst.chromium.launch(headless=False, slow_mo=300)
        context = await browser.new_context(accept_downloads=True)
        page = await context.new_page()
        await wait_for_login(page)
    else:
        p("\n[DRY RUN] Skipping browser")

    # Step 3: Process each patient
    all_changes = []
    processed = 0

    for nat_id, rows in patients.items():
        processed += 1
        guids = get_patient_guids(ws, rows)

        # Show summary table
        print_patient_summary(ws, nat_id, rows, processed, len(patients))

        # NPHIES search + download
        if not dry_run and page:
            for guid in guids:
                found = await search_by_guid(page, guid)
                if found:
                    dl_dir = await download_attachments(page, nat_id, guid)
                    p(f"  [INFO] Docs saved to: {dl_dir}")
            p("\n  Review downloaded documents, then enter adjustments below.")

        # Interactive audit
        changes = audit_patient(ws, nat_id, rows)
        all_changes.extend(changes)

        status = f"{len(changes)} changes" if changes else "no changes"
        p(f"\n  >> Patient {nat_id} done — {status}")

        if processed < len(patients):
            cont = input(f"\n  Press Enter for next patient or 'q' to stop: ").strip().lower()
            if cont == 'q':
                p("  Stopping early.")
                break

    # Step 4: Save output
    p(f"\n[EXCEL] Writing output ({len(all_changes)} total changes)...")
    output_path = save_output(wb, excel_path, all_changes)

    # Step 5: Cleanup
    if browser:
        await browser.close()
    if pw_inst:
        await pw_inst.stop()

    if TEMP_DOWNLOAD_DIR.exists() and not dry_run:
        cleanup = input("\n  Delete downloaded temp files? (y/n): ").strip().lower()
        if cleanup == 'y':
            shutil.rmtree(TEMP_DOWNLOAD_DIR)
            p("  Temp files deleted.")

    # Final report
    p(f"\n{'='*60}")
    p(f"  AUDIT COMPLETE")
    p(f"  Patients processed : {processed}")
    p(f"  Total changes      : {len(all_changes)}")
    p(f"  Output file        : {output_path}")
    p(f"{'='*60}\n")


# ─────────────────────────────────────────────
# ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="NPHIES Claims Audit Automation")
    parser.add_argument("--excel", required=True, help="Path to Excel claims file")
    parser.add_argument("--dry-run", action="store_true", help="No browser, Excel only")
    parser.add_argument("--limit",   type=int, default=0, help="Process only first N patients")
    args = parser.parse_args()

    if not os.path.exists(args.excel):
        p(f"[ERROR] File not found: {args.excel}")
        sys.exit(1)

    p("=" * 60)
    p("  CLAIMS AUDIT AUTOMATION - NPHIES")
    p("=" * 60)

    asyncio.run(run_audit(args.excel, dry_run=args.dry_run, limit=args.limit))
