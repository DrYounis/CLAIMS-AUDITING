"""
Excel Data Processor for CCHI Claims
Recording 10: Data preparation and column mapping instructions
"""

import openpyxl
from openpyxl.utils import get_column_letter
from datetime import datetime
from typing import List, Dict, Optional
import re


class ClaimsExcelProcessor:
    """
    Process Excel claim data per Recording 10 specifications.
    Handles column mapping, date formatting, and data validation.
    """

    # Required columns per Recording 10 (first 5 digits: 11500)
    REQUIRED_COLUMNS = [
        "Procedure Number",      # الإجراء رقم
        "Provider Name",         # اسم مقدم الخدمة
        "Organization Number",   # رقم المنشأة (NPHIES facility ID)
        "Encounter Period Start",  # فترة اللقاء من
        "Encounter Period End",    # فترة اللقاء إلى
        "Item Type",             # نوع البند
        "Item Code",             # كود البند
        "Item Description",      # وصف البند
        "Quantity",              # الكمية
        "Unit Price",            # سعر الوحدة
        "Total Amount",          # المبلغ الإجمالي
        "Provider Item Code",    # كود البند لمقدم الخدمة
        "Diagnosis Code",        # كود التشخيص
        "Service Category",      # فئة الخدمة (Inpatient, Outpatient, ER, Pharmacy)
    ]

    # Column mapping from Arabic/English variations
    COLUMN_ALIASES = {
        # Procedure Number
        "Procedure Number": ["Procedure No", "Procedure #", "رقم الإجراء", "الإجراء رقم"],
        # Provider Name
        "Provider Name": ["Provider", "Hospital Name", "اسم مقدم الخدمة", "اسم المستشفى"],
        # Organization Number
        "Organization Number": ["Org Number", "Facility ID", "NPHIES ID", "رقم المنشأة"],
        # Encounter Period
        "Encounter Period Start": ["Start Date", "Admission Date", "من", "تاريخ الدخول"],
        "Encounter Period End": ["End Date", "Discharge Date", "إلى", "تاريخ الخروج"],
        # Item fields
        "Item Type": ["Type", "Item Type", "نوع البند"],
        "Item Code": ["Code", "Item Code", "كود", "كود البند"],
        "Item Description": ["Description", "Item Description", "الوصف", "وصف البند"],
        "Quantity": ["Qty", "Quantity", "الكمية"],
        "Unit Price": ["Unit Price", "Price", "سعر الوحدة"],
        "Total Amount": ["Total", "Total Amount", "الإجمالي"],
        # Provider Item Code
        "Provider Item Code": ["Provider Code", "Local Code", "كود مقدم الخدمة"],
        # Diagnosis
        "Diagnosis Code": ["Diagnosis", "ICD-10", "كود التشخيص"],
        # Service Category
        "Service Category": ["Category", "Type", "الفئة", "نوع الخدمة"],
    }

    # Service category mappings
    SERVICE_CATEGORIES = {
        "Inpatient": ["IP", "Inpatient", "تنويم", "داخلي"],
        "Outpatient": ["OP", "Outpatient", "عيادات", "خارجي"],
        "Emergency": ["ER", "Emergency", "طوارئ", "اسعاف"],
        "Pharmacy": ["Pharmacy", "Pharm", "أدوية", "صيدلية"],
        "Laboratory": ["Lab", "Laboratory", "مختبر", "تحاليل"],
        "Radiology": ["Radiology", "X-Ray", "أشعة", "شعاعيات"],
    }

    def __init__(self, file_path: str):
        self.file_path = file_path
        self.workbook = None
        self.sheet = None
        self.data_rows: List[Dict] = []
        self.column_mapping: Dict[str, int] = {}

    def load(self) -> bool:
        """Load Excel file and validate structure."""
        try:
            self.workbook = openpyxl.load_workbook(self.file_path)
            self.sheet = self.workbook.active
            return True
        except Exception as e:
            print(f"Error loading Excel file: {e}")
            return False

    def detect_columns(self) -> Dict[str, int]:
        """
        Detect column positions by scanning header row.
        Handles both Arabic and English headers.
        """
        if not self.sheet:
            return {}

        # Get header row (assume row 1)
        header_row = self.sheet[1]
        
        for col_idx, cell in enumerate(header_row, start=1):
            header_text = str(cell.value).strip() if cell.value else ""
            
            # Match against known columns and aliases
            for standard_name, aliases in self.COLUMN_ALIASES.items():
                if self._matches_header(header_text, [standard_name] + aliases):
                    self.column_mapping[standard_name] = col_idx
                    break

        return self.column_mapping

    def _matches_header(self, text: str, patterns: List[str]) -> bool:
        """Check if header text matches any of the patterns (case-insensitive, partial)."""
        text_lower = text.lower()
        for pattern in patterns:
            if pattern.lower() in text_lower or text_lower in pattern.lower():
                return True
        return False

    def extract_data(self) -> List[Dict]:
        """
        Extract all data rows from Excel.
        Applies column mapping and type conversions.
        """
        if not self.column_mapping:
            self.detect_columns()

        # Start from row 2 (skip header)
        for row_idx in range(2, self.sheet.max_row + 1):
            row_data = {}
            
            for col_name, col_idx in self.column_mapping.items():
                cell = self.sheet.cell(row=row_idx, column=col_idx)
                value = cell.value
                
                # Apply type conversion based on column
                if col_name in ["Encounter Period Start", "Encounter Period End"]:
                    value = self._parse_date(value)
                elif col_name in ["Quantity", "Unit Price", "Total Amount"]:
                    value = self._parse_number(value)
                elif col_name == "Service Category":
                    value = self._normalize_service_category(value)
                
                row_data[col_name] = value

            # Skip empty rows
            if any(row_data.values()):
                self.data_rows.append(row_data)

        return self.data_rows

    def _parse_date(self, value) -> Optional[str]:
        """
        Parse date from various formats.
        Recording 10: Use slash format (DD/MM/YYYY), not dash.
        """
        if not value:
            return None

        # If already datetime object
        if isinstance(value, datetime):
            return value.strftime("%d/%m/%Y")

        # Try parsing common formats
        date_formats = [
            "%d/%m/%Y",
            "%d-%m-%Y",
            "%Y/%m/%d",
            "%Y-%m-%d",
            "%d %B %Y",
            "%d %b %Y",
        ]

        value_str = str(value).strip()
        
        for fmt in date_formats:
            try:
                dt = datetime.strptime(value_str, fmt)
                return dt.strftime("%d/%m/%Y")  # Standardize to slash format
            except ValueError:
                continue

        # Return as-is if parsing fails
        return value_str

    def _parse_number(self, value) -> Optional[float]:
        """Parse numeric value, handling Arabic/English numerals."""
        if value is None:
            return None
        
        if isinstance(value, (int, float)):
            return float(value)

        # Convert Arabic numerals to English
        arabic_numerals = {
            '٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4',
            '٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9',
            '۰': '0', '۱': '1', '۲': '2', '۳': '3', '۴': '4',
            '۵': '5', '۶': '6', '۷': '7', '۸': '8', '۹': '9',
        }

        value_str = str(value)
        for arabic, english in arabic_numerals.items():
            value_str = value_str.replace(arabic, english)

        # Remove currency symbols and commas
        value_str = re.sub(r'[SAR,.\s]', '', value_str)

        try:
            return float(value_str)
        except ValueError:
            return None

    def _normalize_service_category(self, value) -> str:
        """Normalize service category to standard values."""
        if not value:
            return "Unknown"

        value_str = str(value).strip().lower()
        
        for category, keywords in self.SERVICE_CATEGORIES.items():
            for keyword in keywords:
                if keyword.lower() in value_str or value_str in keyword.lower():
                    return category

        return "Other"

    def validate_data(self) -> Dict[str, List]:
        """
        Validate extracted data per Recording 10 rules.
        Returns validation errors and warnings.
        """
        errors = []
        warnings = []

        for idx, row in enumerate(self.data_rows, start=2):
            # Check required fields
            if not row.get("Item Code"):
                errors.append(f"Row {idx}: Missing Item Code")
            
            if not row.get("Diagnosis Code"):
                warnings.append(f"Row {idx}: Missing Diagnosis Code")

            # Validate dates
            start_date = row.get("Encounter Period Start")
            end_date = row.get("Encounter Period End")
            
            if start_date and end_date:
                try:
                    start = datetime.strptime(start_date, "%d/%m/%Y")
                    end = datetime.strptime(end_date, "%d/%m/%Y")
                    
                    if end < start:
                        errors.append(f"Row {idx}: End date before start date")
                    
                    # Check LOS > 30 days
                    los = (end - start).days
                    if los > 30:
                        warnings.append(f"Row {idx}: LOS exceeds 30 days ({los} days)")
                except ValueError:
                    errors.append(f"Row {idx}: Invalid date format")

            # Validate medication cost (Recording 10: > 350 SAR exclusion)
            if row.get("Service Category") == "Pharmacy":
                unit_price = row.get("Unit Price", 0) or 0
                if unit_price > 350:
                    warnings.append(
                        f"Row {idx}: High-cost medication ({unit_price} SAR) - "
                        "excluded from accommodation"
                    )

            # Validate provider item code (should not be under Item Code)
            provider_code = row.get("Provider Item Code")
            item_code = row.get("Item Code")
            
            if provider_code and not item_code:
                errors.append(
                    f"Row {idx}: Provider code in Item Code column. "
                    "Use standardized item code instead."
                )

        return {
            "errors": errors,
            "warnings": warnings,
            "is_valid": len(errors) == 0
        }

    def export_claims_json(self, output_path: str):
        """
        Export processed data to JSON format for claim processing.
        """
        import json

        claims = []
        for row in self.data_rows:
            claim = {
                "claim_id": row.get("Procedure Number", ""),
                "provider_name": row.get("Provider Name", ""),
                "organization_number": row.get("Organization Number", ""),
                "encounter_start": row.get("Encounter Period Start", ""),
                "encounter_end": row.get("Encounter Period End", ""),
                "service_category": row.get("Service Category", "Unknown"),
                "items": [{
                    "item_code": row.get("Item Code", ""),
                    "item_type": row.get("Item Type", ""),
                    "description": row.get("Item Description", ""),
                    "quantity": row.get("Quantity", 1),
                    "unit_price": row.get("Unit Price", 0),
                    "total_amount": row.get("Total Amount", 0),
                    "provider_item_code": row.get("Provider Item Code", ""),
                }],
                "diagnosis_codes": [row.get("Diagnosis Code", "")] if row.get("Diagnosis Code") else [],
            }
            claims.append(claim)

        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump({"claims": claims}, f, indent=2, ensure_ascii=False)

        print(f"Exported {len(claims)} claims to {output_path}")

    def apply_special_paste_formatting(self, target_file: str):
        """
        Apply Recording 10 special paste formatting:
        - Convert text columns to Text format (not numbers)
        - Handle leading zeros properly
        - Format dates with slashes
        """
        wb = openpyxl.load_workbook(target_file)
        ws = wb.active

        # Apply text format to specific columns
        text_columns = ["Procedure Number", "Item Code", "Provider Item Code", "Organization Number"]
        
        for col_name in text_columns:
            if col_name in self.column_mapping:
                col_idx = self.column_mapping[col_name]
                col_letter = get_column_letter(col_idx)
                
                # Apply text format to entire column
                for row in range(2, ws.max_row + 1):
                    cell = ws[f"{col_letter}{row}"]
                    # Prepend apostrophe to force text format
                    if cell.value and not str(cell.value).startswith("'"):
                        cell.value = f"'{cell.value}"

        # Format date columns
        date_columns = ["Encounter Period Start", "Encounter Period End"]
        for col_name in date_columns:
            if col_name in self.column_mapping:
                col_idx = self.column_mapping[col_name]
                col_letter = get_column_letter(col_idx)
                
                for row in range(2, ws.max_row + 1):
                    cell = ws[f"{col_letter}{row}"]
                    if cell.value:
                        cell.value = self._parse_date(cell.value)

        wb.save(target_file)
        print(f"Applied special paste formatting to {target_file}")


def process_claims_excel(input_path: str, output_json: str = None):
    """
    Main function to process claims Excel file.
    """
    processor = ClaimsExcelProcessor(input_path)
    
    if not processor.load():
        return None

    print("Detecting columns...")
    columns = processor.detect_columns()
    print(f"Found {len(columns)} columns: {list(columns.keys())}")

    print("Extracting data...")
    data = processor.extract_data()
    print(f"Extracted {len(data)} rows")

    print("Validating data...")
    validation = processor.validate_data()
    
    if validation["errors"]:
        print("\n❌ ERRORS:")
        for err in validation["errors"][:10]:  # Show first 10
            print(f"  - {err}")
    
    if validation["warnings"]:
        print("\n⚠️ WARNINGS:")
        for warn in validation["warnings"][:10]:
            print(f"  - {warn}")

    if output_json:
        processor.export_claims_json(output_json)

    return {
        "columns": columns,
        "data": data,
        "validation": validation
    }


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) < 2:
        print("Usage: python excel_processor.py <input_excel> [output_json]")
        sys.exit(1)
    
    input_file = sys.argv[1]
    output_file = sys.argv[2] if len(sys.argv) > 2 else None
    
    result = process_claims_excel(input_file, output_file)
    
    if result and result["validation"]["is_valid"]:
        print("\n✅ Data validation passed!")
    else:
        print("\n❌ Data validation failed. Please fix errors before processing.")
