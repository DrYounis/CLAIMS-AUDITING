import { format } from "@fast-csv/format";
import fs from "fs";
import path from "path";
import { EnrichedClaim, AuditStats } from "./types";
import { logger } from "./logger";

export async function writeCsv(
  enrichedClaims: EnrichedClaim[],
  stats: AuditStats,
  inputPath: string,
): Promise<string> {
  const timestamp = new Date().toISOString().replace(/[:.]/g, "-").slice(0, 19);
  const baseName = path.basename(inputPath, path.extname(inputPath));
  const fileName = `AUDITED_${baseName}_${timestamp}.csv`;
  const outputPath = path.join("output", fileName);

  fs.mkdirSync("output", { recursive: true });

  const csvStream = fs.createWriteStream(outputPath, { encoding: "utf8" });

  csvStream.write("\uFEFF");

  const headers = [
    "Bundle_ID",
    "National_ID",
    "Provider",
    "Service_Category",
    "Item_Code",
    "Item_Description",
    "Qty_Claimed",
    "Qty_Approved",
    "Net_Approved",
    "ICD10_Code",
    "Original_Admission_Date",
    "Original_Discharge_Date",
    "NPHIES_Status",
    "NPHIES_Admission_Date",
    "NPHIES_Discharge_Date",
    "NPHIES_File_Number",
    "NPHIES_Coverage_Active",
    "NPHIES_Approval_Number",
    "NPHIES_Attachments_Count",
    "PDF_Diagnoses",
    "PDF_Procedures",
    "PDF_Medications",
    "PDF_Patient_Name",
    "PDF_Status",
    "Medical_Justification_Status",
    "Medical_Justification_Notes",
    "Final_Decision",
    "Decision_Reason",
  ];

  const csvFormatter = format({
    headers,
    includeEndRowDelimiter: true,
    writeBOM: false,
    alwaysWriteHeaders: true,
  });

  csvFormatter.pipe(csvStream);

  for (const claim of enrichedClaims) {
    csvFormatter.write({
      Bundle_ID: claim.bundleId,
      National_ID: claim.nationalId,
      Provider: claim.provider,
      Service_Category: claim.serviceCategory,
      Item_Code: claim.itemCode,
      Item_Description: claim.itemDescription,
      Qty_Claimed: claim.qtyClaimed,
      Qty_Approved: claim.qtyApproved,
      Net_Approved: claim.netApproved,
      ICD10_Code: claim.icd10Code,
      Original_Admission_Date: claim.admissionDate,
      Original_Discharge_Date: claim.dischargeDate,
      NPHIES_Status: claim.nphiesStatus,
      NPHIES_Admission_Date: claim.nphiesAdmissionDate,
      NPHIES_Discharge_Date: claim.nphiesDischargeDate,
      NPHIES_File_Number: claim.nphiesFileNumber,
      NPHIES_Coverage_Active: claim.nphiesCoverageActive,
      NPHIES_Approval_Number: claim.nphiesApprovalNumber,
      NPHIES_Attachments_Count: claim.nphiesAttachmentsCount,
      PDF_Diagnoses: claim.pdfDiagnoses,
      PDF_Procedures: claim.pdfProcedures,
      PDF_Medications: claim.pdfMedications,
      PDF_Patient_Name: claim.pdfPatientName,
      PDF_Status: claim.pdfStatus,
      Medical_Justification_Status: claim.medicalStatus,
      Medical_Justification_Notes: claim.medicalNotes,
      Final_Decision: claim.finalDecision,
      Decision_Reason: claim.decisionReason,
    });
  }

  csvFormatter.end();

  await new Promise<void>((resolve, reject) => {
    csvStream.on("finish", resolve);
    csvStream.on("error", reject);
  });

  const durationMin = (stats.durationMs / 60000).toFixed(1);

  logger.info("\n" + "=".repeat(70));
  logger.info("  AUDIT COMPLETE");
  logger.info("=".repeat(70));
  logger.info(`  Input file        : ${inputPath}`);
  logger.info(`  Total rows        : ${stats.totalProcessed}`);
  logger.info(`  Approved          : ${stats.approved} (${pct(stats.approved, stats.totalProcessed)}%)`);
  logger.info(`  Rejected          : ${stats.rejected} (${pct(stats.rejected, stats.totalProcessed)}%)`);
  logger.info(`  Pending           : ${stats.pending} (${pct(stats.pending, stats.totalProcessed)}%)`);
  logger.info(`  NPHIES found      : ${stats.nphiesFound} / ${stats.nphiesFound + stats.nphiesNotFound + stats.nphiesError}`);
  logger.info(`  Duration          : ${durationMin} minutes`);
  logger.info(`  Output file       : ${outputPath}`);
  logger.info("=".repeat(70) + "\n");

  return outputPath;
}

function pct(n: number, total: number): string {
  if (total === 0) return "0.0";
  return ((n / total) * 100).toFixed(1);
}
