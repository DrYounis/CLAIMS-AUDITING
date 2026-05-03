import { z } from "zod";

export const NPHIESResultSchema = z.object({
  status: z.enum(["FOUND", "NOT_FOUND", "ERROR"]),
  bundleId: z.string(),
  claimStatus: z.string().nullable(),
  approvalNumber: z.string().nullable(),
  admissionDate: z.string().nullable(),
  dischargeDate: z.string().nullable(),
  fileNumber: z.string().nullable(),
  patientId: z.string().nullable(),
  patientName: z.string().nullable(),
  coverageStart: z.string().nullable(),
  coverageEnd: z.string().nullable(),
  coverageActive: z.boolean().nullable(),
  attachmentsCount: z.number().default(0),
  rawStatus: z.string().nullable(),
  error: z.string().nullable().default(null),
});

export type NPHIESResult = z.infer<typeof NPHIESResultSchema>;

export const MedicalJustificationResultSchema = z.object({
  status: z.enum(["VALID", "PARTIALLY_VALID", "INVALID"]),
  serviceCategory: z.string(),
  itemCode: z.string().nullable(),
  icd10Match: z.boolean(),
  missingDocumentation: z.array(z.string()),
  notes: z.string(),
  appliedRules: z.array(z.string()),
});

export type MedicalJustificationResult = z.infer<
  typeof MedicalJustificationResultSchema
>;

export const PDFAnalysisResultSchema = z.object({
  fileName: z.string(),
  status: z.enum(["PARSED", "EMPTY", "ERROR"]),
  patientName: z.string().nullable(),
  patientId: z.string().nullable(),
  admissionDate: z.string().nullable(),
  dischargeDate: z.string().nullable(),
  diagnoses: z.array(z.string()),
  procedures: z.array(z.string()),
  medications: z.array(z.string()),
  isSigned: z.boolean().nullable(),
  rawText: z.string().nullable(),
  error: z.string().nullable().default(null),
});

export type PDFAnalysisResult = z.infer<typeof PDFAnalysisResultSchema>;

export const EnrichedClaimSchema = z.object({
  bundleId: z.string(),
  nationalId: z.string(),
  provider: z.string().nullable(),
  serviceCategory: z.string().nullable(),
  itemCode: z.string().nullable(),
  itemDescription: z.string().nullable(),
  qtyClaimed: z.string().nullable(),
  qtyApproved: z.string().nullable(),
  netApproved: z.string().nullable(),
  icd10Code: z.string().nullable(),
  admissionDate: z.string().nullable(),
  dischargeDate: z.string().nullable(),
  nphiesStatus: z.enum(["FOUND", "NOT_FOUND", "ERROR", "PENDING"]).nullable(),
  nphiesAdmissionDate: z.string().nullable(),
  nphiesDischargeDate: z.string().nullable(),
  nphiesFileNumber: z.string().nullable(),
  nphiesCoverageActive: z.string().nullable(),
  nphiesApprovalNumber: z.string().nullable(),
  nphiesAttachmentsCount: z.string().nullable(),
  pdfDiagnoses: z.string().nullable(),
  pdfProcedures: z.string().nullable(),
  pdfMedications: z.string().nullable(),
  pdfPatientName: z.string().nullable(),
  pdfStatus: z.string().nullable(),
  medicalStatus: z.string().nullable(),
  medicalNotes: z.string().nullable(),
  finalDecision: z.enum(["APPROVED", "REJECTED", "PENDING"]),
  decisionReason: z.string(),
});

export type EnrichedClaim = z.infer<typeof EnrichedClaimSchema>;

export interface ClaimRow {
  rowNumber: number;
  bundleId: string;
  nationalId: string;
  provider: string;
  serviceCategory: string;
  itemCode: string;
  itemDescription: string;
  qtyClaimed: string;
  qtyApproved: string;
  netApproved: string;
  icd10Code: string;
  admissionDate: string;
  dischargeDate: string;
  reasonCode: string;
  reasonDesc: string;
  doctorRemark: string;
  guid: string;
}

export interface ParsedExcel {
  rows: ClaimRow[];
  uniqueBundles: Map<string, ClaimRow[]>;
  uniqueIqamas: Map<string, ClaimRow[]>;
  totalRows: number;
  columnNames: Record<string, number>;
}

export interface AuditStats {
  totalProcessed: number;
  approved: number;
  rejected: number;
  pending: number;
  nphiesFound: number;
  nphiesNotFound: number;
  nphiesError: number;
  durationMs: number;
}
