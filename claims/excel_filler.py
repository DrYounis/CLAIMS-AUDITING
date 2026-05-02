"""
Excel Filler Module - Simple Data Fill
========================================
NO preparation, NO validation - just fill data into existing Excel template.
Fills admission/discharge dates, file numbers, and audit results.
"""

import openpyxl
from openpyxl.utils import get_column_letter
from datetime import datetime
from typing import List, Dict, Optional
import os


class ExcelFiller:
    """
    Simple Excel filler - no preparation, no validation.
    Just fills data into existing template columns.
    """

    # Standard columns we fill (add to existing template)
    AUDIT_COLUMNS = [
        "NPHIES Attachments Status",
        "NPHIES File Number",
        "NPHIES Admission Date",
        "NPHIES Discharge Date",
        "IGEME Admission Date",
        "IGEME Admission Date Match",
        "Medical Justification Status",
        "Medical Justification Notes",
        "Final Audit Status",
        "Audit Date",
    ]

    def __init__(self, template_path: str):
        self.template_path = template_path
        self.workbook = None
        self.sheet = None
        self.column_positions = {}

    def load(self) -> bool:
        """Load existing Excel template."""
        try:
            self.workbook = openpyxl.load_workbook(self.template_path)
            self.sheet = self.workbook.active
            return True
        except Exception as e:
            print(f"Error loading Excel file: {e}")
            return False

    def detect_existing_columns(self) -> Dict[str, int]:
        """Detect existing column positions in header row."""
        if not self.sheet:
            return {}

        header_row = self.sheet[1]
        for col_idx, cell in enumerate(header_row, start=1):
            if cell.value:
                self.column_positions[str(cell.value).strip()] = col_idx

        return self.column_positions

    def ensure_audit_columns(self):
        """Ensure audit columns exist - add if missing."""
        if not self.sheet:
            return

        # Get current max column
        max_col = self.sheet.max_column

        for col_name in self.AUDIT_COLUMNS:
            if col_name not in self.column_positions:
                max_col += 1
                self.column_positions[col_name] = max_col
                # Add header
                self.sheet.cell(row=1, column=max_col, value=col_name)

    def fill_claim_data(self, claim_data: Dict, row_number: int):
        """
        Fill single claim's audit data into specified row.
        NO validation - just fill the data.
        
        Args:
            claim_data: Dict with audit results
            row_number: Row number to fill (2-based, row 1 is header)
        """
        if not self.sheet:
            return

        # Fill NPHIES data
        if "nphies_attachments" in claim_data:
            att_status = claim_data["nphies_attachments"].get("status", "NOT_CHECKED")
            att_count = len(claim_data["nphies_attachments"].get("attachments", []))
            self._fill_cell("NPHIES Attachments Status", row_number, f"{att_status} ({att_count} files)")

        if "nphies_file_number" in claim_data:
            self._fill_cell("NPHIES File Number", row_number, claim_data["nphies_file_number"])

        if "nphies_admission_date" in claim_data:
            self._fill_cell("NPHIES Admission Date", row_number, claim_data["nphies_admission_date"])

        if "nphies_discharge_date" in claim_data:
            self._fill_cell("NPHIES Discharge Date", row_number, claim_data["nphies_discharge_date"])

        # Fill IGEME data (admission date only)
        if "igeme_admission_date" in claim_data:
            igeme_data = claim_data["igeme_admission_date"]
            self._fill_cell("IGEME Admission Date", row_number, igeme_data.get("admission_date", ""))
            
            match_status = igeme_data.get("matches_expected")
            if match_status is not None:
                match_text = "MATCH" if match_status else "MISMATCH"
                if igeme_data.get("date_mismatch_detail"):
                    match_text += f" - {igeme_data['date_mismatch_detail']}"
                self._fill_cell("IGEME Admission Date Match", row_number, match_text)

        # Fill Medical Justification data
        if "medical_justification" in claim_data:
            med_data = claim_data["medical_justification"]
            self._fill_cell("Medical Justification Status", row_number, med_data.get("status", "NOT_REVIEWED"))
            self._fill_cell("Medical Justification Notes", row_number, med_data.get("notes", ""))

        # Fill Final Status
        if "final_status" in claim_data:
            self._fill_cell("Final Audit Status", row_number, claim_data["final_status"])

        # Fill Audit Date
        self._fill_cell("Audit Date", row_number, datetime.now().strftime("%d/%m/%Y %H:%M"))

    def _fill_cell(self, column_name: str, row_number: int, value):
        """Fill a single cell with value."""
        if column_name in self.column_positions:
            col_idx = self.column_positions[column_name]
            cell = self.sheet.cell(row=row_number, column=col_idx)
            cell.value = value if value is not None else ""

    def fill_batch(self, claims_data: List[Dict], start_row: int = 2):
        """
        Fill multiple claims data.
        
        Args:
            claims_data: List of claim audit results
            start_row: Starting row number (default 2)
        """
        for idx, claim in enumerate(claims_data):
            row_num = start_row + idx
            self.fill_claim_data(claim, row_num)

    def save(self, output_path: str = None):
        """Save filled Excel file."""
        save_path = output_path or self._generate_output_path()
        self.workbook.save(save_path)
        print(f"Saved filled Excel to: {save_path}")
        return save_path

    def _generate_output_path(self) -> str:
        """Generate output filename with timestamp."""
        base, ext = os.path.splitext(self.template_path)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{base}_filled_{timestamp}{ext}"


def fill_excel(template_path: str, claims_data: List[Dict], output_path: str = None) -> str:
    """
    Simple function to fill Excel template with audit data.
    
    Args:
        template_path: Path to existing Excel template
        claims_data: List of claim audit results
        output_path: Optional output path
    
    Returns:
        Path to saved file
    """
    filler = ExcelFiller(template_path)
    
    if not filler.load():
        return None
    
    # Detect existing columns
    filler.detect_existing_columns()
    
    # Ensure audit columns exist
    filler.ensure_audit_columns()
    
    # Fill data
    filler.fill_batch(claims_data)
    
    # Save
    return filler.save(output_path)


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python excel_filler.py <template_excel> [output_excel]")
        sys.exit(1)
    
    template = sys.argv[1]
    output = sys.argv[2] if len(sys.argv) > 2 else None
    
    # Test data
    test_claims = [
        {
            "nphies_attachments": {"status": "FOUND", "attachments": [{"name": "report.pdf"}]},
            "nphies_file_number": "12345",
            "nphies_admission_date": "01/01/2025",
            "nphies_discharge_date": "05/01/2025",
            "igeme_admission_date": {
                "admission_date": "01/01/2025",
                "matches_expected": True,
                "date_mismatch_detail": ""
            },
            "medical_justification": {"status": "VALID", "notes": "Services medically necessary"},
            "final_status": "APPROVED"
        }
    ]
    
    result = fill_excel(template, test_claims, output)
    if result:
        print(f"Done! File saved to: {result}")
