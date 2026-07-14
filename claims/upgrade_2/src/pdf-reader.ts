import fs from "fs";
import path from "path";
import { PDFParse } from "pdf-parse";
import { config } from "./config";
import { PDFAnalysisResult, PDFAnalysisResultSchema } from "./types";
import { logger } from "./logger";

export async function extractPdfText(filePath: string, useOcr = false): Promise<string> {
  const fileName = path.basename(filePath);
  const buffer = fs.readFileSync(filePath);
  const parser = new PDFParse({ data: new Uint8Array(buffer) });
  const result = await parser.getText();
  await parser.destroy();
  const text = result.text;

  logger.info(`[PDF] Extracted ${text.length} chars from ${fileName}`);

  // Quality check: if text is garbled (>30% non-ASCII/symbol soup), fall back to OCR
  if (!useOcr && isGarbled(text)) {
    const gRatio = garbledRatio(text);
    logger.info(`[PDF] Text appears garbled (${text.length} chars, ${gRatio}% noise), trying OCR...`);
    return extractWithOcr(filePath);
  }

  return text;
}

function garbledRatio(text: string): number {
  if (!text || text.length === 0) return 100;
  const readable = text.replace(/[\s\t\n\r]/g, ""); // strip whitespace
  if (readable.length === 0) return 100;

  // Count characters that look like noise: control chars, Unicode symbols
  const noiseChars = readable.match(/[\x00-\x08\x0B\x0C\x0E-\x1F\x7F-\x9F\uFFFD\u00A0\u2000-\u200F\u2028-\u202F€]/g) || [];
  let noiseCount = noiseChars.length;

  // Word-level check: count words (2+ letters) with no vowels or 5+ consonant runs
  const words = readable.match(/[a-zA-Z]{2,}/g) || [];
  if (words.length > 0) {
    const noVowelWords = words.filter(w => !/[aeiouAEIOU]/.test(w)).length;
    const consonantHeavy = words.filter(w => /[^aeiouAEIOU]{5,}/.test(w)).length;
    // Each bad word contributes its length to the noise score
    noiseCount += noVowelWords * 3 + consonantHeavy * 5;
  }

  return Math.min(100, Math.round((noiseCount / Math.max(readable.length, 1)) * 100));
}

function isGarbled(text: string): boolean {
  if (!text || text.trim().length < 50) return true;
  const ratio = garbledRatio(text);
  if (ratio > 25) return true;

  // Secondary check: if >10% of words have no vowels, it's garbled
  const words = text.match(/[a-zA-Z]{2,}/g) || [];
  if (words.length > 20) {
    const noVowelRatio = words.filter(w => !/[aeiouAEIOU]/.test(w)).length / words.length;
    if (noVowelRatio > 0.12) {
      logger.info(`[PDF] Garbled detected: ${(noVowelRatio * 100).toFixed(1)}% no-vowel words (${words.length} total words)`);
      return true;
    }
  }

  return false;
}

async function extractWithOcr(filePath: string): Promise<string> {
  logger.info("[PDF] Entering OCR fallback cascade...");
  // Strategy 1: Try DeepSeek OCR API if configured
  if (config.deepseek.ocrApiKey) {
    try {
      const result = await ocrViaApi(filePath);
      if (result && result.trim().length > 50) return result;
    } catch (e) {
      logger.warn(`[PDF] OCR API failed: ${e}, trying AI cleanup...`);
    }
  }

  // Strategy 2: Use DeepSeek chat to clean garbled text
  if (config.deepseek.apiKey) {
    try {
      const cleaned = await cleanGarbledWithAI(filePath);
      if (cleaned && cleaned.trim().length > 50) return cleaned;
    } catch (e) {
      logger.warn(`[PDF] AI cleanup failed: ${e}`);
    }
  }

  // Strategy 3: Return raw text as last resort
  logger.warn("[PDF] No API keys configured, returning raw text");
  const buffer = fs.readFileSync(filePath);
  const parser = new PDFParse({ data: new Uint8Array(buffer) });
  const result = await parser.getText();
  await parser.destroy();
  return result.text;
}

async function ocrViaApi(filePath: string): Promise<string> {
  const fileName = path.basename(filePath);
  const fileContent = fs.readFileSync(filePath);
  const blob = new Blob([fileContent], { type: "application/pdf" });
  const formData = new FormData();
  formData.append("file", blob, fileName);
  formData.append("prompt", "Extract all text from this medical document. Preserve structure, dates, names, diagnoses, procedures, and medications. Return clean readable text.");

  const response = await fetch(config.deepseek.ocrUrl, {
    method: "POST",
    headers: { Authorization: `Bearer ${config.deepseek.ocrApiKey}` },
    body: formData,
  });

  if (!response.ok) throw new Error(`OCR API ${response.status}`);

  const data = await response.json();
  const text = data.text ?? data.extracted_text ?? data.content ?? "";
  logger.info(`[PDF] OCR extracted ${text.length} chars`);
  return text;
}

async function cleanGarbledWithAI(filePath: string): Promise<string> {
  // Extract raw text first
  const buffer = fs.readFileSync(filePath);
  const parser = new PDFParse({ data: new Uint8Array(buffer) });
  const result = await parser.getText();
  await parser.destroy();
  const rawText = result.text;

  if (!rawText || rawText.trim().length < 50) return rawText;

  logger.info(`[PDF] Sending garbled text (${rawText.length} chars) to DeepSeek for cleanup...`);

  // Send first 30K chars to avoid token limits
  const truncated = rawText.slice(0, 30000);
  const response = await fetch("https://api.deepseek.com/v1/chat/completions", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${config.deepseek.apiKey}`,
    },
    body: JSON.stringify({
      model: config.deepseek.model,
      messages: [
        {
          role: "system",
          content: "You are a text restoration engine. Clean up garbled/scrambled OCR output from a medical document. Fix character substitutions (e.g., 'htlps'→'https', 'AraDra'→'Arabia', 'DEHvDMTED'→'DEHYDRATED'), spelling errors, and formatting. Preserve ALL medical data: dates, names, diagnoses, procedures, medications, numbers. Output ONLY the cleaned text, no explanations.",
        },
        { role: "user", content: truncated },
      ],
      temperature: 0,
      max_tokens: 16384,
    }),
  });

  if (!response.ok) {
    const errBody = await response.text();
    logger.warn(`[PDF] AI cleanup API error ${response.status}: ${errBody.slice(0, 200)}`);
    throw new Error(`DeepSeek API ${response.status}`);
  }

  const json = await response.json();
  const cleaned = json.choices?.[0]?.message?.content ?? "";
  logger.info(`[PDF] AI cleaned: ${cleaned.length} chars`);
  return cleaned;
}

export async function analyzePdf(
  filePath: string,
): Promise<PDFAnalysisResult> {
  const fileName = path.basename(filePath);
  logger.info(`[PDF] Starting analysis: ${fileName}`);

  try {
    const text = await extractPdfText(filePath);

    if (!text || text.trim().length < 20) {
      logger.info(`[PDF] "${fileName}" has no extractable text (${text?.length || 0} chars), trying OCR...`);
      return analyzePdfWithOcr(filePath, fileName);
    }

    const result = await analyzeWithDeepSeek(text, fileName);
    logger.info(`[PDF] Analysis complete: ${fileName} → ${result.status}`);
    return result;
  } catch (e) {
    logger.error(`PDF analysis failed for "${fileName}": ${e}`);
    return {
      fileName,
      status: "ERROR",
      patientName: null,
      patientId: null,
      admissionDate: null,
      dischargeDate: null,
      diagnoses: [],
      procedures: [],
      medications: [],
      isSigned: null,
      rawText: null,
      error: String(e).slice(0, 200),
    };
  }
}

async function analyzePdfWithOcr(
  filePath: string,
  fileName: string,
): Promise<PDFAnalysisResult> {
  if (!config.deepseek.ocrApiKey) {
    return {
      fileName,
      status: "EMPTY",
      patientName: null,
      patientId: null,
      admissionDate: null,
      dischargeDate: null,
      diagnoses: [],
      procedures: [],
      medications: [],
      isSigned: null,
      rawText: null,
      error: "No text found and no DeepSeek-OCR API key configured",
    };
  }

  try {
    const formData = new FormData();
    const fileContent = fs.readFileSync(filePath);
    const blob = new Blob([fileContent], { type: "application/pdf" });
    formData.append("file", blob, fileName);
    formData.append(
      "prompt",
      "Extract all text from this medical document. Include dates, names, diagnoses, procedures, and any structured data.",
    );

    const response = await fetch(config.deepseek.ocrUrl, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${config.deepseek.ocrApiKey}`,
      },
      body: formData,
    });

    if (!response.ok) {
      throw new Error(`OCR API returned ${response.status}: ${response.statusText}`);
    }

    const data = await response.json();
    const extractedText = data.text ?? data.extracted_text ?? "";

    if (!extractedText || extractedText.trim().length < 20) {
      return {
        fileName,
        status: "EMPTY",
        patientName: null,
        patientId: null,
        admissionDate: null,
        dischargeDate: null,
        diagnoses: [],
        procedures: [],
        medications: [],
        isSigned: null,
        rawText: null,
        error: "OCR returned no usable text",
      };
    }

    return analyzeWithDeepSeek(extractedText, fileName);
  } catch (e) {
    logger.error(`OCR failed for "${fileName}": ${e}`);
    return {
      fileName,
      status: "ERROR",
      patientName: null,
      patientId: null,
      admissionDate: null,
      dischargeDate: null,
      diagnoses: [],
      procedures: [],
      medications: [],
      isSigned: null,
      rawText: null,
      error: `OCR failed: ${String(e).slice(0, 200)}`,
    };
  }
}

async function analyzeWithDeepSeek(
  text: string,
  fileName: string,
): Promise<PDFAnalysisResult> {
  logger.info(`[PDF] Analyzing ${fileName} (${text.length} chars) with DeepSeek...`);

  if (!config.deepseek.apiKey) {
    logger.info(`[PDF] No API key — returning raw text for ${fileName}`);
    return {
      fileName,
      status: "PARSED",
      patientName: null,
      patientId: null,
      admissionDate: null,
      dischargeDate: null,
      diagnoses: [],
      procedures: [],
      medications: [],
      isSigned: null,
      rawText: text.slice(0, 500),
      error: null,
    };
  }

  const maxChars = config.deepseek.maxContextTokens * 3;
  const truncatedText = text.length > maxChars
    ? text.slice(0, maxChars)
    : text;

  if (text.length > maxChars) {
    logger.warn(`[PDF] ⚠️ Truncated ${fileName} from ${text.length} to ${maxChars} chars for DeepSeek`);
  }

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
          { role: "system", content: "You are a medical claims data extractor. Return ONLY valid JSON. No markdown, no explanation, no backticks." },
          {
            role: "user",
            content: `${config.deepseek.pdfAnalysisPrompt}\n\nDocument text:\n${truncatedText}`,
          },
        ],
        temperature: 0,
        max_tokens: 2048,
        response_format: { type: "json_object" },
      }),
    });

    if (!response.ok) {
      const errBody = await response.text();
      throw new Error(`DeepSeek API error ${response.status}: ${errBody.slice(0, 200)}`);
    }

    const json = await response.json();
    const content = json.choices?.[0]?.message?.content ?? "{}";
    const analysis = JSON.parse(content);

    const result: PDFAnalysisResult = {
      fileName,
      status: "PARSED",
      patientName: analysis.patientName ?? null,
      patientId: analysis.patientId ?? null,
      admissionDate: analysis.admissionDate ?? null,
      dischargeDate: analysis.dischargeDate ?? null,
      diagnoses: Array.isArray(analysis.diagnoses) ? analysis.diagnoses : [],
      procedures: Array.isArray(analysis.procedures) ? analysis.procedures : [],
      medications: Array.isArray(analysis.medications) ? analysis.medications : [],
      isSigned: analysis.signed ?? null,
      rawText: text.slice(0, 500),
      error: null,
    };

    logger.info(`[PDF] ✅ Analysis done: ${fileName} — Dx: ${result.diagnoses.length}, Proc: ${result.procedures.length}, Meds: ${result.medications.length}, Signed: ${result.isSigned}`);

    return PDFAnalysisResultSchema.parse(result);
  } catch (e) {
    logger.error(`DeepSeek analysis failed for "${fileName}": ${e}`);
    return {
      fileName,
      status: "PARSED",
      patientName: null,
      patientId: null,
      admissionDate: null,
      dischargeDate: null,
      diagnoses: [],
      procedures: [],
      medications: [],
      isSigned: null,
      rawText: text.slice(0, 500),
      error: `DeepSeek error: ${String(e).slice(0, 200)}`,
    };
  }
}
