"""
Medical Justification Validator
================================
Validates medical justification for services provided.
Checks if services are medically necessary and properly documented.
"""

from typing import Dict, List, Optional
from datetime import datetime


class MedicalJustificationValidator:
    """
    Validates medical justification for healthcare services.
    Ensures services are medically necessary and properly documented.
    """

    # CCHI/Insurance medical necessity rules
    MEDICAL_NECESSITY_RULES = {
        # Inpatient admission criteria
        "IP_ADMISSION": {
            "required_documentation": [
                "admission_order",
                "physician_assessment",
                "medical_necessity_statement"
            ],
            "valid_indications": [
                "acute_condition",
                "surgery_required",
                "intensive_monitoring",
                "isolation_needed",
                "severe_symptoms"
            ]
        },
        # ER visit criteria
        "ER_VISIT": {
            "required_documentation": [
                "triage_assessment",
                "emergency_physician_note"
            ],
            "valid_indications": [
                "emergency_condition",
                "acute_pain",
                "trauma",
                "life_threatening",
                "urgent_intervention"
            ]
        },
        # Imaging services criteria
        "IMAGING": {
            "required_documentation": [
                "referral_from_physician",
                "clinical_indication",
                "prior_conservative_treatment"
            ],
            "valid_indications": [
                "diagnostic_uncertainty",
                "treatment_planning",
                "follow_up_required",
                "rule_out_serious_condition"
            ]
        },
        # Laboratory services criteria
        "LABORATORY": {
            "required_documentation": [
                "lab_request",
                "clinical_indication"
            ],
            "valid_indications": [
                "diagnostic_workup",
                "monitoring_treatment",
                "baseline_assessment",
                "follow_up_test"
            ]
        },
        # Surgical procedures criteria
        "SURGERY": {
            "required_documentation": [
                "surgical_consent",
                "pre_op_assessment",
                "anesthesia_clearance",
                "medical_necessity_statement"
            ],
            "valid_indications": [
                "failed_conservative_treatment",
                "acute_surgical_condition",
                "cancer_resection",
                "trauma_repair",
                "functional_improvement"
            ]
        },
        # Medication criteria
        "MEDICATION": {
            "required_documentation": [
                "prescription",
                "diagnosis_supporting_medication",
                "dosage_justification"
            ],
            "valid_indications": [
                "acute_treatment",
                "chronic_condition_management",
                "post_op_care",
                "infection_treatment",
                "pain_management"
            ]
        },
        # Physiotherapy criteria
        "PHYSIOTHERAPY": {
            "required_documentation": [
                "referral",
                "treatment_plan",
                "progress_notes"
            ],
            "valid_indications": [
                "post_op_rehabilitation",
                "injury_recovery",
                "chronic_pain_management",
                "functional_restoration"
            ]
        }
    }

    # ICD-10 to service category mapping (simplified)
    ICD_SERVICE_MAPPING = {
        "S": ["SURGERY", "IMAGING", "LABORATORY", "MEDICATION"],  # Injury
        "I": ["IMAGING", "LABORATORY", "MEDICATION", "IP_ADMISSION"],  # Circulatory
        "J": ["IMAGING", "LABORATORY", "MEDICATION", "IP_ADMISSION"],  # Respiratory
        "K": ["IMAGING", "LABORATORY", "MEDICATION", "SURGERY"],  # Digestive
        "M": ["IMAGING", "LABORATORY", "MEDICATION", "PHYSIOTHERAPY"],  # Musculoskeletal
        "C": ["SURGERY", "IMAGING", "LABORATORY", "MEDICATION"],  # Neoplasms
        "O": ["IP_ADMISSION", "IMAGING", "LABORATORY", "MEDICATION"],  # Pregnancy
        "E": ["LABORATORY", "MEDICATION", "IP_ADMISSION"],  # Endocrine
    }

    def validate_justification(self, claim_data: Dict) -> Dict:
        """
        Validate medical justification for a claim.
        
        Args:
            claim_data: Dict containing:
                - diagnosis_codes: List of ICD-10 codes
                - services: List of services provided
                - documentation: List of available documentation
                - service_category: Category of service (IP, OP, ER, etc.)
        
        Returns:
            Dict with validation results
        """
        diagnosis_codes = claim_data.get("diagnosis_codes", [])
        services = claim_data.get("services", [])
        documentation = claim_data.get("documentation", [])
        service_category = claim_data.get("service_category", "")
        clinical_notes = claim_data.get("clinical_notes", "")

        # Determine applicable rules
        applicable_rules = self._get_applicable_rules(service_category, diagnosis_codes)

        # Validate each service
        validation_results = []
        all_justified = True
        warnings = []

        for service in services:
            service_result = self._validate_single_service(
                service, applicable_rules, documentation, clinical_notes
            )
            validation_results.append(service_result)

            if not service_result["justified"]:
                all_justified = False
                warnings.append(service_result["reason"])

        # Determine overall status
        if all_justified:
            status = "VALID"
            notes = "All services medically justified"
        elif any(r["justified"] for r in validation_results):
            status = "PARTIALLY_VALID"
            notes = f"Some services not justified: {'; '.join(warnings)}"
        else:
            status = "INVALID"
            notes = f"No medical justification found: {'; '.join(warnings)}"

        return {
            "status": status,
            "notes": notes,
            "services_validated": validation_results,
            "all_justified": all_justified,
            "warnings": warnings,
            "validated_at": datetime.now().isoformat()
        }

    def _get_applicable_rules(self, service_category: str, diagnosis_codes: List[str]) -> List[str]:
        """Get applicable medical necessity rules based on service category and diagnosis."""
        rules = []

        # Map service category to rule set
        category_mapping = {
            "IP": "IP_ADMISSION",
            "Inpatient": "IP_ADMISSION",
            "ER": "ER_VISIT",
            "Emergency": "ER_VISIT",
            "OP": "IMAGING",
            "Outpatient": "IMAGING",
            "Surgery": "SURGERY",
            "Pharmacy": "MEDICATION",
            "Lab": "LABORATORY",
            "Radiology": "IMAGING",
            "Physiotherapy": "PHYSIOTHERAPY"
        }

        if service_category in category_mapping:
            rules.append(category_mapping[service_category])

        # Add rules based on ICD-10 codes
        for code in diagnosis_codes:
            first_char = code[0].upper() if code else ""
            if first_char in self.ICD_SERVICE_MAPPING:
                rules.extend(self.ICD_SERVICE_MAPPING[first_char])

        return list(set(rules))  # Remove duplicates

    def _validate_single_service(self, service: str, applicable_rules: List[str],
                                  documentation: List[str], clinical_notes: str) -> Dict:
        """Validate medical justification for a single service."""
        service_upper = service.upper()

        # Check if service matches any applicable rule
        matched_rule = None
        for rule_name in applicable_rules:
            if rule_name in service_upper or service_upper in rule_name:
                matched_rule = rule_name
                break

        if not matched_rule:
            # Default check - look for any supporting documentation
            return self._default_validation(service, documentation, clinical_notes)

        # Get requirements for matched rule
        rule = self.MEDICAL_NECESSITY_RULES.get(matched_rule, {})
        required_docs = rule.get("required_documentation", [])
        valid_indications = rule.get("valid_indications", [])

        # Check documentation
        docs_present = [doc for doc in required_docs if doc in documentation]
        docs_missing = [doc for doc in required_docs if doc not in documentation]

        # Check clinical notes for valid indications
        notes_lower = clinical_notes.lower()
        indications_found = [ind for ind in valid_indications if ind.lower().replace("_", " ") in notes_lower]

        # Determine justification
        justified = True
        reason = ""

        if len(docs_missing) > len(required_docs) / 2:
            justified = False
            reason = f"Missing critical documentation: {', '.join(docs_missing)}"
        elif not indications_found and required_docs:
            justified = False
            reason = f"No clinical indication found for {service}"
        elif docs_missing:
            justified = True
            reason = f"Service justified but missing: {', '.join(docs_missing)}"
        else:
            justified = True
            reason = f"Service medically justified with proper documentation"

        return {
            "service": service,
            "justified": justified,
            "reason": reason,
            "matched_rule": matched_rule,
            "documentation_present": docs_present,
            "documentation_missing": docs_missing,
            "clinical_indications_found": indications_found
        }

    def _default_validation(self, service: str, documentation: List[str],
                            clinical_notes: str) -> Dict:
        """Default validation when no specific rule matches."""
        # Check if there's any documentation supporting the service
        has_any_doc = len(documentation) > 0
        has_clinical_note = len(clinical_notes) > 20  # Minimum meaningful note

        if has_any_doc or has_clinical_note:
            return {
                "service": service,
                "justified": True,
                "reason": "Service supported by available documentation/notes",
                "matched_rule": "DEFAULT",
                "documentation_present": documentation,
                "documentation_missing": [],
                "clinical_indications_found": []
            }
        else:
            return {
                "service": service,
                "justified": False,
                "reason": "Insufficient documentation to justify service",
                "matched_rule": "DEFAULT",
                "documentation_present": [],
                "documentation_missing": ["Any supporting documentation"],
                "clinical_indications_found": []
            }


# ─────────────────────────────────────────────
#  CONVENIENCE FUNCTION
# ─────────────────────────────────────────────

def validate_medical_justification(claim_data: Dict) -> Dict:
    """
    Convenience function to validate medical justification.
    
    Args:
        claim_data: Dict with diagnosis_codes, services, documentation, service_category
    
    Returns:
        Dict with validation results
    """
    validator = MedicalJustificationValidator()
    return validator.validate_justification(claim_data)


# ─────────────────────────────────────────────
#  STANDALONE TEST
# ─────────────────────────────────────────────

if __name__ == "__main__":
    import json

    # Test case 1: Valid inpatient claim
    test_claim_1 = {
        "diagnosis_codes": ["S72.0", "M79.3"],
        "services": ["IP_ADMISSION", "SURGERY", "MEDICATION"],
        "documentation": [
            "admission_order",
            "physician_assessment",
            "medical_necessity_statement",
            "surgical_consent",
            "pre_op_assessment",
            "prescription"
        ],
        "service_category": "IP",
        "clinical_notes": "Patient admitted for acute hip fracture requiring surgical intervention. Failed conservative treatment. Post-op care required."
    }

    result_1 = validate_medical_justification(test_claim_1)
    print("Test 1 - Valid Inpatient Claim:")
    print(json.dumps(result_1, indent=2))

    # Test case 2: Invalid claim (missing documentation)
    test_claim_2 = {
        "diagnosis_codes": ["J06.9"],
        "services": ["IP_ADMISSION"],
        "documentation": [],
        "service_category": "IP",
        "clinical_notes": "Patient with common cold"
    }

    result_2 = validate_medical_justification(test_claim_2)
    print("\nTest 2 - Invalid Claim (missing docs):")
    print(json.dumps(result_2, indent=2))
