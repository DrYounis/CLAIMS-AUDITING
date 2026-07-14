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
import path from "path";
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
  // Extract GUID from path (downloads/{guid}/{guid}.md or similar)
  const guid = path.basename(mdPath, ".md") || "unknown";
  const prefix = `[AI:${guid.slice(-12)}]`;

  // ── Step 1: Read MD file ──
  logger.info("========================================");
  logger.info(`  AI AUDIT — MOH Medical Review — ${guid}`);
  logger.info("========================================");

  logger.info(`${prefix} Step 1/6: Reading MD file: ${mdPath}`);
  if (!fs.existsSync(mdPath)) {
    logger.error(`${prefix} ❌ MD file not found: ${mdPath}`);
    throw new Error(`MD file not found: ${mdPath}`);
  }
  const reportText = fs.readFileSync(mdPath, "utf-8");
  logger.info(`${prefix} ✅ MD loaded — ${reportText.length} chars`);

  if (reportText.trim().length < 100) {
    logger.warn(`${prefix} ⚠️ MD file is very short (${reportText.length} chars) — may not contain a full report`);
  }

  // ── Step 2: Build charged items ──
  logger.info(`${prefix} Step 2/6: Charged items — ${claimRows.length} row(s)`);
  for (const row of claimRows) {
    logger.info(`${prefix}   ${row.itemDescription || "(no desc)"} | ICD-10: ${row.icd10Code} | Qty: ${row.qtyApproved}`);
  }
  const chargedItemsText = buildChargedItemsText(claimRows);

  // ── Step 3: Build prompt ──
  logger.info(`${prefix} Step 3/6: Building audit prompt...`);
  const userPrompt = REVIEW_PROMPT.replace("{reportText}", reportText).replace(
    "{chargedItems}",
    chargedItemsText,
  );
  logger.info(`${prefix} ✅ Prompt — ${userPrompt.length} chars`);

  // Warn if truncation occurs
  const maxChars = config.deepseek.maxContextTokens * 3;
  const truncatedPrompt = userPrompt.length > maxChars
    ? userPrompt.slice(0, maxChars)
    : userPrompt;

  if (userPrompt.length > maxChars) {
    logger.warn(`${prefix} ⚠️ Prompt truncated from ${userPrompt.length} to ${maxChars} chars`);
  }

  // ── Step 4: API key check ──
  if (!config.deepseek.apiKey) {
    logger.warn(`${prefix} ⚠️ No DeepSeek API key — skipping AI review`);
    return buildEmptyResult(claimRows, "No API key", guid);
  }

  // ── Step 5: Call DeepSeek ──
  logger.info(`${prefix} Step 4/6: Calling DeepSeek (${config.deepseek.model})...`);
  const apiStart = Date.now();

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

    const apiMs = Date.now() - apiStart;

    if (!response.ok) {
      const errBody = await response.text();
      logger.error(`${prefix} ❌ API error ${response.status} after ${apiMs}ms: ${errBody.slice(0, 200)}`);
      throw new Error(`DeepSeek API error ${response.status}`);
    }

    const json = await response.json();
    const content = json.choices?.[0]?.message?.content ?? "{}";
    const usage = json.usage;
    const tokensIn = usage?.prompt_tokens ?? "?";
    const tokensOut = usage?.completion_tokens ?? "?";
    const tokensTotal = usage?.total_tokens ?? "?";

    logger.info(`${prefix} ✅ API response — ${content.length} chars | ${apiMs}ms | tokens: ${tokensIn}+${tokensOut}=${tokensTotal}`);

    let analysis: any;
    try {
      analysis = JSON.parse(content);
      logger.info(`${prefix} ✅ JSON parsed`);
    } catch {
      logger.error(`${prefix} ❌ Bad JSON (${content.length} chars): ${content.slice(0, 300)}`);
      throw new Error("Invalid JSON from DeepSeek");
    }

    // Warn if AI returned unexpected structure
    if (!Array.isArray(analysis.items)) {
      logger.warn(`${prefix} ⚠️ AI returned non-array items (${typeof analysis.items}), defaulting to []`);
    }
    if (!Array.isArray(analysis.discrepancies)) {
      logger.warn(`${prefix} ⚠️ AI returned non-array discrepancies (${typeof analysis.discrepancies}), defaulting to []`);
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
    logger.info(`${prefix} Step 6/6: Audit Results:`);
    logger.info(`${prefix} ┌─ EXTRACTION`);
    logger.info(`${prefix} │ File #:  ${result.fileNumber ?? "❌ MISSING"}`);
    logger.info(`${prefix} │ Admit:   ${result.admissionDate ?? "❌ MISSING"}`);
    logger.info(`${prefix} │ Disch:   ${result.dischargeDate ?? "❌ MISSING"}`);
    logger.info(`${prefix} │ Visa:    ${result.visaNumber ?? "❌ MISSING"}`);
    logger.info(`${prefix} ├─ LOS`);
    logger.info(`${prefix} │ Category: ${result.losCategory} | Days: ${result.losDays} | Justified: ${result.losJustified ?? "N/A"}`);
    logger.info(`${prefix} ├─ MEDICAL`);
    logger.info(`${prefix} │ Ruling: ${result.justification}`);
    const ok = result.items.filter(i => i.justified).length;
    const bad = result.items.filter(i => !i.justified).length;
    logger.info(`${prefix} │ Items:  ${ok} ✅ justified, ${bad} ❌ rejected`);
    for (const item of result.items) {
      logger.info(`${prefix} │   ${item.justified ? "✅" : "❌"} ${item.itemCode}: ${item.reason}`);
    }
    if (result.discrepancies.length > 0) {
      logger.info(`${prefix} ├─ DISCREPANCIES (${result.discrepancies.length})`);
      for (const d of result.discrepancies) {
        logger.info(`${prefix} │   ⚠️ ${d}`);
      }
    }
    logger.info(`${prefix} └─ NOTES: ${result.notes}`);
    logger.info("========================================\n");

    return result;
  } catch (e) {
    logger.error(`${prefix} ❌ Review failed: ${e}`);
    return buildEmptyResult(claimRows, `Error: ${String(e).slice(0, 200)}`, guid);
  }
}

function buildEmptyResult(claimRows: ClaimRow[], reason: string, guid?: string): AIReviewResult {
  const prefix = guid ? `[AI:${guid.slice(-12)}]` : "[AI]";
  logger.warn(`${prefix} ⚠️ Returning empty result — reason: ${reason}`);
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
