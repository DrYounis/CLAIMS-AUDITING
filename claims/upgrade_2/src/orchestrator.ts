import { parseExcel } from "./excel/parser";
import { NPHIESValidator } from "./validators/nphies";
import { validateMedicalJustification } from "./validators/medical";
import { writeCsv } from "./csv-output";
import { EnrichedClaim, AuditStats, PDFAnalysisResult } from "./types";
import { consoleLogger } from "./logger";
import { config } from "./config";

export interface OrchestratorOptions {
  excelPath: string;
  headless?: boolean;
  limit?: number;
  dryRun?: boolean;
  skipPdf?: boolean;
}

export class Orchestrator {
  private nphies: NPHIESValidator | null = null;
  private nphiesResults = new Map<
    string,
    Awaited<ReturnType<NPHIESValidator["searchByBundleId"]>>
  >();
  private pdfResults = new Map<string, PDFAnalysisResult[]>();

  async run(options: OrchestratorOptions): Promise<void> {
    const startTime = Date.now();
    const dryRun = options.dryRun ?? false;
    const skipPdf = options.skipPdf ?? false;

    if (options.headless !== undefined) {
      config.browser.headless = options.headless;
    }

    consoleLogger.info("=".repeat(70));
    consoleLogger.info("  CLAIMS AUDIT v2.0 — NPHIES ONLY");
    consoleLogger.info("=".repeat(70));
    consoleLogger.info(`  Excel file : ${options.excelPath}`);
    consoleLogger.info(`  Headless   : ${config.browser.headless}`);
    consoleLogger.info(`  Dry run    : ${dryRun}`);
    consoleLogger.info(`  Skip PDF   : ${skipPdf}`);
    consoleLogger.info("=".repeat(70));

    consoleLogger.info("\n[1/5] Parsing Excel file...");
    const parsed = await parseExcel(options.excelPath);

    let { rows, uniqueBundles } = parsed;
    consoleLogger.info(
      `  ${parsed.totalRows} rows, ${uniqueBundles.size} unique bundles`,
    );

    if (options.limit && options.limit > 0) {
      const limitedKeys = [...uniqueBundles.keys()].slice(0, options.limit);
      const limitedRows: typeof rows = [];
      const limitedBundles = new Map<string, typeof rows[0][]>();
      for (const key of limitedKeys) {
        const group = uniqueBundles.get(key)!;
        limitedBundles.set(key, group);
        limitedRows.push(...group);
      }
      rows = limitedRows;
      uniqueBundles = limitedBundles;
      consoleLogger.info(`  Limited to ${options.limit} bundles`);
    }

    const nphiesStatuses = { found: 0, notFound: 0, error: 0 };
    let pdfsAnalyzed = 0;

    if (!dryRun) {
      this.nphies = new NPHIESValidator();

      consoleLogger.info("\n[2/5] Launching NPHIES browser...");
      await this.nphies.launch();

      consoleLogger.info("[3/5] Logging into NPHIES portal...");
      await this.nphies.login();

      consoleLogger.info(
        `\n[4/5] Validating ${uniqueBundles.size} bundles on NPHIES...`,
      );
      let bundleIdx = 0;
      for (const [bundleKey, group] of uniqueBundles) {
        bundleIdx++;
        const row = group[0];
        const lookupId = row.bundleId || row.guid;

        if (!lookupId) {
          for (const r of group) {
            this.nphiesResults.set(r.rowNumber.toString(), {
              status: "NOT_FOUND",
              bundleId: "",
              claimStatus: null,
              approvalNumber: null,
              admissionDate: null,
              dischargeDate: null,
              fileNumber: null,
              patientId: null,
              patientName: null,
              coverageStart: null,
              coverageEnd: null,
              coverageActive: null,
              attachmentsCount: 0,
              rawStatus: null,
              error: "No Bundle ID or GUID available",
            });
          }
          continue;
        }

        try {
          const result = await this.nphies.searchByBundleId(lookupId);
          for (const r of group) {
            this.nphiesResults.set(r.rowNumber.toString(), result);
          }
          if (result.status === "FOUND") nphiesStatuses.found++;
          else if (result.status === "NOT_FOUND") nphiesStatuses.notFound++;
          else nphiesStatuses.error++;
        } catch (e) {
          consoleLogger.warn(
            `  Bundle ${bundleIdx}/${uniqueBundles.size} [${lookupId}] error: ${e}`,
          );
          nphiesStatuses.error++;
          for (const r of group) {
            this.nphiesResults.set(r.rowNumber.toString(), {
              status: "ERROR",
              bundleId: lookupId,
              claimStatus: null,
              approvalNumber: null,
              admissionDate: null,
              dischargeDate: null,
              fileNumber: null,
              patientId: null,
              patientName: null,
              coverageStart: null,
              coverageEnd: null,
              coverageActive: null,
              attachmentsCount: 0,
              rawStatus: null,
              error: String(e).slice(0, 150),
            });
          }
        }

        const cached = this.nphiesResults.get(row.rowNumber.toString());
        consoleLogger.info(
          `  Bundle ${bundleIdx}/${uniqueBundles.size} [${lookupId}] — ${cached?.status}`,
        );

        if (!skipPdf && cached?.status === "FOUND") {
          consoleLogger.info(`  Downloading attachments for ${lookupId}...`);
          const pdfs = await this.nphies.downloadAndAnalyzeAttachments(lookupId);
          this.pdfResults.set(row.rowNumber.toString(), pdfs);
          pdfsAnalyzed += pdfs.length;
          if (pdfs.length > 0) {
            consoleLogger.info(`  ${pdfs.length} PDF(s) analyzed`);
          }
        }
      }
    }

    consoleLogger.info(`\nPDFs analyzed: ${pdfsAnalyzed}`);
    consoleLogger.info("\n[5/5] Merging results and generating CSV...");
    const enriched: EnrichedClaim[] = [];

    for (const row of rows) {
      const nphRes = this.nphiesResults.get(row.rowNumber.toString());
      const pdfs = this.pdfResults.get(row.rowNumber.toString()) ?? [];

      const pdfSummary = this._summarizePdfs(pdfs);

      const medResult = validateMedicalJustification(
        row.serviceCategory,
        row.itemCode,
        row.icd10Code,
        row.itemDescription,
        row.netApproved,
      );

      const decision = this._decide(nphRes, medResult, pdfSummary);

      enriched.push({
        bundleId: row.bundleId || row.guid,
        nationalId: row.nationalId,
        provider: row.provider,
        serviceCategory: row.serviceCategory,
        itemCode: row.itemCode,
        itemDescription: row.itemDescription,
        qtyClaimed: row.qtyClaimed,
        qtyApproved: row.qtyApproved,
        netApproved: row.netApproved,
        icd10Code: row.icd10Code,
        admissionDate: row.admissionDate,
        dischargeDate: row.dischargeDate,
        nphiesStatus: nphRes?.status ?? "PENDING",
        nphiesAdmissionDate: nphRes?.admissionDate ?? null,
        nphiesDischargeDate: nphRes?.dischargeDate ?? null,
        nphiesFileNumber: nphRes?.fileNumber ?? null,
        nphiesCoverageActive:
          nphRes?.coverageActive === true
            ? "Yes"
            : nphRes?.coverageActive === false
              ? "No"
              : nphRes?.coverageActive === null
                ? "Unknown"
                : "N/A",
        nphiesApprovalNumber: nphRes?.approvalNumber ?? null,
        nphiesAttachmentsCount: nphRes?.attachmentsCount?.toString() ?? "0",
        pdfDiagnoses: pdfSummary.diagnoses,
        pdfProcedures: pdfSummary.procedures,
        pdfMedications: pdfSummary.medications,
        pdfPatientName: pdfSummary.patientName,
        pdfStatus: pdfSummary.summary,
        medicalStatus: medResult.status,
        medicalNotes: medResult.notes,
        finalDecision: decision.decision,
        decisionReason: decision.reason,
      });
    }

    if (this.nphies) {
      await this.nphies.close();
    }

    const durationMs = Date.now() - startTime;
    const stats: AuditStats = {
      totalProcessed: enriched.length,
      approved: enriched.filter((e) => e.finalDecision === "APPROVED").length,
      rejected: enriched.filter((e) => e.finalDecision === "REJECTED").length,
      pending: enriched.filter((e) => e.finalDecision === "PENDING").length,
      nphiesFound: nphiesStatuses.found,
      nphiesNotFound: nphiesStatuses.notFound,
      nphiesError: nphiesStatuses.error,
      durationMs,
    };

    const outputPath = await writeCsv(enriched, stats, options.excelPath);
    consoleLogger.info(`CSV written to: ${outputPath}`);
  }

  private _summarizePdfs(pdfs: PDFAnalysisResult[]): {
    diagnoses: string;
    procedures: string;
    medications: string;
    patientName: string | null;
    summary: string;
  } {
    if (pdfs.length === 0) {
      return {
        diagnoses: "",
        procedures: "",
        medications: "",
        patientName: null,
        summary: "No PDFs",
      };
    }

    const allDiagnoses = new Set<string>();
    const allProcedures = new Set<string>();
    const allMeds = new Set<string>();
    let patientName: string | null = null;
    let parsedCount = 0;
    let errorCount = 0;

    for (const pdf of pdfs) {
      if (pdf.status === "PARSED") parsedCount++;
      if (pdf.status === "ERROR") errorCount++;
      for (const d of pdf.diagnoses) allDiagnoses.add(d);
      for (const p of pdf.procedures) allProcedures.add(p);
      for (const m of pdf.medications) allMeds.add(m);
      if (!patientName && pdf.patientName) patientName = pdf.patientName;
    }

    return {
      diagnoses: [...allDiagnoses].join(", "),
      procedures: [...allProcedures].join(", "),
      medications: [...allMeds].join(", "),
      patientName,
      summary: `${parsedCount} parsed, ${errorCount} errors (${pdfs.length} total)`,
    };
  }

  private _decide(
    nph: Awaited<ReturnType<NPHIESValidator["searchByBundleId"]>> | undefined,
    med: { status: string; notes: string },
    pdf: { summary: string },
  ): { decision: "APPROVED" | "REJECTED" | "PENDING"; reason: string } {
    const reasons: string[] = [];
    let decision: "APPROVED" | "REJECTED" | "PENDING" = "APPROVED";

    if (!nph || nph.status === "NOT_FOUND") {
      decision = "REJECTED";
      reasons.push("Claim not found on NPHIES");
    } else if (nph.status === "ERROR") {
      decision = "PENDING";
      reasons.push(`NPHIES error: ${nph.error}`);
    } else if (nph.coverageActive === false) {
      decision = "REJECTED";
      reasons.push("NPHIES coverage is inactive/expired");
    }

    if (med.status === "INVALID") {
      decision = "REJECTED";
      reasons.push(`Medical justification invalid: ${med.notes}`);
    } else if (med.status === "PARTIALLY_VALID") {
      if (decision === "APPROVED") decision = "PENDING";
      reasons.push(`Partial medical justification: ${med.notes}`);
    }

    if (reasons.length === 0) {
      reasons.push("All validations passed");
    }

    return { decision, reason: reasons.join(" | ") };
  }
}
