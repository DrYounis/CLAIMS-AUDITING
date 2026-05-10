/**
 * AI MEDICAL AUDITOR — MOH Claim Review via DeepSeek
 *
 * Performs a 5-dimension audit on a discharge report against charged claim items:
 *   1. DATA EXTRACTION — File number, admission/discharge dates, visa number
 *   2. MEDICAL NECESSITY — Does the report support each charged item?
 *   3. LENGTH OF STAY — ER/WARD/ICU/DAY_CASE classification + justification
 *   4. QUANTITY & DOSAGE — Are quantities reasonable?
 *   5. ADMINISTRATIVE INTEGRITY — Do dates/file numbers/signatures match?
 *
 * Usage (standalone — not wired to orchestrator yet):
 *   const result = await reviewDischargeReport("/path/to/report.md", claimRows);
 *
 * Output: AIReviewResult with per-item justification, LOS analysis, and discrepancies.
 */

import fs from "fs";
import { config } from "./config";
import { logger } from "./logger";
import type { AIReviewResult, ClaimRow } from "./types";

const SYSTEM_PROMPT = `You are a senior MOH (Ministry of Health) auditor in Saudi Arabia, reviewing a medical claim submitted by a hospital.

=== YOUR ROLE ===
You audit the claim across 5 dimensions:
1. DATA EXTRACTION — Pull key fields from the discharge report
2. MEDICAL NECESSITY — Does the report support each charged item?
3. LENGTH OF STAY (LOS) — Is the admission duration justified?
4. QUANTITY & DOSAGE — Are quantities reasonable for the stay period?
5. ADMINISTRATIVE INTEGRITY — Do dates, file numbers, and signatures match?

=== AUDIT RULES ===

**DATA EXTRACTION:**
- FILE NUMBER (رقم الملف): Usually 5-6 digits, found near patient info header
- ADMISSION DATE: DD-MM-YYYY format
- DISCHARGE DATE: DD-MM-YYYY format. If ER visit (no admission), return null
- VISA NUMBER (رقم الحدود): Border/visa number, usually 7-10 digits starting with 2 or 4

**MEDICAL NECESSITY:**
- Each charged item must appear in the report (diagnosis, procedure, or medication)
- Lab tests justified if the diagnosis warrants them (e.g., CBC for infection, electrolytes for dehydration)
- Medications justified if matching symptoms/diagnoses in report
- Consultations justified if specialist note appears in report
- REJECT items that have NO supporting evidence in the report

**LENGTH OF STAY (LOS):**
- ER visit → 0 days (same-day discharge). Justified if report describes ER care only.
- Day case → 0-1 day. Procedure done without overnight stay.
- WARD → 1+ days. Must have daily notes or clinical justification for each day.
- ICU → Must have ICU-specific documentation (ventilator, critical care notes).
- OVERSTAY: If LOS exceeds what the procedure/diagnosis typically requires without clinical justification → flag as discrepancy.
- LOS reference: Simple ER/URI cases → 0 days. Minor surgery → 0-1 day. Major surgery → 3-7 days.

**QUANTITY & DOSAGE:**
- Single-use items (labs, imaging) → Qty 1 per test is standard
- IV fluids/medications → Qty should match reported duration (e.g., "IV drip / 30 min" = 1 unit)
- Multiple units of same item require explicit documentation in report

**ADMINISTRATIVE:**
- Admission/discharge dates in report must match claim dates (±1 day tolerance)
- File number must be present and match (if known)
- Report should be signed/stamped by attending physician

=== OUTPUT FORMAT ===
Return ONLY valid JSON. No markdown, no backticks.

{
  "fileNumber": "string or null",
  "admissionDate": "string or null (DD-MM-YYYY)",
  "dischargeDate": "string or null (DD-MM-YYYY)",
  "visaNumber": "string or null",
  "losDays": number,
  "losCategory": "ER" | "WARD" | "ICU" | "DAY_CASE" | "UNKNOWN",
  "losJustified": true or false or null,
  "justification": "VALID" | "PARTIALLY_VALID" | "INVALID",
  "items": [
    {
      "itemCode": "string",
      "itemDescription": "string",
      "justified": true or false,
      "reason": "string — specific evidence from report"
    }
  ],
  "discrepancies": ["string — any mismatch found"],
  "notes": "string — overall auditor summary"
}`;

const REVIEW_PROMPT = `=== DISCHARGE REPORT (Markdown) ===

{reportText}

=== CHARGED ITEMS (from Excel claim) ===

{chargedItems}

=== AUDIT INSTRUCTIONS ===
Analyze the discharge report against the charged items. For each item, determine if it is medically justified based on SPECIFIC evidence in the report. Be strict — if the report doesn't mention it, flag it.

Return JSON per the system prompt format.`;

function buildChargedItemsText(rows: ClaimRow[]): string {
  return rows
    .map(
      (r, i) =>
        `${i + 1}. Code: ${r.itemCode} | Desc: ${r.itemDescription} | Category: ${r.serviceCategory} | ICD-10: ${r.icd10Code} | Qty Claimed: ${r.qtyClaimed} | Qty Approved: ${r.qtyApproved} | Net: ${r.netApproved}`,
    )
    .join("\n");
}

export async function reviewDischargeReport(
  mdPath: string,
  claimRows: ClaimRow[],
): Promise<AIReviewResult> {
  // ── Step 1: Read MD file ──
  logger.info("========================================");
  logger.info("  AI AUDIT — MOH Medical Review");
  logger.info("========================================");

  logger.info(`[AI] Step 1/6: Reading MD file: ${mdPath}`);
  if (!fs.existsSync(mdPath)) {
    logger.error(`[AI] ❌ MD file not found: ${mdPath}`);
    throw new Error(`MD file not found: ${mdPath}`);
  }
  const reportText = fs.readFileSync(mdPath, "utf-8");
  logger.info(`[AI] ✅ MD loaded — ${reportText.length} chars`);

  if (reportText.trim().length < 100) {
    logger.warn(`[AI] ⚠️ MD file is very short (${reportText.length} chars) — may not contain a full report`);
  }

  // ── Step 2: Build charged items ──
  logger.info(`[AI] Step 2/6: Charged items — ${claimRows.length} row(s)`);
  for (const row of claimRows) {
    logger.info(`[AI]   ${row.itemDescription || "(no desc)"} | ICD-10: ${row.icd10Code} | Qty: ${row.qtyApproved}`);
  }
  const chargedItemsText = buildChargedItemsText(claimRows);

  // ── Step 3: Build prompt ──
  logger.info(`[AI] Step 3/6: Building audit prompt...`);
  const userPrompt = REVIEW_PROMPT.replace("{reportText}", reportText).replace(
    "{chargedItems}",
    chargedItemsText,
  );
  logger.info(`[AI] ✅ Prompt — ${userPrompt.length} chars`);

  // ── Step 4: API key check ──
  if (!config.deepseek.apiKey) {
    logger.warn("[AI] ⚠️ No DeepSeek API key — skipping AI review");
    return buildEmptyResult(claimRows, "No API key");
  }

  // ── Step 5: Call DeepSeek ──
  logger.info(`[AI] Step 4/6: Calling DeepSeek (${config.deepseek.model})...`);
  const truncatedPrompt = userPrompt.length > config.deepseek.maxContextTokens * 3
    ? userPrompt.slice(0, config.deepseek.maxContextTokens * 3)
    : userPrompt;

  try {
    const response = await fetch("https://api.deepseek.com/v1/chat/completions", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${config.deepseek.apiKey}`,
      },
      body: JSON.stringify({
        model: config.deepseek.model,
        messages: [
          { role: "system", content: SYSTEM_PROMPT },
          { role: "user", content: truncatedPrompt },
        ],
        temperature: 0,
        max_tokens: 4096,
        response_format: { type: "json_object" },
      }),
    });

    if (!response.ok) {
      const errBody = await response.text();
      logger.error(`[AI] ❌ API error ${response.status}: ${errBody.slice(0, 200)}`);
      throw new Error(`DeepSeek API error ${response.status}`);
    }

    const json = await response.json();
    const content = json.choices?.[0]?.message?.content ?? "{}";
    logger.info(`[AI] ✅ API response — ${content.length} chars`);

    let analysis: any;
    try {
      analysis = JSON.parse(content);
      logger.info("[AI] ✅ JSON parsed");
    } catch {
      logger.error(`[AI] ❌ Bad JSON: ${content.slice(0, 300)}`);
      throw new Error("Invalid JSON from DeepSeek");
    }

    // ── Step 6: Build result ──
    const result: AIReviewResult = {
      fileNumber: analysis.fileNumber ?? null,
      admissionDate: analysis.admissionDate ?? null,
      dischargeDate: analysis.dischargeDate ?? null,
      visaNumber: analysis.visaNumber ?? null,
      losDays: analysis.losDays ?? 0,
      losCategory: analysis.losCategory ?? "UNKNOWN",
      losJustified: analysis.losJustified ?? null,
      justification: analysis.justification ?? "INVALID",
      items: Array.isArray(analysis.items)
        ? analysis.items.map((item: any) => ({
            itemCode: item.itemCode ?? "unknown",
            justified: item.justified ?? false,
            reason: item.reason ?? "",
          }))
        : [],
      discrepancies: Array.isArray(analysis.discrepancies) ? analysis.discrepancies : [],
      notes: analysis.notes ?? "",
      rawResponse: content,
    };

    // ── Log results ──
    logger.info(`[AI] Step 6/6: Audit Results:`);
    logger.info(`[AI] ┌─ EXTRACTION`);
    logger.info(`[AI] │ File #:  ${result.fileNumber ?? "❌ MISSING"}`);
    logger.info(`[AI] │ Admit:   ${result.admissionDate ?? "❌ MISSING"}`);
    logger.info(`[AI] │ Disch:   ${result.dischargeDate ?? "❌ MISSING"}`);
    logger.info(`[AI] │ Visa:    ${result.visaNumber ?? "❌ MISSING"}`);
    logger.info(`[AI] ├─ LOS`);
    logger.info(`[AI] │ Category: ${result.losCategory} | Days: ${result.losDays} | Justified: ${result.losJustified ?? "N/A"}`);
    logger.info(`[AI] ├─ MEDICAL`);
    logger.info(`[AI] │ Ruling: ${result.justification}`);
    const ok = result.items.filter(i => i.justified).length;
    const bad = result.items.filter(i => !i.justified).length;
    logger.info(`[AI] │ Items:  ${ok} ✅ justified, ${bad} ❌ rejected`);
    for (const item of result.items) {
      logger.info(`[AI] │   ${item.justified ? "✅" : "❌"} ${item.itemCode}: ${item.reason}`);
    }
    if (result.discrepancies.length > 0) {
      logger.info(`[AI] ├─ DISCREPANCIES (${result.discrepancies.length})`);
      for (const d of result.discrepancies) {
        logger.info(`[AI] │   ⚠️ ${d}`);
      }
    }
    logger.info(`[AI] └─ NOTES: ${result.notes}`);
    logger.info("========================================\n");

    return result;
  } catch (e) {
    logger.error(`[AI] ❌ Review failed: ${e}`);
    return buildEmptyResult(claimRows, `Error: ${String(e).slice(0, 200)}`);
  }
}

function buildEmptyResult(claimRows: ClaimRow[], reason: string): AIReviewResult {
  return {
    fileNumber: null,
    admissionDate: null,
    dischargeDate: null,
    visaNumber: null,
    losDays: 0,
    losCategory: "UNKNOWN",
    losJustified: null,
    justification: "INVALID",
    items: claimRows.map((r) => ({
      itemCode: r.itemCode,
      justified: false,
      reason,
    })),
    discrepancies: [],
    notes: reason,
    rawResponse: "",
  };
}
