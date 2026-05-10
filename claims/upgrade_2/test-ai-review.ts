/**
 * AI Review test script.
 *
 * Usage:
 *   npx tsx test-ai-review.ts <pdf-path> <guid> [icd10-codes]
 *
 * Example:
 *   npx tsx test-ai-review.ts downloads/00000000-0767.../report.pdf 00000000-0767-c560-0000-019b8962f2c9 "R33,R57.1,R65.1"
 *
 * Steps:
 *   1. Extracts text from the PDF
 *   2. Saves as .md alongside the PDF
 *   3. Runs AI review with the claim rows
 *   4. Prints full results with PASS/FAIL
 */
import { extractPdfText } from "./src/pdf-reader";
import { reviewDischargeReport } from "./src/ai-reviewer";
import { logger } from "./src/logger";
import fs from "fs";
import path from "path";

async function main() {
  const args = process.argv.slice(2);

  if (args.length < 2) {
    console.error("Usage: npx tsx test-ai-review.ts <pdf-path> <guid> [icd10-codes] [item-codes...]");
    console.error('Example: npx tsx test-ai-review.ts downloads/xxx/report.pdf 00000000-0767... "R33,R57.1"');
    process.exit(1);
  }

  const pdfPath = path.resolve(args[0]);
  const guid = args[1];
  const icd10 = args[2] || "";
  const itemCodes = args.slice(3);

  if (!fs.existsSync(pdfPath)) {
    console.error(`❌ PDF not found: ${pdfPath}`);
    process.exit(1);
  }

  const dir = path.dirname(pdfPath);
  const mdPath = path.join(dir, "discharge-report.md");

  // Step 1: PDF → MD
  console.log(`\n=== Step 1: PDF → MD ===`);
  let mdText: string;
  if (fs.existsSync(mdPath)) {
    console.log(`Using cached MD: ${mdPath}`);
    mdText = fs.readFileSync(mdPath, "utf-8");
  } else {
    console.log(`Extracting text from: ${pdfPath}`);
    mdText = await extractPdfText(pdfPath);
    fs.writeFileSync(mdPath, mdText, "utf-8");
    console.log(`Saved MD to: ${mdPath}`);
  }

  console.log(`MD size: ${mdText.length} chars`);
  console.log(`\n--- MD preview (first 400 chars) ---`);
  console.log(mdText.slice(0, 400));
  console.log(`--- end preview ---\n`);

  // Step 2: Build claim rows
  const items = itemCodes.length > 0 ? itemCodes : ["MOH"];
  const claimRows = items.map((item, i) => ({
    rowNumber: i + 2,
    bundleId: guid,
    nationalId: "",
    provider: "",
    serviceCategory: "MOH",
    itemCode: item,
    itemDescription: item,
    qtyClaimed: "1",
    qtyApproved: "1",
    netApproved: "0",
    icd10Code: icd10,
    admissionDate: "",
    dischargeDate: "",
    actualAdmDate: "",
    reasonCode: "",
    reasonDesc: "",
    doctorRemark: "",
    guid,
  }));

  // Step 3: AI Review
  console.log(`=== Step 2: AI Review ===`);
  console.log(`GUID: ${guid}`);
  console.log(`ICD-10: ${icd10}`);
  console.log(`Items: ${items.join(", ")}`);
  console.log("");

  const result = await reviewDischargeReport(mdPath, claimRows);

  console.log(`\n=== FINAL SUMMARY ===`);
  console.log(`File Number:    ${result.fileNumber ?? "❌ MISSING"}`);
  console.log(`Admission Date: ${result.admissionDate ?? "❌ MISSING"}`);
  console.log(`Discharge Date: ${result.dischargeDate ?? "❌ MISSING"}`);
  console.log(`Visa Number:    ${result.visaNumber ?? "❌ MISSING"}`);
  console.log(`Justification:  ${result.justification}`);
  console.log(`Notes: ${result.notes}`);

  // Save raw response
  const rawPath = path.join(dir, "ai-review-raw.json");
  fs.writeFileSync(rawPath, result.rawResponse, "utf-8");
  console.log(`\nRaw response saved to: ${rawPath}`);
}

main().catch(console.error);
