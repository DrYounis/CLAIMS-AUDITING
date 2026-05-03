import fs from "fs";
import path from "path";
import { PDFParse } from "pdf-parse";
import { config } from "./config";
import { PDFAnalysisResult, PDFAnalysisResultSchema } from "./types";
import { logger } from "./logger";

export async function extractPdfText(filePath: string): Promise<string> {
  const buffer = fs.readFileSync(filePath);
  const parser = new PDFParse({ data: new Uint8Array(buffer) });
  const result = await parser.getText();
  await parser.destroy();
  return result.text;
}

export async function analyzePdf(
  filePath: string,
): Promise<PDFAnalysisResult> {
  const fileName = path.basename(filePath);

  try {
    const text = await extractPdfText(filePath);

    if (!text || text.trim().length < 20) {
      logger.debug(`PDF "${fileName}" has no extractable text, trying OCR...`);
      return analyzePdfWithOcr(filePath, fileName);
    }

    return analyzeWithDeepSeek(text, fileName);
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
  if (!config.deepseek.apiKey) {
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

  const truncatedText = text.length > config.deepseek.maxContextTokens * 3
    ? text.slice(0, config.deepseek.maxContextTokens * 3)
    : text;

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
