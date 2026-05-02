"""
CCHI Claims Audit Portal — FastAPI Server
==========================================
Pipeline:
  1. Excel refinement  (ClaimsExcelProcessor)
  2. NPHIES validation (NPHIESValidator — Keycloak SSO)
  3. Visa validation   (IgemeValidator  — GlobeMed I-geme)
  4. DOA/DOD alignment — adjust dates vs visa validity window
  5. Output Excel generation
"""

import asyncio
import json
import os
import shutil
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional
from fastapi import FastAPI, File, UploadFile, BackgroundTasks, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv

load_dotenv()

# ─────────────────────────────────────────────
#  APP SETUP
# ─────────────────────────────────────────────

app = FastAPI(title="CCHI Claims Audit Portal", version="2.0.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

BASE_DIR    = Path(__file__).parent
UPLOADS_DIR = BASE_DIR / "uploads"
PORTAL_DIR  = BASE_DIR / "portal"
UPLOADS_DIR.mkdir(exist_ok=True)

app.mount("/portal", StaticFiles(directory=str(PORTAL_DIR)), name="portal")

JOBS: dict[str, dict] = {}


# ─────────────────────────────────────────────
#  SERVE PORTAL
# ─────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def serve_portal():
    index = PORTAL_DIR / "index.html"
    if not index.exists():
        raise HTTPException(404, "Portal not found")
    return FileResponse(str(index))


# ─────────────────────────────────────────────
#  UPLOAD
# ─────────────────────────────────────────────

@app.post("/api/upload")
async def upload_files(
    background_tasks: BackgroundTasks,
    hospital_excel: UploadFile = File(...),
    template_excel: UploadFile = File(...),
):
    job_id  = str(uuid.uuid4())[:8]
    job_dir = UPLOADS_DIR / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    hosp = job_dir / "hospital.xlsx"
    tmpl = job_dir / "template.xlsx"

    # Save uploaded files synchronously (no aiofiles needed)
    def _save(upload, dest):
        with open(dest, "wb") as f:
            shutil.copyfileobj(upload.file, f)

    loop = asyncio.get_event_loop()
    await loop.run_in_executor(None, _save, hospital_excel, hosp)
    await loop.run_in_executor(None, _save, template_excel, tmpl)

    JOBS[job_id] = {
        "status": "queued",
        "events": [],
        "results": [],
        "output_path": None,
        "error": None,
        "created_at": datetime.now().isoformat(),
    }

    background_tasks.add_task(run_pipeline, job_id, hosp, tmpl)
    return {"job_id": job_id, "message": "Pipeline started"}


# ─────────────────────────────────────────────
#  SSE STREAM
# ─────────────────────────────────────────────

@app.get("/api/status/{job_id}")
async def stream_status(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")

    async def gen():
        sent = 0
        while True:
            job    = JOBS.get(job_id, {})
            events = job.get("events", [])
            while sent < len(events):
                yield f"data: {json.dumps(events[sent])}\n\n"
                sent += 1
            if job.get("status") in ("done", "error"):
                yield f"data: {json.dumps({'type':'done','status':job['status'],'error':job.get('error')})}\n\n"
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ─────────────────────────────────────────────
#  RESULTS & DOWNLOAD
# ─────────────────────────────────────────────

@app.get("/api/results/{job_id}")
async def get_results(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")
    j = JOBS[job_id]
    return {"job_id": job_id, "status": j["status"], "results": j["results"], "error": j.get("error")}


@app.get("/api/download/{job_id}")
async def download(job_id: str):
    if job_id not in JOBS:
        raise HTTPException(404, "Job not found")
    path = JOBS[job_id].get("output_path")
    if not path or not Path(path).exists():
        raise HTTPException(404, "Output not ready")
    return FileResponse(path, filename=f"audit_result_{job_id}.xlsx",
                        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


# ─────────────────────────────────────────────
#  PIPELINE ORCHESTRATOR
# ─────────────────────────────────────────────

async def run_pipeline(job_id: str, hospital_path: Path, template_path: Path):
    job = JOBS[job_id]

    def emit(t: str, msg: str, data: dict = None):
        job["events"].append({
            "type": t, "message": msg,
            "data": data or {},
            "ts": datetime.now().strftime("%H:%M:%S"),
        })

    try:
        job["status"] = "running"

        # ─── STEP 1: Excel Refinement ────────────────────────────────
        emit("step_start", "📊 Step 1/3: Refining & aligning Excel data…", {"step": 1})
        claims = await asyncio.get_event_loop().run_in_executor(
            None, refine_excel, str(hospital_path), str(template_path)
        )
        if not claims:
            raise ValueError("No claims found — check column headers in Excel")
        emit("step_done", f"✅ {len(claims)} claims extracted and aligned", {"step": 1, "count": len(claims)})

        # ─── STEP 2: NPHIES Portal Validation ───────────────────────
        emit("step_start", "🌐 Step 2/3: Validating on NPHIES portal (portal.nphies.sa)…", {"step": 2})
        from nphies_validator import NPHIESValidator
        nphies_v = NPHIESValidator()
        nphies_results = {}

        try:
            await nphies_v.launch()
            await nphies_v.login()
            emit("info", f"🔗 NPHIES session active — checking {len(claims)} claims")

            for i, claim in enumerate(claims):
                cid    = claim["claim_id"]
                result = await nphies_v.validate_claim(cid)
                nphies_results[cid] = result
                icon = "🟢" if result.get("status") == "FOUND" else "🔴"
                emit("progress", f"  [{i+1}/{len(claims)}] {cid} → {icon} {result.get('status', '?')}", {
                    "claim_id": cid, "nphies": result,
                })
        except ValueError as e:
            emit("warning", f"⚠️ NPHIES: {str(e)[:120]} — marking PORTAL_UNAVAILABLE")
            for c in claims:
                nphies_results[c["claim_id"]] = {"status": "PORTAL_UNAVAILABLE"}
        except Exception as e:
            emit("warning", f"⚠️ NPHIES error: {str(e)[:120]}")
            for c in claims:
                nphies_results[c["claim_id"]] = {"status": "PORTAL_UNAVAILABLE"}
        finally:
            await nphies_v.close()

        emit("step_done", "✅ NPHIES validation complete", {"step": 2})

        # ─── STEP 3: I-geme Visa Validation + DOA/DOD Alignment ─────
        emit("step_start", "🪪 Step 3/3: Validating visa via I-geme (GlobeMed)…", {"step": 3})
        from igeme_validator import IgemeValidator, _mock_result
        igeme_v = IgemeValidator()
        visa_results = {}

        try:
            await igeme_v.launch()
            await igeme_v.login()
            emit("info", f"🔗 I-geme session active — checking {len(claims)} Iqama numbers")

            for i, claim in enumerate(claims):
                cid   = claim["claim_id"]
                iqama = claim.get("patient_iqama", "") or claim.get("patient_id", "")
                result = await igeme_v.validate_patient(iqama)
                visa_results[cid] = result
                icon = "✅" if result.get("valid") else "❌"
                emit("progress",
                     f"  [{i+1}/{len(claims)}] {cid} | Iqama {iqama[:4]}*** → "
                     f"{icon} {result.get('status', '?')} | "
                     f"Visa: {result.get('start_date', '?')} → {result.get('expiry_date', '?')}",
                     {"claim_id": cid, "visa": result})
        except ValueError as e:
            emit("warning", f"⚠️ I-geme: {str(e)[:120]} — using mock validator")
            for c in claims:
                cid   = c["claim_id"]
                iqama = c.get("patient_iqama", "") or c.get("patient_id", "")
                visa_results[cid] = _mock_result(iqama, source="MOCK_FALLBACK")
        except Exception as e:
            emit("warning", f"⚠️ I-geme error: {str(e)[:120]} — using mock")
            for c in claims:
                cid   = c["claim_id"]
                iqama = c.get("patient_iqama", "") or c.get("patient_id", "")
                visa_results[cid] = _mock_result(iqama, source="MOCK_FALLBACK")
        finally:
            await igeme_v.close()

        emit("step_done", "✅ Visa validation complete", {"step": 3})

        # ─── STEP 4: Approval Team Validation (Invalidate/Re-validate) ─
        emit("step_start", "✅ Step 4/4: Approval team validation — discharge window check…", {"step": 4})
        from approval_validator import run_approval_validation
        
        # Check claims for invalidation (discharge date + ICD-10 empty)
        claims_needing_validation = []
        for claim in claims:
            discharge_date = claim.get("dod") or claim.get("discharge_date")
            icd10_codes = claim.get("diagnosis_codes") or []
            
            if (not discharge_date or str(discharge_date).strip() == "") and \
               (not icd10_codes or len(icd10_codes) == 0):
                claims_needing_validation.append(claim)
                emit("warning", f"  ⚠️ {claim['claim_id']}: Discharge date + ICD-10 empty — needs approval validation")
        
        if claims_needing_validation:
            emit("info", f"📋 Found {len(claims_needing_validation)} claims needing approval re-validation")
            
            # Run approval validation workflow
            try:
                validated_claims = await run_approval_validation(claims_needing_validation)
                
                # Merge validation results back into claims
                for validated in validated_claims:
                    cid = validated["claim_id"]
                    for claim in claims:
                        if claim["claim_id"] == cid:
                            claim["approval_validation"] = validated.get("approval_validation")
                            claim["approval_flags"] = validated.get("approval_flags", [])
                            break
                
                success_count = sum(1 for c in validated_claims if c.get("approval_validation", {}).get("success"))
                emit("info", f"  ✅ {success_count}/{len(validated_claims)} claims re-validated successfully")
                
            except Exception as e:
                emit("warning", f"⚠️ Approval validation error: {str(e)[:120]} — continuing with original validation")
        else:
            emit("info", "  ✓ No claims need approval re-validation")
        
        emit("step_done", "✅ Approval team validation complete", {"step": 4})

        # ─── MERGE + DOA/DOD ALIGNMENT ──────────────────────────────
        emit("info", "📅 Aligning DOA/DOD dates against visa validity window…")
        results = build_final_results(claims, nphies_results, visa_results)

        adj_count = sum(1 for r in results if r.get("doa_adjusted"))
        dod_flag  = sum(1 for r in results if r.get("dod_flag"))
        if adj_count:
            emit("info", f"  ⚠️ {adj_count} claim(s) DOA adjusted to match visa start date")
        if dod_flag:
            emit("info", f"  ⚠️ {dod_flag} claim(s) DOD is after visa expiry — flagged")

        # ─── OUTPUT EXCEL ────────────────────────────────────────────
        emit("info", "📝 Writing filled output Excel…")
        out_path = str(hospital_path.parent / "audit_result.xlsx")
        write_output_excel(results, out_path)

        job["output_path"] = out_path
        job["results"]     = results
        job["status"]      = "done"

        approved = sum(1 for r in results if r.get("final_decision") == "APPROVED")
        rejected = sum(1 for r in results if r.get("final_decision") == "REJECTED")
        pending  = sum(1 for r in results if r.get("final_decision") == "PENDING")

        emit("done",
             f"🎉 Audit complete — {len(results)} claims | ✅ {approved} approved | ❌ {rejected} rejected | ⏳ {pending} pending",
             {"total": len(results), "approved": approved, "rejected": rejected, "pending": pending})

    except Exception as e:
        job["status"] = "error"
        job["error"]  = str(e)
        emit("error", f"❌ Pipeline failed: {e}")


# ─────────────────────────────────────────────
#  STEP 1: EXCEL REFINEMENT
# ─────────────────────────────────────────────

def refine_excel(hospital_path: str, template_path: str) -> list[dict]:
    from excel_processor import ClaimsExcelProcessor

    proc = ClaimsExcelProcessor(hospital_path)
    if not proc.load():
        raise ValueError(f"Cannot load Excel: {hospital_path}")

    proc.detect_columns()
    rows = proc.extract_data()

    claims = []
    for i, row in enumerate(rows):
        # Encounter start = DOA, Encounter end = DOD
        enc_start = row.get("Encounter Period Start") or row.get("service_start") or ""
        enc_end   = row.get("Encounter Period End")   or row.get("service_end")   or ""

        claims.append({
            "claim_id":      str(row.get("Procedure Number") or f"CLM-{i+1:04d}"),
            "provider_name": str(row.get("Provider Name") or ""),
            "org_number":    str(row.get("Organization Number") or ""),
            "patient_iqama": str(row.get("Patient ID") or row.get("patient_id") or ""),
            "patient_id":    str(row.get("Diagnosis Code") or ""),
            "doa_original":  str(enc_start),   # Date of Admission (raw from Excel)
            "dod_original":  str(enc_end),     # Date of Discharge (raw from Excel)
            "doa":           str(enc_start),   # may be adjusted later
            "dod":           str(enc_end),
            "item_code":     str(row.get("Item Code") or ""),
            "item_type":     str(row.get("Item Type") or ""),
            "diagnosis":     str(row.get("Diagnosis Code") or ""),
            "quantity":      row.get("Quantity") or 1,
            "unit_price":    row.get("Unit Price") or 0.0,
            "total_amount":  row.get("Total Amount") or 0.0,
            "service_cat":   str(row.get("Service Category") or ""),
        })

    return claims


# ─────────────────────────────────────────────
#  DOA/DOD ALIGNMENT LOGIC
# ─────────────────────────────────────────────

def _parse_date(s: str) -> Optional[datetime]:
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%m/%d/%Y", "%d-%m-%Y"):
        try:
            return datetime.strptime(str(s).strip(), fmt)
        except Exception:
            continue
    return None


def _fmt_date(dt: Optional[datetime]) -> str:
    return dt.strftime("%d/%m/%Y") if dt else ""


def align_dates(claim: dict, visa: dict) -> dict:
    """
    Compare claim DOA/DOD against visa validity window.
    Returns alignment flags and possibly adjusted DOA.

    Rules:
      1. visa_start > DOA  → DOA_BEFORE_VISA: adjust DOA = visa_start_date
      2. visa_expiry < DOD → DOD_AFTER_VISA:  flag (cannot extend visa)
    """
    doa_dt        = _parse_date(claim.get("doa", ""))
    dod_dt        = _parse_date(claim.get("dod", ""))
    visa_start_dt = visa.get("visa_start_dt")
    visa_expiry_dt= visa.get("visa_expiry_dt")

    doa_adjusted  = False
    dod_flag      = False
    doa_flag_note = ""
    dod_flag_note = ""
    adjusted_doa  = claim.get("doa", "")

    # Rule 1: DOA is before visa start → inadmissible, adjust DOA to visa start
    if doa_dt and visa_start_dt and doa_dt < visa_start_dt:
        adjusted_doa = _fmt_date(visa_start_dt)
        doa_adjusted = True
        doa_flag_note = (
            f"DOA {_fmt_date(doa_dt)} is before visa start {_fmt_date(visa_start_dt)}. "
            f"Adjusted → {adjusted_doa}"
        )

    # Rule 2: DOD is after visa expiry → flag
    if dod_dt and visa_expiry_dt and dod_dt > visa_expiry_dt:
        dod_flag      = True
        dod_flag_note = (
            f"DOD {_fmt_date(dod_dt)} is after visa expiry {_fmt_date(visa_expiry_dt)}"
        )

    return {
        "doa":          adjusted_doa,
        "dod":          claim.get("dod", ""),
        "doa_adjusted": doa_adjusted,
        "dod_flag":     dod_flag,
        "doa_note":     doa_flag_note,
        "dod_note":     dod_flag_note,
    }


# ─────────────────────────────────────────────
#  MERGE RESULTS
# ─────────────────────────────────────────────

def build_final_results(claims, nphies_results, visa_results) -> list[dict]:
    results = []
    for claim in claims:
        cid    = claim["claim_id"]
        nphies = nphies_results.get(cid, {})
        visa   = visa_results.get(cid, {})
        
        # Approval validation flags (from approval_validator)
        approval_validation = claim.get("approval_validation", {})
        approval_flags = claim.get("approval_flags", [])
        
        # Check if claim was invalidated and needs re-validation
        needs_invalidation = claim.get("needs_invalidation", False)
        approval_success = approval_validation.get("success", False) if approval_validation else False

        # Date alignment
        date_info = align_dates(claim, visa)

        # Final decision — approval validation takes priority
        if nphies.get("status") == "PORTAL_UNAVAILABLE":
            final = "PENDING"
            rej   = "—"
        elif needs_invalidation and not approval_success:
            # Claim was invalidated but re-validation failed
            final = "REJECTED"
            rej   = "RJ-APR-01"  # Approval validation failed
        elif needs_invalidation and approval_success:
            # Claim was invalidated but successfully re-validated
            final = "APPROVED"
            rej   = "—"
        elif not visa.get("valid", True):
            final = "REJECTED"
            rej   = "RJ-VISA-01"
        elif date_info["doa_adjusted"]:
            final = "PENDING"
            rej   = "RJ-DATE-01"
        elif date_info["dod_flag"]:
            final = "PENDING"
            rej   = "RJ-DATE-02"
        elif nphies.get("coverage_active") is False:
            final = "REJECTED"
            rej   = "RJ-MN-01"
        elif nphies.get("status") == "FOUND":
            final = "APPROVED"
            rej   = "—"
        else:
            final = "PENDING"
            rej   = "—"

        results.append({
            **claim,
            # DOA/DOD (aligned)
            "doa":              date_info["doa"],
            "dod":              date_info["dod"],
            "doa_original":     claim.get("doa_original", ""),
            "doa_adjusted":     date_info["doa_adjusted"],
            "doa_note":         date_info["doa_note"],
            "dod_flag":         date_info["dod_flag"],
            "dod_note":         date_info["dod_note"],
            # Approval validation
            "needs_invalidation": needs_invalidation,
            "approval_success":   approval_success,
            "approval_flags":     approval_flags,
            # NPHIES
            "nphies_status":    nphies.get("status", "UNKNOWN"),
            "nphies_approval":  nphies.get("approval_number", ""),
            "coverage_active":  nphies.get("coverage_active"),
            "coverage_start":   nphies.get("coverage_start", ""),
            "coverage_end":     nphies.get("coverage_end", ""),
            # Visa
            "visa_status":      visa.get("status", "UNKNOWN"),
            "visa_valid":       visa.get("valid", False),
            "visa_start":       visa.get("start_date", ""),
            "visa_expiry":      visa.get("expiry_date", ""),
            "visa_source":      visa.get("source", ""),
            # Decision
            "final_decision":   final,
            "rejection_code":   rej,
        })

    return results


# ─────────────────────────────────────────────
#  OUTPUT EXCEL WRITER
# ─────────────────────────────────────────────

def write_output_excel(results: list[dict], output_path: str):
    import openpyxl
    from openpyxl.styles import Font, PatternFill, Alignment, Border, Side

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Audit Results"
    ws.sheet_view.rightToLeft = True   # RTL for Arabic auditors

    HEADERS = [
        ("رقم المطالبة",       "claim_id"),
        ("مقدم الخدمة",        "provider_name"),
        ("رقم الإقامة",        "patient_iqama"),
        ("DOA الأصلي",         "doa_original"),
        ("DOA المعدّل",        "doa"),
        ("DOD",                "dod"),
        ("تعديل DOA",          "doa_adjusted"),
        ("DOD بعد التأشيرة",   "dod_flag"),
        ("ملاحظات التاريخ",   "doa_note"),
        ("حالة نافس",          "nphies_status"),
        ("رقم الموافقة",       "nphies_approval"),
        ("التغطية سارية",      "coverage_active"),
        ("بداية التأشيرة",     "visa_start"),
        ("انتهاء التأشيرة",    "visa_expiry"),
        ("حالة الإقامة",       "visa_status"),
        ("المصدر",             "visa_source"),
        ("المبلغ (SAR)",       "total_amount"),
        ("فئة الخدمة",         "service_cat"),
        ("احتاج إبطال",        "needs_invalidation"),
        ("نجاح الموافقة",      "approval_success"),
        ("القرار النهائي",     "final_decision"),
        ("كود الرفض",          "rejection_code"),
    ]

    # Styles
    hdr_fill   = PatternFill("solid", fgColor="0D2137")
    hdr_font   = Font(bold=True, color="00D4AA", size=10, name="Calibri")
    center     = Alignment(horizontal="center", vertical="center", wrap_text=True)
    thin_side  = Side(border_style="thin", color="1A2D40")
    thin       = Border(left=thin_side, right=thin_side, bottom=thin_side, top=thin_side)

    fill_ok    = PatternFill("solid", fgColor="0C3320")
    fill_rej   = PatternFill("solid", fgColor="3B0D0D")
    fill_pend  = PatternFill("solid", fgColor="3B2C00")
    fill_adj   = PatternFill("solid", fgColor="3B2000")  # orange — DOA was adjusted
    fill_dod   = PatternFill("solid", fgColor="2D0A3B")  # purple — DOD after visa

    # Header row
    for col, (label, _) in enumerate(HEADERS, 1):
        cell = ws.cell(row=1, column=col, value=label)
        cell.fill      = hdr_fill
        cell.font      = hdr_font
        cell.alignment = center
        cell.border    = thin

    ws.row_dimensions[1].height = 28

    # Data rows
    for row_i, r in enumerate(results, 2):
        decision     = r.get("final_decision", "")
        doa_adjusted = r.get("doa_adjusted", False)
        dod_flag     = r.get("dod_flag", False)
        needs_inv    = r.get("needs_invalidation", False)
        approval_ok  = r.get("approval_success", False)

        # Color priority: approval validation > date adjustments > decision
        row_fill = (fill_ok if needs_inv and approval_ok else       # Re-validated successfully (green)
                    fill_rej if needs_inv and not approval_ok else  # Needs approval but failed (red)
                    fill_adj if doa_adjusted else
                    fill_dod if dod_flag else
                    fill_ok  if decision == "APPROVED" else
                    fill_rej if decision == "REJECTED" else
                    fill_pend)

        for col, (_, key) in enumerate(HEADERS, 1):
            val  = r.get(key, "")
            if isinstance(val, bool):
                val = "✓" if val else "✗"
            elif isinstance(val, float):
                val = round(val, 2)
            cell = ws.cell(row=row_i, column=col, value=val)
            cell.alignment = center
            cell.border    = thin
            # Apply row color to decision columns only
            if key in ("final_decision", "rejection_code", "doa_adjusted", "dod_flag",
                       "doa", "doa_note"):
                cell.fill = row_fill

        ws.row_dimensions[row_i].height = 20

    # Column widths
    widths = {1:18, 2:20, 3:15, 4:13, 5:13, 6:13, 7:12, 8:14, 9:35,
              10:14, 11:16, 12:13, 13:14, 14:14, 15:12, 16:10, 17:14, 18:12, 19:14, 20:14}
    for col, w in widths.items():
        ws.column_dimensions[ws.cell(row=1, column=col).column_letter].width = w

    ws.freeze_panes = "A2"
    wb.save(output_path)


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=8000, reload=True)
