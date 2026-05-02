"""
NPHIES Claims Audit Workflow - 3 Website Automation
====================================================
Handles:
1. Hospital Excel (from NPHIES)
2. Audit Template Excel (to fill)
3. Three websites automation with credentials
"""

import asyncio
import json
from datetime import datetime
from typing import Dict, List, Optional
from openpyxl import load_workbook, Workbook
from playwright.async_api import async_playwright, Page, Browser
from playwright_stealth import stealth_async
import pandas as pd


# ─────────────────────────────────────────────
#  CONFIGURATION: 3 Websites + Credentials
# ─────────────────────────────────────────────

WEBSITE_CONFIG = {
    "website_1": {
        "name": "CCHI Portal",  # مجلس الضمان الصحي
        "url": "https://cchi.gov.sa/portal",  # Update with actual URL
        "credentials": {
            "username": "your_cchi_username",
            "password": "your_cchi_password"
        },
        "selectors": {
            "username_field": "#username",
            "password_field": "#password",
            "login_button": "#btn-login",
            "search_field": "#claim-search",
            "result_table": ".claims-table",
            # Add more selectors based on actual website structure
        }
    },
    "website_2": {
        "name": "NPHIES Portal",  # نافس
        "url": "https://nphies.sa/claims",  # Update with actual URL
        "credentials": {
            "username": "your_nphies_username",
            "password": "your_nphies_password"
        },
        "selectors": {
            "username_field": "input[name='username']",
            "password_field": "input[name='password']",
            "login_button": "button[type='submit']",
            "search_field": "[data-field='search']",
            "result_table": ".nphies-results",
        }
    },
    "website_3": {
        "name": "TPA Portal",  # شركة التأمين
        "url": "https://tpa-portal.com/claims",  # Update with actual URL
        "credentials": {
            "username": "your_tpa_username",
            "password": "your_tpa_password"
        },
        "selectors": {
            "username_field": "#user",
            "password_field": "#pass",
            "login_button": "#login-btn",
            "search_field": "#search-claim",
            "result_table": ".tpa-table",
        }
    }
}


# ─────────────────────────────────────────────
#  EXCEL PROCESSOR: Hospital & Template
# ─────────────────────────────────────────────

class DualExcelProcessor:
    """
    Process two Excel files:
    1. Hospital Excel (from NPHIES)
    2. Audit Template (to fill)
    """

    def __init__(self, hospital_excel: str, template_excel: str):
        self.hospital_path = hospital_excel
        self.template_path = template_excel
        self.hospital_data: List[Dict] = []
        self.template_data: List[Dict] = []
        self.audit_results: List[Dict] = []

    def load_hospital_excel(self) -> List[Dict]:
        """Load hospital Excel (NPHIES extract)."""
        print(f"Loading hospital Excel: {self.hospital_path}")
        
        try:
            # Read Excel with pandas for better handling
            df = pd.read_excel(self.hospital_path)
            
            # Normalize column names
            df.columns = self._normalize_columns(df.columns)
            
            # Convert to list of dicts
            self.hospital_data = df.to_dict('records')
            print(f"  ✓ Loaded {len(self.hospital_data)} claims from hospital Excel")
            return self.hospital_data
            
        except Exception as e:
            print(f"  ✗ Error loading hospital Excel: {e}")
            return []

    def load_template_excel(self) -> List[Dict]:
        """Load audit template Excel."""
        print(f"Loading template Excel: {self.template_path}")
        
        try:
            wb = load_workbook(self.template_path)
            ws = wb.active
            
            # Get headers from row 1
            headers = [cell.value for cell in ws[1]]
            
            # Read all rows
            for row_idx in range(2, ws.max_row + 1):
                row_data = {}
                for col_idx, header in enumerate(headers, start=1):
                    cell = ws.cell(row=row_idx, column=col_idx)
                    row_data[header] = cell.value
                self.template_data.append(row_data)
            
            print(f"  ✓ Loaded {len(self.template_data)} rows from template")
            return self.template_data
            
        except Exception as e:
            print(f"  ✗ Error loading template Excel: {e}")
            return []

    def _normalize_columns(self, columns) -> List[str]:
        """Normalize column names (Arabic/English)."""
        normalized = []
        for col in columns:
            if col is None:
                normalized.append("unknown")
                continue
            
            col_str = str(col).strip()
            
            # Common NPHIES column mappings
            mappings = {
                "Claim Number": ["Claim No", "Claim #", "رقم المطالبة", "المطالبة"],
                "Patient ID": ["Patient No", "Patient #", "رقم المريض", "المريض"],
                "Service Date": ["DOS", "Date of Service", "تاريخ الخدمة"],
                "Diagnosis Code": ["Diagnosis", "ICD-10", "كود التشخيص"],
                "Procedure Code": ["CPT", "Procedure", "كود الإجراء"],
                "Amount": ["Total", "Billed", "المبلغ"],
                "Provider": ["Hospital", "Facility", "مقدم الخدمة"],
            }
            
            matched = False
            for standard_name, aliases in mappings.items():
                if any(alias.lower() in col_str.lower() for alias in aliases):
                    normalized.append(standard_name)
                    matched = True
                    break
            
            if not matched:
                normalized.append(col_str)
        
        return normalized

    def compare_and_reconcile(self) -> List[Dict]:
        """
        Compare hospital data with template.
        Identify discrepancies and prepare audit results.
        """
        print("Comparing hospital data with template...")
        
        # Create lookup by claim number
        hospital_lookup = {}
        for claim in self.hospital_data:
            claim_num = claim.get("Claim Number") or claim.get("Claim No") or claim.get("claim_number")
            if claim_num:
                hospital_lookup[str(claim_num)] = claim
        
        template_lookup = {}
        for row in self.template_data:
            # Find claim number column (could be different names)
            claim_num = None
            for key in row.keys():
                if "claim" in key.lower() or "رقم" in key.lower():
                    claim_num = row[key]
                    break
            if claim_num:
                template_lookup[str(claim_num)] = row
        
        # Compare and find discrepancies
        all_claim_numbers = set(hospital_lookup.keys()) | set(template_lookup.keys())
        
        for claim_num in all_claim_numbers:
            hospital_claim = hospital_lookup.get(claim_num)
            template_claim = template_lookup.get(claim_num)
            
            audit_result = {
                "claim_number": claim_num,
                "in_hospital": hospital_claim is not None,
                "in_template": template_claim is not None,
                "discrepancies": [],
                "website_checks": {},  # Will be filled by website automation
                "final_status": "PENDING"
            }
            
            if hospital_claim and template_claim:
                # Compare key fields
                audit_result["discrepancies"] = self._compare_claims(
                    hospital_claim, template_claim
                )
            
            if audit_result["discrepancies"]:
                audit_result["final_status"] = "DISCREPANCY_FOUND"
            else:
                audit_result["final_status"] = "MATCHED"
            
            self.audit_results.append(audit_result)
        
        print(f"  ✓ Found {len(self.audit_results)} claims to audit")
        discrepancy_count = sum(1 for r in self.audit_results if r["final_status"] == "DISCREPANCY_FOUND")
        print(f"  ⚠ Discrepancies found: {discrepancy_count}")
        
        return self.audit_results

    def _compare_claims(self, hospital: Dict, template: Dict) -> List[str]:
        """Compare two claim records and return discrepancies."""
        discrepancies = []
        
        # Compare amounts
        hospital_amount = self._get_amount(hospital)
        template_amount = self._get_amount(template)
        
        if hospital_amount and template_amount:
            if abs(hospital_amount - template_amount) > 0.01:
                discrepancies.append(
                    f"Amount mismatch: Hospital={hospital_amount:.2f}, Template={template_amount:.2f}"
                )
        
        # Compare diagnosis codes
        hospital_dx = hospital.get("Diagnosis Code") or hospital.get("diagnosis")
        template_dx = None
        for key in template.keys():
            if "diagnosis" in key.lower() or "تشخيص" in key.lower():
                template_dx = template[key]
                break
        
        if hospital_dx and template_dx and str(hospital_dx) != str(template_dx):
            discrepancies.append(
                f"Diagnosis mismatch: Hospital={hospital_dx}, Template={template_dx}"
            )
        
        # Compare procedure codes
        hospital_cpt = hospital.get("Procedure Code") or hospital.get("procedure")
        template_cpt = None
        for key in template.keys():
            if "procedure" in key.lower() or "إجراء" in key.lower():
                template_cpt = template[key]
                break
        
        if hospital_cpt and template_cpt and str(hospital_cpt) != str(template_cpt):
            discrepancies.append(
                f"Procedure mismatch: Hospital={hospital_cpt}, Template={template_cpt}"
            )
        
        return discrepancies

    def _get_amount(self, record: Dict) -> Optional[float]:
        """Extract amount from record."""
        for key in record.keys():
            if "amount" in key.lower() or "total" in key.lower() or "مبلغ" in key.lower():
                val = record[key]
                if val:
                    try:
                        return float(str(val).replace(",", "").replace("SAR", "").strip())
                    except:
                        pass
        return None

    def fill_template_with_results(self, output_path: str):
        """Fill audit template with results."""
        print(f"Filling template with audit results: {output_path}")
        
        try:
            wb = load_workbook(self.template_path)
            ws = wb.active
            
            # Find or create columns for audit results
            headers = [cell.value for cell in ws[1]]
            
            # Add new columns if they don't exist
            new_columns = ["Website 1 Status", "Website 2 Status", "Website 3 Status", 
                          "Discrepancies", "Final Audit Status"]
            
            start_col = len(headers) + 1
            for col_name in new_columns:
                if col_name not in headers:
                    ws.cell(row=1, column=start_col, value=col_name)
                    headers.append(col_name)
                    start_col += 1
            
            # Fill data rows
            for row_idx, audit_result in enumerate(self.audit_results, start=2):
                claim_num = audit_result["claim_number"]
                
                # Find matching row in template
                for template_row in range(2, ws.max_row + 1):
                    template_claim = None
                    for col_idx, header in enumerate(headers[:len(headers)-5], start=1):
                        if "claim" in str(header).lower():
                            template_claim = ws.cell(row=template_row, column=col_idx).value
                            break
                    
                    if template_claim and str(template_claim) == str(claim_num):
                        # Fill audit results
                        col_idx = len(headers) - 4  # Website 1 Status
                        
                        # Website statuses
                        website_statuses = audit_result.get("website_checks", {})
                        ws.cell(row=template_row, column=col_idx, value=website_statuses.get("website_1", "NOT_CHECKED"))
                        ws.cell(row=template_row, column=col_idx+1, value=website_statuses.get("website_2", "NOT_CHECKED"))
                        ws.cell(row=template_row, column=col_idx+2, value=website_statuses.get("website_3", "NOT_CHECKED"))
                        
                        # Discrepancies
                        discrepancies = "; ".join(audit_result.get("discrepancies", []))
                        ws.cell(row=template_row, column=col_idx+3, value=discrepancies)
                        
                        # Final status
                        ws.cell(row=template_row, column=col_idx+4, value=audit_result.get("final_status", "PENDING"))
                        break
            
            wb.save(output_path)
            print(f"  ✓ Saved filled template to: {output_path}")
            
        except Exception as e:
            print(f"  ✗ Error filling template: {e}")

    def export_audit_report(self, output_path: str):
        """Export complete audit report as Excel."""
        print(f"Exporting audit report: {output_path}")
        
        df = pd.DataFrame(self.audit_results)
        df.to_excel(output_path, index=False)
        print(f"  ✓ Saved audit report to: {output_path}")


# ─────────────────────────────────────────────
#  3-WEBSITE AUTOMATION ENGINE
# ─────────────────────────────────────────────

class ThreeWebsiteAuditor:
    """
    Automates auditing across 3 websites:
    1. CCHI Portal
    2. NPHIES Portal
    3. TPA Portal
    """

    def __init__(self, config: Dict = None):
        self.config = config or WEBSITE_CONFIG
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None
        self.session_results: Dict = {}

    async def launch(self):
        """Launch browser session."""
        playwright = await async_playwright().start()
        self.browser = await playwright.chromium.launch(
            headless=False,  # Visible for verification
            args=["--no-sandbox", "--disable-blink-features=AutomationControlled"]
        )
        context = await self.browser.new_context(
            viewport={"width": 1366, "height": 768},
            user_agent="Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36"
        )
        self.page = await context.new_page()
        await stealth_async(self.page)
        print("Browser launched")

    async def audit_on_all_websites(self, claim_number: str) -> Dict:
        """
        Audit a single claim across all 3 websites.
        Returns verification status from each.
        """
        results = {}
        
        for website_key, website_config in self.config.items():
            print(f"\nAuditing on {website_config['name']}...")
            
            try:
                result = await self._audit_single_website(
                    website_key, website_config, claim_number
                )
                results[website_key] = result
            except Exception as e:
                print(f"  ✗ Error on {website_config['name']}: {e}")
                results[website_key] = {
                    "status": "ERROR",
                    "error": str(e)
                }
        
        return results

    async def _audit_single_website(self, website_key: str, config: Dict, claim_number: str) -> Dict:
        """Audit claim on a single website."""
        print(f"  → Opening {config['name']}...")
        
        # Navigate to website
        await self.page.goto(config["url"], wait_until="networkidle")
        await asyncio.sleep(2)  # Wait for page load
        
        # Login
        await self._login(config)
        
        # Search for claim
        await self._search_claim(config, claim_number)
        
        # Extract and verify data
        result = await self._extract_claim_data(config, claim_number)
        
        return result

    async def _login(self, config: Dict):
        """Login to website."""
        selectors = config["selectors"]
        credentials = config["credentials"]
        
        # Check if already logged in (skip if so)
        if await self._is_logged_in(config):
            print("    ✓ Already logged in")
            return
        
        print("    Logging in...")
        
        # Fill username
        await self.page.fill(selectors["username_field"], credentials["username"])
        await asyncio.sleep(0.5)
        
        # Fill password
        await self.page.fill(selectors["password_field"], credentials["password"])
        await asyncio.sleep(0.5)
        
        # Click login
        await self.page.click(selectors["login_button"])
        await asyncio.sleep(3)  # Wait for login
        
        print("    ✓ Logged in")

    async def _is_logged_in(self, config: Dict) -> bool:
        """Check if already logged in."""
        # Implement based on actual website structure
        # For now, assume not logged in
        return False

    async def _search_claim(self, config: Dict, claim_number: str):
        """Search for claim on website."""
        selectors = config["selectors"]
        
        print(f"    Searching for claim: {claim_number}")
        
        # Fill search field
        await self.page.fill(selectors["search_field"], str(claim_number))
        await asyncio.sleep(0.5)
        
        # Press Enter or click search button
        await self.page.keyboard.press("Enter")
        await asyncio.sleep(3)  # Wait for results
        
        print("    ✓ Search completed")

    async def _extract_claim_data(self, config: Dict, claim_number: str) -> Dict:
        """Extract claim data from website."""
        # This is a placeholder - implement based on actual website structure
        result = {
            "status": "FOUND",
            "claim_number": claim_number,
            "website": config["name"],
            "data": {}
        }
        
        try:
            # Try to find claim in results table
            table = await self.page.query_selector(config["selectors"]["result_table"])
            if table:
                result["status"] = "FOUND"
                # Extract data from table (implement based on actual structure)
            else:
                result["status"] = "NOT_FOUND"
        except:
            result["status"] = "ERROR"
        
        return result

    async def audit_batch(self, claim_numbers: List[str]) -> Dict:
        """Audit multiple claims across all websites."""
        print(f"\n{'='*60}")
        print(f"Auditing {len(claim_numbers)} claims across 3 websites")
        print(f"{'='*60}\n")
        
        all_results = {}
        
        for idx, claim_num in enumerate(claim_numbers, start=1):
            print(f"\n[Claim {idx}/{len(claim_numbers)}] {claim_num}")
            results = await self.audit_on_all_websites(claim_num)
            all_results[claim_num] = results
            
            # Small delay between claims
            await asyncio.sleep(2)
        
        return all_results

    async def close(self):
        """Close browser session."""
        if self.browser:
            await self.browser.close()
            print("Browser closed")


# ─────────────────────────────────────────────
#  MAIN AUDIT WORKFLOW ORCHESTRATOR
# ─────────────────────────────────────────────

class ClaimsAuditWorkflow:
    """
    Complete audit workflow:
    1. Load Hospital Excel
    2. Load Template Excel
    3. Compare & Reconcile
    4. Audit on 3 Websites
    5. Fill Template with Results
    6. Export Audit Report
    """

    def __init__(self, hospital_excel: str, template_excel: str, output_dir: str = "output"):
        self.excel_processor = DualExcelProcessor(hospital_excel, template_excel)
        self.website_auditor = ThreeWebsiteAuditor()
        self.output_dir = output_dir
        self.timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    async def run_full_audit(self, max_claims: int = 50):
        """Run complete audit workflow."""
        print("\n" + "="*70)
        print("  CCHI/NPHIES CLAIMS AUDIT WORKFLOW")
        print("  3-Website Automation with Excel Reconciliation")
        print("="*70 + "\n")
        
        # Step 1: Load Excel files
        print("[STEP 1/5] Loading Excel files...")
        self.excel_processor.load_hospital_excel()
        self.excel_processor.load_template_excel()
        
        # Step 2: Compare and reconcile
        print("\n[STEP 2/5] Comparing hospital data with template...")
        audit_results = self.excel_processor.compare_and_reconcile()
        
        # Step 3: Launch browser and audit on websites
        print("\n[STEP 3/5] Auditing claims on 3 websites...")
        await self.website_auditor.launch()
        
        # Get claim numbers to audit
        claim_numbers = [r["claim_number"] for r in audit_results[:max_claims]]
        website_results = await self.website_auditor.audit_batch(claim_numbers)
        
        # Merge website results with audit results
        for audit_result in audit_results:
            claim_num = audit_result["claim_number"]
            if claim_num in website_results:
                audit_result["website_checks"] = website_results[claim_num]
        
        await self.website_auditor.close()
        
        # Step 4: Fill template with results
        print("\n[STEP 4/5] Filling template with audit results...")
        template_output = f"{self.output_dir}/filled_template_{self.timestamp}.xlsx"
        self.excel_processor.fill_template_with_results(template_output)
        
        # Step 5: Export audit report
        print("\n[STEP 5/5] Exporting audit report...")
        report_output = f"{self.output_dir}/audit_report_{self.timestamp}.xlsx"
        self.excel_processor.export_audit_report(report_output)
        
        # Summary
        print("\n" + "="*70)
        print("  AUDIT COMPLETE")
        print("="*70)
        print(f"  Claims processed: {len(audit_results)}")
        print(f"  Discrepancies found: {sum(1 for r in audit_results if r['final_status'] == 'DISCREPANCY_FOUND')}")
        print(f"  Filled template: {template_output}")
        print(f"  Audit report: {report_output}")
        print("="*70 + "\n")
        
        return {
            "audit_results": audit_results,
            "template_output": template_output,
            "report_output": report_output
        }


# ─────────────────────────────────────────────
#  RUNNER
# ─────────────────────────────────────────────

async def main():
    """Main entry point."""
    import os
    
    # Create output directory
    os.makedirs("output", exist_ok=True)
    
    # Configuration - UPDATE THESE PATHS
    HOSPITAL_EXCEL = "input/hospital_claims.xlsx"  # From NPHIES
    TEMPLATE_EXCEL = "input/audit_template.xlsx"   # Your template
    
    # Check if files exist
    if not os.path.exists(HOSPITAL_EXCEL):
        print(f"✗ Hospital Excel not found: {HOSPITAL_EXCEL}")
        print("  Please place your hospital Excel file in the input folder")
        return
    
    if not os.path.exists(TEMPLATE_EXCEL):
        print(f"✗ Template Excel not found: {TEMPLATE_EXCEL}")
        print("  Please place your audit template in the input folder")
        return
    
    # Run audit workflow
    workflow = ClaimsAuditWorkflow(HOSPITAL_EXCEL, TEMPLATE_EXCEL)
    await workflow.run_full_audit(max_claims=50)


if __name__ == "__main__":
    asyncio.run(main())
