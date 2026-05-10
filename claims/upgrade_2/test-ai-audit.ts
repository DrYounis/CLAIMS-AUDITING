/**
 * FULL AI AUDIT TEST — Single claim, offline (no browser needed).
 *
 * Reads PDF + Excel from `input /` folder, converts PDF to MD,
 * runs 5-dimension AI audit via DeepSeek, cross-validates against Excel,
 * writes structured results to `output/output-1/`.
 *
 * Usage:
 *   1. Place PDF + Excel in `input /` folder
 *   2. Update TARGET_GUID below to match the GUID in the PDF filename
 *   3. Run: npx tsx test-ai-audit.ts
 *
 * Output files:
 *   - output/output-1/audit-result.json  (full structured data)
 *   - output/output-1/audit-report.md    (human-readable summary)
 *   - input /<guid>-discharge.md         (cached PDF-to-MD conversion)
 */
import { parseExcel } from "./src/excel/parser";
import { extractPdfText } from "./src/pdf-reader";
import { reviewDischargeReport } from "./src/ai-reviewer";
import { appendAuditResult, generateMasterHtml } from "./src/output/html-report";
import { consoleLogger } from "./src/logger";
import fs from "fs";
import path from "path";

const INPUT_DIR = path.join(process.cwd(), "input "); // trailing space!
const OUTPUT_DIR = path.join(process.cwd(), "output", "output-1");
const PDF_FILE = "00000000-074a-5e2c-0000-019b8964f51e.pdf";
const EXCEL_FILE = "11821025  - 390548 - NPHIES Filled.xlsx";
const TARGET_GUID = "00000000-074a-5e2c-0000-019b8964f51e";

async function main() {
  const runId = `run-${new Date().toISOString().replace(/:/g, "-").slice(0, 19)}`;
  consoleLogger.info("=".repeat(60));
  consoleLogger.info(`  AI AUDIT TEST — ${runId}`);
  consoleLogger.info("=".repeat(60));

  fs.mkdirSync(OUTPUT_DIR, { recursive: true });

  // ── Step 1: Parse Excel ──
  consoleLogger.info("\n[1/5] Parsing Excel...");
  const excelPath = path.join(INPUT_DIR, EXCEL_FILE);
  if (!fs.existsSync(excelPath)) {
    consoleLogger.error(`Excel not found: ${excelPath}`);
    process.exit(1);
  }
  const parsed = await parseExcel(excelPath);
  consoleLogger.info(`  ${parsed.totalRows} rows, ${parsed.uniqueBundles.size} GUIDs`);

  // Find rows matching our GUID
  const guidRows = parsed.rows.filter(
    (r) => (r.guid || r.bundleId) === TARGET_GUID
  );
  if (guidRows.length === 0) {
    consoleLogger.error(`  GUID ${TARGET_GUID} not found in Excel!`);
    // Show available GUIDs
    const keys = [...parsed.uniqueBundles.keys()].slice(0, 5);
    consoleLogger.info(`  First 5 GUIDs in Excel: ${keys.join(", ")}`);
    process.exit(1);
  }

  consoleLogger.info(`  Found ${guidRows.length} row(s) for GUID ${TARGET_GUID}`);
  for (const row of guidRows) {
    consoleLogger.info(`  Row ${row.rowNumber}: ${row.itemDescription} | ICD-10: ${row.icd10Code} | Qty: ${row.qtyApproved}`);
  }

  // ── Step 2: PDF → MD ──
  consoleLogger.info("\n[2/5] Extracting PDF text...");
  const pdfPath = path.join(INPUT_DIR, PDF_FILE);
  if (!fs.existsSync(pdfPath)) {
    consoleLogger.error(`PDF not found: ${pdfPath}`);
    process.exit(1);
  }
  const mdPath = path.join(INPUT_DIR, TARGET_GUID + "-discharge.md");
  let mdText: string;
  if (fs.existsSync(mdPath)) {
    consoleLogger.info(`  Using cached MD: ${mdPath}`);
    mdText = fs.readFileSync(mdPath, "utf-8");
  } else {
    mdText = await extractPdfText(pdfPath);
    fs.writeFileSync(mdPath, mdText, "utf-8");
    consoleLogger.info(`  Saved MD: ${mdPath}`);
  }
  consoleLogger.info(`  MD text: ${mdText.length} chars`);

  // ── Step 3: AI Review ──
  consoleLogger.info("\n[3/5] Running AI review...");
  const aiResult = await reviewDischargeReport(mdPath, guidRows);

  // ── Step 4: Cross-validate against Excel ──
  consoleLogger.info("\n[4/5] Cross-validating AI vs Excel...");
  const excelRow = guidRows[0];

  consoleLogger.info("  --- Date Validation ---");
  const excelAdm = excelRow.admissionDate?.trim();
  const aiAdm = aiResult.admissionDate;
  const admMatch = excelAdm && aiAdm && excelAdm.includes(aiAdm.replace(/-/g, "/"));
  consoleLogger.info(`  Admission: Excel="${excelAdm || "N/A"}" | AI="${aiAdm || "N/A"}" → ${admMatch ? "✅ MATCH" : "⚠️ CHECK"}`);

  const excelDis = excelRow.dischargeDate?.trim();
  const aiDis = aiResult.dischargeDate;
  const disMatch = excelDis && aiDis && excelDis.includes(aiDis.replace(/-/g, "/"));
  consoleLogger.info(`  Discharge: Excel="${excelDis || "N/A"}" | AI="${aiDis || "N/A"}" → ${disMatch ? "✅ MATCH" : "⚠️ CHECK"}`);

  // File number — column J in Excel (we don't have it from the parser, but NPHIES lookup would have it)
  consoleLogger.info(`  File Number: AI="${aiResult.fileNumber || "N/A"}"`);
  consoleLogger.info(`  Visa Number: AI="${aiResult.visaNumber || "N/A"}"`);

  consoleLogger.info(`\n  --- LOS Validation ---`);
  consoleLogger.info(`  Category: ${aiResult.losCategory} | Days: ${aiResult.losDays} | Justified: ${aiResult.losJustified ?? "N/A"}`);

  if (aiResult.discrepancies.length > 0) {
    consoleLogger.info(`\n  --- Discrepancies (${aiResult.discrepancies.length}) ---`);
    for (const d of aiResult.discrepancies) {
      consoleLogger.info(`  ⚠️ ${d}`);
    }
  }

  consoleLogger.info(`\n  --- Medical Justification ---`);
  consoleLogger.info(`  Overall: ${aiResult.justification}`);
  const justifiedCount = aiResult.items.filter(i => i.justified).length;
  const rejectedCount = aiResult.items.filter(i => !i.justified).length;
  consoleLogger.info(`  Items: ${justifiedCount} ✅ justified, ${rejectedCount} ❌ rejected`);

  for (const item of aiResult.items) {
    consoleLogger.info(`    ${item.justified ? "✅" : "❌"} ${item.itemCode}: ${item.reason}`);
  }

  if (aiResult.notes) {
    consoleLogger.info(`\n  Auditor Notes: ${aiResult.notes}`);
  }

  // ── Step 5: Write output (NDJSON + HTML) ──
  consoleLogger.info("\n[5/5] Writing output...");

  // Build excel data for NDJSON
  const excelData = {
    admissionDate: excelAdm || null,
    dischargeDate: excelDis || null,
    icd10: excelRow.icd10Code,
    items: guidRows.map(r => ({
      itemCode: r.itemCode,
      itemDescription: r.itemDescription,
    })),
  };

  // Append to accumulative NDJSON
  const ndjsonPath = appendAuditResult(aiResult, runId, TARGET_GUID, excelData, OUTPUT_DIR);
  consoleLogger.info(`  ✅ Appended to ${ndjsonPath}`);

  // Generate/update master HTML
  const htmlPath = generateMasterHtml(OUTPUT_DIR, runId);
  consoleLogger.info(`  ✅ Master HTML: ${htmlPath}`);

  // Also save old formats for compatibility
  const legacyResult = {
    guid: TARGET_GUID,
    runId,
    timestamp: new Date().toISOString(),
    aiReview: {
      fileNumber: aiResult.fileNumber,
      admissionDate: aiResult.admissionDate,
      dischargeDate: aiResult.dischargeDate,
      visaNumber: aiResult.visaNumber,
      losDays: aiResult.losDays,
      losCategory: aiResult.losCategory,
      losJustified: aiResult.losJustified,
      justification: aiResult.justification,
      notes: aiResult.notes,
      discrepancies: aiResult.discrepancies,
      items: aiResult.items,
    },
    crossValidation: {
      admissionDateMatch: admMatch,
      dischargeDateMatch: disMatch,
    },
    rawResponse: aiResult.rawResponse,
  };

  fs.writeFileSync(
    path.join(OUTPUT_DIR, "audit-result.json"),
    JSON.stringify(legacyResult, null, 2),
    "utf-8",
  );

  consoleLogger.info(`\n  Output: ${OUTPUT_DIR}/`);
  consoleLogger.info(`  📄 ${ndjsonPath}`);
  consoleLogger.info(`  🌐 ${htmlPath}`);
  consoleLogger.info("========================================\n");
}

main().catch((e) => {
  consoleLogger.error(`Fatal: ${e}`);
  process.exit(1);
});
