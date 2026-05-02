"""
Main Workflow Orchestrator - NAPHIES Claims Audit
===================================================
Integrates all 5 steps:
1. Check NAPHIES Attachments
2. Verify Admission/Discharge Dates with File # on NAPHIES
3. Fill Data on Excel Sheet
4. Validate Medical Justification for Services
5. IGEME Validation for Admission Date Only

NO Excel preparation, NO Excel validation - just fill and audit.
"""

import asyncio
import json
import os
from datetime import datetime
from typing import List, Dict, Optional

from nphies_validator import NPHIESValidator
from igeme_validator import IgemeValidator
from excel_filler import ExcelFiller, fill_excel
from medical_justification_validator import MedicalJustificationValidator, validate_medical_justification


class ClaimsAuditOrchestrator:
    """
    Main orchestrator for NAPHIES claims audit workflow.
    Coordinates all 5 validation steps.
    """

    def __init__(self, excel_template_path: str, excel_output_path: str = None):
        self.excel_template = excel_template_path
        self.excel_output = excel_output_path
        self.nphies_validator = NPHIESValidator()
        self.igeme_validator = IgemeValidator()
        self.medical_validator = MedicalJustificationValidator()
        self.results: List[Dict] = []

    async def initialize(self):
        """Launch all validators."""
        print("[INIT] Launching validators...")
        await self.nphies_validator.launch()
        await self.nphies_validator.login()
        print("  ✓ NAPHIES validator ready")

        await self.igeme_validator.launch()
        await self.igeme_validator.login()
        print("  ✓ IGEME validator ready")

    async def process_claim(self, claim: Dict) -> Dict:
        """
        Process a single claim through all 5 steps.
        
        Args:
            claim: Dict containing:
                - claim_id: Claim number
                - file_number: Expected file number (optional)
                - patient_iqama: Patient Iqama number
                - expected_admission_date: Expected admission date (optional)
                - diagnosis_codes: List of ICD-10 codes
                - services: List of services provided
                - documentation: List of available documentation
                - service_category: Category (IP, OP, ER, etc.)
                - clinical_notes: Clinical notes
        
        Returns:
            Dict with complete audit results
        """
        claim_id = claim.get("claim_id", "UNKNOWN")
        print(f"\n{'='*60}")
        print(f"[CLAIM] Processing: {claim_id}")
        print(f"{'='*60}")

        result = {
            "claim_id": claim_id,
            "step_1_nphies_attachments": None,
            "step_2_nphies_dates_file": None,
            "step_3_excel_filled": None,
            "step_4_medical_justification": None,
            "step_5_igeme_admission": None,
            "final_status": "PENDING",
            "processed_at": datetime.now().isoformat()
        }

        # ── STEP 1: Check NAPHIES Attachments ──
        print("\n[STEP 1/5] Checking NAPHIES attachments...")
        try:
            attachments_result = await self.nphies_validator.check_attachments(claim_id)
            result["step_1_nphies_attachments"] = attachments_result
            print(f"  ✓ Attachments: {attachments_result.get('status', 'UNKNOWN')}")
        except Exception as e:
            result["step_1_nphies_attachments"] = {"status": "ERROR", "error": str(e)}
            print(f"  ✗ Error: {e}")

        # ── STEP 2: Verify Admission/Discharge Dates with File # ──
        print("\n[STEP 2/5] Verifying admission/discharge dates with file #...")
        try:
            file_number = claim.get("file_number")
            dates_result = await self.nphies_validator.check_admission_discharge_with_file(
                claim_id, file_number
            )
            result["step_2_nphies_dates_file"] = dates_result
            print(f"  ✓ File #: {dates_result.get('file_number', 'N/A')}")
            print(f"  ✓ Admission: {dates_result.get('admission_date', 'N/A')}")
            print(f"  ✓ Discharge: {dates_result.get('discharge_date', 'N/A')}")
        except Exception as e:
            result["step_2_nphies_dates_file"] = {"status": "ERROR", "error": str(e)}
            print(f"  ✗ Error: {e}")

        # ── STEP 5: IGEME Admission Date Validation ──
        print("\n[STEP 5/5] Validating admission date on IGEME...")
        try:
            patient_iqama = claim.get("patient_iqama")
            expected_admission = claim.get("expected_admission_date")
            
            if patient_iqama:
                igeme_result = await self.igeme_validator.validate_admission_date(
                    patient_iqama, expected_admission
                )
                result["step_5_igeme_admission"] = igeme_result
                print(f"  ✓ IGEME Admission: {igeme_result.get('admission_date', 'N/A')}")
                if igeme_result.get("matches_expected") is not None:
                    match_text = "MATCH" if igeme_result["matches_expected"] else "MISMATCH"
                    print(f"  ✓ Match Status: {match_text}")
            else:
                result["step_5_igeme_admission"] = {
                    "status": "SKIPPED",
                    "reason": "No patient Iqama provided"
                }
                print("  ⊘ Skipped (no Iqama)")
        except Exception as e:
            result["step_5_igeme_admission"] = {"status": "ERROR", "error": str(e)}
            print(f"  ✗ Error: {e}")

        # ── STEP 4: Validate Medical Justification ──
        print("\n[STEP 4/5] Validating medical justification...")
        try:
            medical_result = self.medical_validator.validate_justification(claim)
            result["step_4_medical_justification"] = medical_result
            print(f"  ✓ Status: {medical_result.get('status', 'UNKNOWN')}")
            print(f"  ✓ Notes: {medical_result.get('notes', '')}")
        except Exception as e:
            result["step_4_medical_justification"] = {"status": "ERROR", "error": str(e)}
            print(f"  ✗ Error: {e}")

        # ── Determine Final Status ──
        result["final_status"] = self._determine_final_status(result)
        print(f"\n[FINAL] Status: {result['final_status']}")

        return result

    def _determine_final_status(self, result: Dict) -> str:
        """Determine final audit status based on all steps."""
        issues = []

        # Check attachments
        att_status = result.get("step_1_nphies_attachments", {}).get("status", "")
        if "ERROR" in att_status or "NOT_FOUND" in att_status:
            issues.append("Attachments issue")

        # Check dates/file number
        dates_status = result.get("step_2_nphies_dates_file", {}).get("status", "")
        if "ERROR" in dates_status:
            issues.append("Dates verification error")
        elif not result.get("step_2_nphies_dates_file", {}).get("date_consistent", True):
            issues.append("Date inconsistency")

        # Check IGEME admission date
        igeme_status = result.get("step_5_igeme_admission", {}).get("status", "")
        if "ERROR" in igeme_status:
            issues.append("IGEME validation error")
        elif result.get("step_5_igeme_admission", {}).get("matches_expected") == False:
            issues.append("Admission date mismatch")

        # Check medical justification
        med_status = result.get("step_4_medical_justification", {}).get("status", "")
        if med_status == "INVALID":
            issues.append("Medical justification invalid")
        elif med_status == "PARTIALLY_VALID":
            issues.append("Partial medical justification")

        # Determine final status
        if not issues:
            return "APPROVED"
        elif len(issues) == 1 and "mismatch" in issues[0].lower():
            return "PENDING_REVIEW"
        else:
            return "REJECTED"

    async def process_batch(self, claims: List[Dict]) -> List[Dict]:
        """
        Process multiple claims.
        
        Args:
            claims: List of claim data dicts
        
        Returns:
            List of audit results
        """
        print(f"\n{'='*70}")
        print(f"  NAPHIES CLAIMS AUDIT WORKFLOW")
        print(f"  Processing {len(claims)} claims")
        print(f"{'='*70}")

        # Initialize validators
        await self.initialize()

        # Process each claim
        for idx, claim in enumerate(claims, start=1):
            print(f"\n[Claim {idx}/{len(claims)}]")
            result = await self.process_claim(claim)
            self.results.append(result)

        # Fill Excel with results
        await self.fill_excel_with_results()

        # Close validators
        await self.close()

        return self.results

    async def fill_excel_with_results(self):
        """Fill Excel template with audit results (Step 3)."""
        if not self.results:
            print("\n[STEP 3/5] No results to fill")
            return

        print(f"\n[STEP 3/5] Filling Excel template with results...")
        print(f"  Template: {self.excel_template}")

        try:
            # Prepare data for Excel
            excel_data = []
            for result in self.results:
                row_data = {
                    "nphies_attachments": result.get("step_1_nphies_attachments", {}),
                    "nphies_file_number": result.get("step_2_nphies_dates_file", {}).get("file_number", ""),
                    "nphies_admission_date": result.get("step_2_nphies_dates_file", {}).get("admission_date", ""),
                    "nphies_discharge_date": result.get("step_2_nphies_dates_file", {}).get("discharge_date", ""),
                    "igeme_admission_date": result.get("step_5_igeme_admission", {}),
                    "medical_justification": result.get("step_4_medical_justification", {}),
                    "final_status": result.get("final_status", "PENDING")
                }
                excel_data.append(row_data)

            # Fill Excel
            output_path = fill_excel(self.excel_template, excel_data, self.excel_output)
            
            for result in self.results:
                result["step_3_excel_filled"] = {
                    "status": "FILLED",
                    "output_path": output_path
                }

            print(f"  ✓ Excel filled and saved to: {output_path}")

        except Exception as e:
            print(f"  ✗ Error filling Excel: {e}")
            for result in self.results:
                result["step_3_excel_filled"] = {
                    "status": "ERROR",
                    "error": str(e)
                }

    async def close(self):
        """Close all validators."""
        print("\n[CLOSE] Closing validators...")
        await self.nphies_validator.close()
        await self.igeme_validator.close()
        print("  ✓ All validators closed")

    def export_results(self, output_path: str):
        """Export audit results to JSON."""
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(self.results, f, indent=2, ensure_ascii=False, default=str)
        print(f"Results exported to: {output_path}")


# ─────────────────────────────────────────────
#  CONVENIENCE FUNCTION
# ─────────────────────────────────────────────

async def run_audit(
    excel_template: str,
    claims: List[Dict],
    excel_output: str = None,
    json_output: str = None
) -> List[Dict]:
    """
    Run complete audit workflow.
    
    Args:
        excel_template: Path to Excel template
        claims: List of claim data
        excel_output: Optional output Excel path
        json_output: Optional output JSON path
    
    Returns:
        List of audit results
    """
    orchestrator = ClaimsAuditOrchestrator(excel_template, excel_output)
    results = await orchestrator.process_batch(claims)
    
    if json_output:
        orchestrator.export_results(json_output)
    
    return results


# ─────────────────────────────────────────────
#  STANDALONE RUNNER
# ─────────────────────────────────────────────

async def main():
    """Main entry point for standalone testing."""
    import sys

    if len(sys.argv) < 2:
        print("Usage: python main_orchestrator.py <excel_template> [excel_output] [json_output]")
        print("\nExample:")
        print("  python main_orchestrator.py template.xlsx output.xlsx results.json")
        sys.exit(1)

    excel_template = sys.argv[1]
    excel_output = sys.argv[2] if len(sys.argv) > 2 else None
    json_output = sys.argv[3] if len(sys.argv) > 3 else None

    # Check if template exists
    if not os.path.exists(excel_template):
        print(f"✗ Excel template not found: {excel_template}")
        sys.exit(1)

    # Test claim data
    test_claims = [
        {
            "claim_id": "TEST001",
            "file_number": "12345",
            "patient_iqama": "2123456789",
            "expected_admission_date": "01/01/2025",
            "diagnosis_codes": ["S72.0"],
            "services": ["IP_ADMISSION", "SURGERY"],
            "documentation": ["admission_order", "physician_assessment"],
            "service_category": "IP",
            "clinical_notes": "Hip fracture requiring surgical intervention"
        }
    ]

    # Run audit
    results = await run_audit(excel_template, test_claims, excel_output, json_output)

    # Print summary
    print(f"\n{'='*70}")
    print(f"  AUDIT COMPLETE")
    print(f"{'='*70}")
    print(f"  Claims processed: {len(results)}")
    for result in results:
        print(f"  - {result['claim_id']}: {result['final_status']}")
    print(f"{'='*70}")


if __name__ == "__main__":
    asyncio.run(main())
