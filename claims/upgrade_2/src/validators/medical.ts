import { MedicalJustificationResult } from "../types";

const SERVICE_RULES: Record<
  string,
  { requiredDocs: string[]; validIndications: string[] }
> = {
  IP_ADMISSION: {
    requiredDocs: ["admission_order", "physician_assessment", "medical_necessity_statement"],
    validIndications: ["acute_condition", "surgery_required", "intensive_monitoring", "isolation_needed", "severe_symptoms"],
  },
  ER_VISIT: {
    requiredDocs: ["triage_assessment", "emergency_physician_note"],
    validIndications: ["emergency_condition", "acute_pain", "trauma", "life_threatening", "urgent_intervention"],
  },
  IMAGING: {
    requiredDocs: ["referral_from_physician", "clinical_indication", "prior_conservative_treatment"],
    validIndications: ["diagnostic_uncertainty", "treatment_planning", "follow_up_required", "rule_out_serious_condition"],
  },
  LABORATORY: {
    requiredDocs: ["lab_request", "clinical_indication"],
    validIndications: ["diagnostic_workup", "monitoring_treatment", "baseline_assessment", "follow_up_test"],
  },
  SURGERY: {
    requiredDocs: ["surgical_consent", "pre_op_assessment", "anesthesia_clearance", "medical_necessity_statement"],
    validIndications: ["failed_conservative_treatment", "acute_surgical_condition", "cancer_resection", "trauma_repair", "functional_improvement"],
  },
  MEDICATION: {
    requiredDocs: ["prescription", "diagnosis_supporting_medication", "dosage_justification"],
    validIndications: ["acute_treatment", "chronic_condition_management", "post_op_care", "infection_treatment", "pain_management"],
  },
  PHYSIOTHERAPY: {
    requiredDocs: ["referral", "treatment_plan", "progress_notes"],
    validIndications: ["post_op_rehabilitation", "injury_recovery", "chronic_pain_management", "functional_restoration"],
  },
};

const ICD_SERVICE_MAPPING: Record<string, string[]> = {
  S: ["SURGERY", "IMAGING", "LABORATORY", "MEDICATION"],
  I: ["IMAGING", "LABORATORY", "MEDICATION", "IP_ADMISSION"],
  J: ["IMAGING", "LABORATORY", "MEDICATION", "IP_ADMISSION"],
  K: ["IMAGING", "LABORATORY", "MEDICATION", "SURGERY"],
  M: ["IMAGING", "LABORATORY", "MEDICATION", "PHYSIOTHERAPY"],
  C: ["SURGERY", "IMAGING", "LABORATORY", "MEDICATION"],
  O: ["IP_ADMISSION", "IMAGING", "LABORATORY", "MEDICATION"],
  E: ["LABORATORY", "MEDICATION", "IP_ADMISSION"],
};

const CATEGORY_MAP: Record<string, string> = {
  IP: "IP_ADMISSION",
  Inpatient: "IP_ADMISSION",
  ER: "ER_VISIT",
  Emergency: "ER_VISIT",
  OP: "IMAGING",
  Outpatient: "IMAGING",
  Surgery: "SURGERY",
  Pharmacy: "MEDICATION",
  Lab: "LABORATORY",
  Radiology: "IMAGING",
  Physiotherapy: "PHYSIOTHERAPY",
};

const HIGH_COST_MED_THRESHOLD = 350;

export function validateMedicalJustification(
  serviceCategory: string,
  itemCode: string,
  icd10Code: string,
  itemDescription: string,
  netApproved: string,
): MedicalJustificationResult {
  const rules = getApplicableRules(serviceCategory, icd10Code);
  const docs: string[] = [];
  const clinicalNotes = itemDescription.toLowerCase();

  const appliedRules: string[] = [];
  const missingDocs: string[] = [];
  let status: "VALID" | "PARTIALLY_VALID" | "INVALID" = "VALID";
  const notes: string[] = [];

  for (const ruleName of rules) {
    const rule = SERVICE_RULES[ruleName];
    if (!rule) continue;
    appliedRules.push(ruleName);

    const docsPresent = rule.requiredDocs.filter((d) => docs.includes(d));
    const docsMissing = rule.requiredDocs.filter((d) => !docs.includes(d));
    missingDocs.push(...docsMissing);

    const indicationsFound = rule.validIndications.filter((ind) =>
      clinicalNotes.includes(ind.toLowerCase().replace(/_/g, " ")),
    );

    if (docsMissing.length > rule.requiredDocs.length / 2) {
      status = "INVALID";
      notes.push(`Missing critical documentation for ${ruleName}: ${docsMissing.join(", ")}`);
    } else if (indicationsFound.length === 0 && rule.requiredDocs.length > 0) {
      if (status === "VALID") status = "PARTIALLY_VALID";
      notes.push(`No clinical indication found for ${ruleName}`);
    } else if (docsMissing.length > 0) {
      notes.push(`${ruleName}: justified but missing ${docsMissing.join(", ")}`);
    } else {
      notes.push(`${ruleName}: medically justified`);
    }
  }

  if (itemDescription.toLowerCase().includes("cosmetic") || itemDescription.toLowerCase().includes("elective")) {
    status = "INVALID";
    notes.push("Service appears cosmetic/elective - not covered under CCHI");
  }

  const netNum = parseFloat(netApproved) || 0;
  if (serviceCategory === "Pharmacy" && netNum > HIGH_COST_MED_THRESHOLD) {
    notes.push(`High-cost medication (${netNum} SAR) exceeds 350 SAR threshold`);
    if (status === "VALID") status = "PARTIALLY_VALID";
  }

  if (appliedRules.length === 0) {
    if (icd10Code && serviceCategory) {
      return {
        status: "VALID",
        serviceCategory,
        itemCode: itemCode || null,
        icd10Match: true,
        missingDocumentation: [],
        notes: `Service category '${serviceCategory}' with ICD-10 '${icd10Code}' present`,
        appliedRules: ["DEFAULT"],
      };
    }
    return {
      status: "PARTIALLY_VALID",
      serviceCategory,
      itemCode: itemCode || null,
      icd10Match: false,
      missingDocumentation: ["Supporting documentation"],
      notes: "Unable to determine medical necessity - insufficient data",
      appliedRules: [],
    };
  }

  return {
    status,
    serviceCategory,
    itemCode: itemCode || null,
    icd10Match: icd10Code.length > 0,
    missingDocumentation: [...new Set(missingDocs)],
    notes: notes.join("; "),
    appliedRules,
  };
}

function getApplicableRules(
  serviceCategory: string,
  icd10Code: string,
): string[] {
  const rules = new Set<string>();

  const mapped = CATEGORY_MAP[serviceCategory];
  if (mapped) rules.add(mapped);

  if (icd10Code) {
    const firstChar = icd10Code[0].toUpperCase();
    const mappedServices = ICD_SERVICE_MAPPING[firstChar];
    if (mappedServices) {
      for (const s of mappedServices) rules.add(s);
    }
  }

  return [...rules];
}
