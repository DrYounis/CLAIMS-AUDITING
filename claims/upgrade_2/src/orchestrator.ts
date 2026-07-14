import { parseExcel } from "./excel/parser";
import { NPHIESValidator } from "./validators/nphies";
import { validateMedicalJustification } from "./validators/medical";
import { analyzePdf, extractPdfText } from "./pdf-reader";
import { reviewDischargeReport } from "./ai-reviewer";
import { appendAuditResult, generateMasterHtml } from "./output/html-report";
import { writeAuditedExcel, AuditCellUpdate } from "./excel/output-writer";
import { logger } from "./logger";
import { config } from "./config";
import type { NPHIESResult, ClaimRow } from "./types";
import path from "path";
import fs from "fs";

export interface OrchestratorOptions {
  excelPath: string;
  headless?: boolean;
  limit?: number;
  dryRun?: boolean;
  skipPdf?: boolean;
  keepOpen?: boolean;
  downloadOnly?: boolean;
}

function delay(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms));
}

function prompt(msg: string): Promise<string> {
  process.stdout.write(msg);
  return new Promise((resolve) => {
    process.stdin.resume();
    process.stdin.once("data", (data) => {
      process.stdin.pause();
      resolve(data.toString().trim());
    });
  });
}

export class Orchestrator {
  private nphies: NPHIESValidator | null = null;

  async run(options: OrchestratorOptions): Promise<void> {
    const dryRun = options.dryRun ?? false;

    if (options.headless !== undefined) {
      config.browser.headless = options.headless;
    }

    logger.info("=".repeat(70));
    logger.info("  CLAIMS AUDIT v2.0 — STEP-BY-STEP TEST");
    logger.info("=".repeat(70));

    // Step 1: Read Excel
    logger.info("\n[1/4] Parsing Excel file...");
    const parsed = await parseExcel(options.excelPath);
    let { rows, uniqueBundles } = parsed;
    logger.info(`  ${parsed.totalRows} rows, ${uniqueBundles.size} unique GUIDs`);

    if (options.limit && options.limit > 0) {
      const keys = [...uniqueBundles.keys()].slice(0, options.limit);
      const limitedRows: typeof rows = [];
      const limitedBundles = new Map<string, typeof rows[0][]>();
      for (const key of keys) {
        const group = uniqueBundles.get(key)!;
        limitedBundles.set(key, group);
        limitedRows.push(...group);
      }
      rows = limitedRows;
      uniqueBundles = limitedBundles;
      logger.info(`  Limited to ${options.limit} GUID(s)`);
    }

    // Filter out already-audited rows (actualAdmDate already filled)
    const alreadyAudited = rows.filter(r => r.actualAdmDate && r.actualAdmDate.trim());
    const needsAudit = rows.filter(r => !r.actualAdmDate || !r.actualAdmDate.trim());
    logger.info(`  Already audited (L filled): ${alreadyAudited.length} rows`);
    logger.info(`  Needs audit (L blank): ${needsAudit.length} rows`);

    if (needsAudit.length === 0) {
      logger.info("\n  All rows already audited. Nothing to do.");
      return;
    }

    // Rebuild uniqueBundles from only the rows needing audit
    const auditBundles = new Map<string, typeof rows[0][]>();
    for (const row of needsAudit) {
      const guid = row.guid || row.bundleId;
      if (!guid) continue;
      const existing = auditBundles.get(guid) || [];
      existing.push(row);
      auditBundles.set(guid, existing);
    }
    uniqueBundles = auditBundles;
    rows = needsAudit;
    logger.info(`  Unique GUIDs to process: ${uniqueBundles.size}`);

    if (uniqueBundles.size === 0) {
      logger.info("\n  No GUIDs to process. All rows either audited or missing GUIDs.");
      return;
    }

    if (dryRun) {
      logger.info("\n[DRY RUN] Skipping browser.");
      return;
    }

    // Step 2: Launch browser
    this.nphies = new NPHIESValidator();
    logger.info("\n[2/4] Launching NPHIES browser...");
    await this.nphies.launch();

    // Step 3: Login
    logger.info("\n[3/4] Logging into NPHIES portal...");
    await this.nphies.login();

    // Give browser time to stabilize after login
    logger.info("\n  >> Waiting 10 seconds for page to stabilize...");
    await this.nphies!.waitForStable(10000);
    logger.info("  >> Login complete! Auto-starting search...");

    // Step 4: Search for each GUID
    logger.info("\n[4/5] Searching GUIDs on NPHIES...");
    const searchResults = new Map<string, NPHIESResult>();
    let guidIdx = 0;
    for (const [guidKey, group] of uniqueBundles) {
      guidIdx++;
      const row = group[0];
      const guid = row.guid || row.bundleId;

      if (!guid) {
        logger.warn(`  Skipping row ${row.rowNumber}: no GUID`);
        continue;
      }

      logger.info(`\n  GUID ${guidIdx}/${uniqueBundles.size}: ${guid}`);

      try {
        const result = await this.nphies!.searchByGuid(guid);
        searchResults.set(guidKey, result);
        logger.info(`  Result: ${result.status}`);
        if (result.admissionDate) logger.info(`  Admission: ${result.admissionDate}`);
        if (result.dischargeDate) logger.info(`  Discharge: ${result.dischargeDate}`);
        if (result.fileNumber) logger.info(`  File #: ${result.fileNumber}`);
        if (result.downloadedDocs.length > 0) {
          logger.info(`  Medical docs: ${result.downloadedDocs.length}`);
        }
      } catch (e) {
        logger.warn(`  Search error: ${e}`);
      }

      if (guidIdx < uniqueBundles.size) {
        await delay(3000); // brief pause between GUIDs
      }
    }

    // ---- Step 5: Audit Processing & Excel Output ----
    logger.info("\n[5/5] Processing audit results...");

    const updates: AuditCellUpdate[] = [];
    const outputDir = path.join(process.cwd(), "output");
    fs.mkdirSync(outputDir, { recursive: true });

    // ----- 5a: Visa Logic -----
    logger.info("\n  --- VISA CHECK ---");
    // Group rows by nationality ID
    const byNationalId = new Map<string, ClaimRow[]>();
    for (const row of rows) {
      if (!row.nationalId) continue;
      const existing = byNationalId.get(row.nationalId) || [];
      existing.push(row);
      byNationalId.set(row.nationalId, existing);
    }

    let needsVisaColumn = false;
    const visaNotes = new Map<number, string>(); // excelRow -> visa note
    const nationalityGuidCounts: { natId: string; guidCount: number; rows: number[] }[] = [];

    for (const [natId, natRows] of byNationalId) {
      const uniqueGuids = new Set(natRows.map(r => r.guid || r.bundleId).filter(Boolean));
      if (uniqueGuids.size >= 2) {
        needsVisaColumn = true;
        nationalityGuidCounts.push({
          natId,
          guidCount: uniqueGuids.size,
          rows: natRows.map(r => r.rowNumber),
        });
        logger.info(`  Nationality ID ${natId}: ${uniqueGuids.size} GUIDs → needs visa check`);

        for (const row of natRows) {
          // Check if GMS Visa # (column 42) is filled — check original Excel
          const visaCell = row.rowNumber; // We'll check via Excel later
          // For now, mark for visa creation
          const guid = row.guid || row.bundleId;
          visaNotes.set(row.rowNumber, `GUID: ${guid} — Send for visa creation`);
        }
      }
    }

    let insertColumn: { afterColumn: number; header: string } | undefined;
    if (needsVisaColumn) {
      insertColumn = { afterColumn: 42, header: "Visa Creation Status" };
      logger.info("  Visa Creation column will be inserted after column 42 (GMS Visa #).");
    }

    // ----- 5b: Medical Audit per claim row -----
    logger.info("\n  --- MEDICAL AUDIT PER ROW ---");

    for (const row of rows) {
      const guid = row.guid || row.bundleId;
      const result = guid ? searchResults.get(guid) : undefined;

      // Medical File Number — column J (10)
      if (result?.fileNumber) {
        updates.push({ excelRow: row.rowNumber, column: 10, value: result.fileNumber });
        logger.info(`  Row ${row.rowNumber}: Medical File # → ${result.fileNumber}`);
      }

      // Actual Admission Date — column L (12)
      if (result?.admissionDate) {
        updates.push({ excelRow: row.rowNumber, column: 12, value: result.admissionDate });
        logger.info(`  Row ${row.rowNumber}: Admission Date → ${result.admissionDate} (was ${row.admissionDate || "empty"})`);
      }

      // Discharge Date — column N (14): correct if wrong
      if (result?.dischargeDate && result.dischargeDate !== row.dischargeDate) {
        updates.push({ excelRow: row.rowNumber, column: 14, value: result.dischargeDate });
        logger.info(`  Row ${row.rowNumber}: Discharge Date corrected → ${result.dischargeDate} (was ${row.dischargeDate})`);
      }

      // Analyze PDFs for this GUID — download ALL, find medical data
      let deathConfirmed = false;
      const allDiagnoses: string[] = [];
      const allProcedures: string[] = [];
      let pdfMedicalData = "";

      if (result?.downloadedDocs && result.downloadedDocs.length > 0) {
        for (const docPath of result.downloadedDocs) {
          try {
            const analysis = await analyzePdf(docPath);
            allDiagnoses.push(...analysis.diagnoses);
            allProcedures.push(...analysis.procedures);
            pdfMedicalData += (analysis.rawText || "") + " ";

            // Check for death indicators
            const rawLower = (analysis.rawText || "").toLowerCase();
            if (
              rawLower.includes("deceased") || rawLower.includes("expired") ||
              rawLower.includes("death") || rawLower.includes("died") ||
              rawLower.includes("وفاة") || rawLower.includes("متوفي")
            ) {
              deathConfirmed = true;
            }
          } catch (e) {
            logger.warn(`  Row ${row.rowNumber}: PDF analysis failed: ${e}`);
          }
        }

        // Cross-reference PDF data against Excel claim
        const pdfLower = pdfMedicalData.toLowerCase();
        const excelIcd = row.icd10Code.toLowerCase();
        const excelDesc = row.itemDescription.toLowerCase();
        const excelItemCode = row.itemCode.toLowerCase();

        const icdInPdf = excelIcd ? pdfLower.includes(excelIcd) : false;
        const descInPdf = excelDesc.length > 2 ? pdfLower.includes(excelDesc.slice(0, 10)) : false;

        if (allDiagnoses.length > 0 || allProcedures.length > 0) {
          logger.info(`  Row ${row.rowNumber}: PDF data — Dx: [${allDiagnoses.join(", ")}], Proc: [${allProcedures.join(", ")}]`);
        }
        if (excelIcd) {
          logger.info(`  Row ${row.rowNumber}: ICD-10 '${row.icd10Code}' ${icdInPdf ? '✅ found in PDF' : '⚠️ NOT in PDF'}`);
        }
      }

      // Death detection — column AQ (43)
      if (deathConfirmed) {
        updates.push({ excelRow: row.rowNumber, column: 43, value: "death" });
        logger.info(`  Row ${row.rowNumber}: DEATH confirmed → marked in column AQ`);
      }

      // Medical Justification → Qty Approved & Rejection Reason
      const medResult = validateMedicalJustification(
        row.serviceCategory,
        row.itemCode,
        row.icd10Code,
        row.itemDescription,
        row.netApproved,
      );

      const qtyApprovedNum = parseFloat(row.qtyApproved) || 0;

      if (medResult.status === "INVALID" && qtyApprovedNum > 0) {
        // Adjust Qty Approved to 0 — column AH (34)
        updates.push({ excelRow: row.rowNumber, column: 34, value: 0 });
        // Write rejection reason — column AL (38)
        const reason = `Medically not justified: ${medResult.notes}`;
        updates.push({ excelRow: row.rowNumber, column: 38, value: reason });
        logger.info(`  Row ${row.rowNumber}: ❌ INVALID — Qty Approved → 0, Reason: ${medResult.notes}`);
      } else if (medResult.status === "PARTIALLY_VALID") {
        // Adjust Qty Approved — column AH (34): reduce by 50% as partial
        const adjusted = Math.round(qtyApprovedNum * 0.5);
        updates.push({ excelRow: row.rowNumber, column: 34, value: adjusted });
        const reason = `Partially justified: ${medResult.notes}`;
        updates.push({ excelRow: row.rowNumber, column: 38, value: reason });
        logger.info(`  Row ${row.rowNumber}: ⚠️ PARTIAL — Qty Approved → ${adjusted}, Reason: ${medResult.notes}`);
      } else {
        logger.info(`  Row ${row.rowNumber}: ✅ VALID — ${medResult.notes}`);
      }
    }

    // ----- 5c: Visa notes in new column -----
    if (insertColumn && visaNotes.size > 0) {
      for (const [excelRow, note] of visaNotes) {
        updates.push({ excelRow, column: 43, value: note }); // column 43 = inserted column position
      }
    }

    // ----- 5d: Write output Excel -----
    logger.info(`\n  Writing audited Excel with ${updates.length} cell updates...`);
    try {
      await writeAuditedExcel(updates, {
        sourcePath: options.excelPath,
        outputDir,
        insertColumn,
      });
      logger.info("  ✅ Audited Excel saved to output/");
    } catch (e) {
      logger.error(`  Excel write failed: ${e}`);
    }

    logger.info("\n========================================");
    logger.info("  DONE. Browser left open for inspection.");
    logger.info("========================================\n");

    if (options.keepOpen) {
      await prompt("\nPress Enter to close browser...");
    }
  }

  /**
   * Download all PDFs for all GUIDs in the Excel. Skips already-downloaded GUIDs.
   * Runs after login — uses warm session.
   */
  async downloadAllPdfs(excelPath: string, limit?: number): Promise<void> {
    // Parse Excel
    logger.info("\n========================================");
    logger.info("  BATCH PDF DOWNLOAD");
    logger.info("========================================");
    logger.info(`  Parsing Excel: ${excelPath}`);
    const { parseExcel } = require("./excel/parser");
    const parsed = await parseExcel(excelPath);
    
    let guids = [...new Set(parsed.rows.map((r: any) => r.guid || r.bundleId).filter(Boolean))] as string[];

    logger.info(`  ${guids.length} unique GUIDs in Excel`);

    // Check which GUIDs already have PDFs
    const DOWNLOAD_DIR = path.join(process.cwd(), "downloads");
    const alreadyDownloaded: string[] = [];
    const toDownload: string[] = [];

    for (const guid of guids) {
      const dir = path.join(DOWNLOAD_DIR, guid);
      if (fs.existsSync(dir)) {
        const pdfs = fs.readdirSync(dir).filter(f => f.endsWith(".pdf"));
        if (pdfs.length > 0) {
          alreadyDownloaded.push(guid);
          continue;
        }
      }
      toDownload.push(guid);
    }

    // Apply limit AFTER filtering — only count GUIDs that actually need downloading
    if (limit && limit > 0 && toDownload.length > limit) {
      toDownload.splice(limit);
    }

    logger.info(`  Already downloaded: ${alreadyDownloaded.length}`);
    logger.info(`  Need to download:   ${toDownload.length}`);

    if (toDownload.length === 0) {
      logger.info("\n  All PDFs already downloaded. Nothing to do.");
      return;
    }

    // Launch browser + login
    this.nphies = new NPHIESValidator();
    logger.info("\n  Launching browser...");
    await this.nphies.launch();
    logger.info("  Logging in...");
    await this.nphies.login();
    await this.nphies.waitForStable(10000);

    // Download each GUID
    let downloaded = 0;
    let failed = 0;
    let skipped = 0;
    const startTime = Date.now();

    for (let i = 0; i < toDownload.length; i++) {
      const guid = toDownload[i];
      const progress = `[${i + 1}/${toDownload.length}]`;
      
      logger.info(`\n${progress} GUID: ${guid}`);

      try {
        const result = await this.nphies.searchByGuid(guid);
        if (result.status === "FOUND") {
          downloaded++;
          const elapsed = ((Date.now() - startTime) / 1000).toFixed(0);
          logger.info(`${progress} ✅ Downloaded — ${downloaded} ok, ${failed} failed, ${skipped} skipped (${elapsed}s)`);
        } else if (result.status === "NOT_FOUND") {
          skipped++;
          logger.info(`${progress} ⚠️ Not found on NPHIES`);
        } else {
          failed++;
          logger.info(`${progress} ❌ Error: ${result.status}`);
        }
      } catch (e) {
        failed++;
        logger.info(`${progress} ❌ Exception: ${String(e).slice(0, 100)}`);
      }

      // Short delay between GUIDs
      await delay(1000);
    }

    const totalTime = ((Date.now() - startTime) / 1000).toFixed(0);
    logger.info("\n========================================");
    logger.info(`  DOWNLOAD COMPLETE — ${totalTime}s`);
    logger.info(`  ✅ Downloaded: ${downloaded}`);
    logger.info(`  ❌ Failed:     ${failed}`);
    logger.info(`  ⚠️ Skipped:    ${skipped}`);
    logger.info("========================================\n");
  }

  /** Run AI audit on all downloaded PDFs — no browser required */
  async auditAllPdfs(excelPath: string, limit?: number): Promise<void> {
    const { parseExcel } = require("./excel/parser");
    const OUTPUT_DIR = path.join(process.cwd(), "output", "output-1");
    fs.mkdirSync(OUTPUT_DIR, { recursive: true });

    logger.info("\n========================================");
    logger.info("  BATCH AI AUDIT");
    logger.info("========================================");

    // Parse Excel to get claim items and dates for each GUID
    logger.info(`  Parsing Excel: ${excelPath}`);
    const parsed = await parseExcel(excelPath);

    // Build a map: GUID → { items, admissionDate, dischargeDate, icd10 }
    const guidMap = new Map<string, { items: any[]; admissionDate: string; dischargeDate: string; icd10: string }>();
    for (const row of parsed.rows) {
      const guid = row.guid || row.bundleId;
      if (!guid) continue;
      if (!guidMap.has(guid)) {
        guidMap.set(guid, { items: [], admissionDate: row.admissionDate || "", dischargeDate: row.dischargeDate || "", icd10: row.icd10Code || row.primaryIcd || "" });
      }
      guidMap.get(guid)!.items.push({
        itemCode: row.itemCode, itemDescription: row.itemDescription,
        qtyApproved: row.qtyApproved ?? "1", netApproved: row.netApproved ?? "0",
      });
    }

    // Scan downloads for GUIDs with PDFs
    const DOWNLOAD_DIR = path.join(process.cwd(), "downloads");
    const guidsWithPdfs: string[] = [];
    if (fs.existsSync(DOWNLOAD_DIR)) {
      for (const entry of fs.readdirSync(DOWNLOAD_DIR)) {
        const dir = path.join(DOWNLOAD_DIR, entry);
        if (!fs.statSync(dir).isDirectory()) continue;
        const pdfs = fs.readdirSync(dir).filter(f => f.endsWith(".pdf"));
        if (pdfs.length > 0) guidsWithPdfs.push(entry);
      }
    }

    logger.info(`  GUIDs with PDFs: ${guidsWithPdfs.length}`);

    // Filter to GUIDs that exist in the Excel
    const toAudit = guidsWithPdfs.filter(g => guidMap.has(g));
    logger.info(`  GUIDs in Excel + have PDFs: ${toAudit.length}`);

    // Skip already audited (check NDJSON for existing entries)
    const ndjsonPath = path.join(OUTPUT_DIR, "audit-log.ndjson");
    const alreadyAudited = new Set<string>();
    if (fs.existsSync(ndjsonPath)) {
      const lines = fs.readFileSync(ndjsonPath, "utf-8").split("\n").filter(Boolean);
      for (const line of lines) {
        try {
          const entry = JSON.parse(line);
          if (entry.guid) alreadyAudited.add(entry.guid);
        } catch {}
      }
    }

    const pending = toAudit.filter(g => !alreadyAudited.has(g));
    logger.info(`  Already audited: ${alreadyAudited.size}`);
    logger.info(`  Pending: ${pending.length}`);

    // Apply limit
    let finalList = pending;
    if (limit && limit > 0 && finalList.length > limit) {
      finalList = finalList.slice(0, limit);
      logger.info(`  Limited to: ${limit}`);
    }

    if (finalList.length === 0) {
      logger.info("\n  Nothing to audit. All done.");
      return;
    }

    const runId = `batch-${new Date().toISOString().replace(/:/g, "-").slice(0, 19)}`;
    logger.info(`  Run ID: ${runId}`);
    logger.info(`  Processing ${finalList.length} claims...\n`);

    let done = 0;
    let ok = 0;
    let failed = 0;
    const startTime = Date.now();

    for (const guid of finalList) {
      done++;
      const progress = `[${done}/${finalList.length}]`;
      logger.info(`${progress} GUID: ${guid}`);

      const pdfDir = path.join(DOWNLOAD_DIR, guid);
      const pdfs = fs.readdirSync(pdfDir).filter(f => f.endsWith(".pdf"));
      const pdfPath = path.join(pdfDir, pdfs[0]);
      const mdPath = path.join(pdfDir, `${guid}.md`);

      try {
        // Extract PDF → MD
        const mdText = await extractPdfText(pdfPath);
        fs.writeFileSync(mdPath, mdText, "utf-8");
        logger.info(`  MD extracted: ${mdText.length} chars`);

        // Build claim rows
        const data = guidMap.get(guid)!;
        const claimRows = data.items.map((item: any, i: number) => ({
          rowNumber: i + 2,
          bundleId: guid,
          nationalId: "",
          provider: "",
          serviceCategory: "MOH",
          itemCode: item.itemCode,
          itemDescription: item.itemDescription,
          qtyClaimed: item.qtyApproved ?? "1",
          qtyApproved: item.qtyApproved ?? "1",
          netApproved: item.netApproved ?? "0",
          icd10Code: data.icd10,
          admissionDate: data.admissionDate,
          dischargeDate: data.dischargeDate,
          actualAdmDate: "",
          reasonCode: "",
          reasonDesc: "",
          doctorRemark: "",
          guid,
        }));

        // Run AI audit
        const result = await reviewDischargeReport(mdPath, claimRows);

        // Save result
        try {
          appendAuditResult(result, runId, guid, {
            admissionDate: data.admissionDate,
            dischargeDate: data.dischargeDate,
            icd10: data.icd10,
            items: data.items,
          }, OUTPUT_DIR);
        } catch (e) {
          logger.error(`  ❌ Failed to save audit result: ${String(e).slice(0, 200)}`);
        }

        ok++;
        const elapsed = ((Date.now() - startTime) / 1000).toFixed(0);
        logger.info(`  ✅ ${result.justification} — File #${result.fileNumber} — ${result.items.filter(i => i.justified).length}/${result.items.length} justified (${elapsed}s)`);
      } catch (e) {
        failed++;
        logger.error(`  ❌ ${String(e).slice(0, 150)}`);
      }
    }

    // Generate HTML report
    try {
      generateMasterHtml(OUTPUT_DIR, runId);
      logger.info("\n  HTML report generated.");
    } catch (e) {
      logger.error(`  HTML report generation failed: ${String(e).slice(0, 200)}`);
    }

    const totalTime = ((Date.now() - startTime) / 1000).toFixed(0);
    logger.info("\n========================================");
    logger.info(`  AUDIT COMPLETE — ${totalTime}s`);
    logger.info(`  Run ID: ${runId}`);
    logger.info(`  ✅ OK: ${ok}`);
    logger.info(`  ❌ Failed: ${failed}`);
    logger.info(`  Output: ${OUTPUT_DIR}`);
    logger.info("========================================\n");
  }
}
