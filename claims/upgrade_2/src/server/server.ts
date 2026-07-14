import express from "express";
import path from "path";
import fs from "fs";
import { spawn } from "child_process";
import multer from "multer";
import { parseExcel } from "../excel/parser";
import { reviewDischargeReport } from "../ai-reviewer";
import { appendAuditResult, generateMasterHtml } from "../output/html-report";
import { extractPdfText } from "../pdf-reader";
import { logger } from "../logger";

const app = express();
const PORT = process.env.DASHBOARD_PORT || 3456;
const OUTPUT_DIR = path.join(process.cwd(), "output", "output-1");

const upload = multer({ dest: path.join(process.cwd(), "uploads") });

app.use(express.json());
app.use(express.static(path.join(process.cwd(), "public")));

// Alias /status → /status.html
app.get("/status", (_req, res) => res.redirect("/status.html"));

// ── POST /api/excel — parse uploaded Excel ──
app.post("/api/excel", upload.single("excel"), async (req, res) => {
  try {
    if (!req.file) { res.status(400).json({ error: "No file uploaded" }); return; }
    const filePath = req.file.path;
    logger.info(`[SERVER] Parsing Excel: ${req.file.originalname}`);
    const parsed = await parseExcel(filePath);

    const guidMap = new Map<string, any[]>();
    for (const row of parsed.rows) {
      const key = row.guid || row.bundleId || "unknown";
      if (!guidMap.has(key)) guidMap.set(key, []);
      guidMap.get(key)!.push(row);
    }

    const guids = Array.from(guidMap.entries()).map(([guid, rows]) => ({
      guid,
      rowCount: rows.length,
      firstRow: rows[0].rowNumber,
      icd10: rows[0].icd10Code,
      admissionDate: rows[0].admissionDate,
      dischargeDate: rows[0].dischargeDate,
      items: rows.map((r: any) => ({
        itemCode: r.itemCode,
        itemDescription: r.itemDescription,
        qtyApproved: r.qtyApproved,
        netApproved: r.netApproved,
      })),
    }));

    fs.unlinkSync(filePath);
    logger.info(`[SERVER] Excel parsed: ${guids.length} GUIDs`);
    res.json({ guids, fileName: req.file.originalname });
  } catch (e) {
    logger.error(`[SERVER] Excel error: ${e}`);
    res.status(500).json({ error: String(e) });
  }
});

// ── POST /api/audit — AI audit one claim ──
app.post("/api/audit", async (req, res) => {
  try {
    const { guid, icd10, items, mdPath } = req.body;
    if (!guid || !items) { res.status(400).json({ error: "Missing guid or items" }); return; }

    logger.info(`[SERVER] Audit: ${guid}`);
    const claimRows = items.map((item: any, i: number) => ({
      rowNumber: i + 2, bundleId: guid, nationalId: "", provider: "",
      serviceCategory: "MOH", itemCode: item.itemCode, itemDescription: item.itemDescription,
      qtyClaimed: item.qtyApproved ?? "1", qtyApproved: item.qtyApproved ?? "1",
      netApproved: item.netApproved ?? "0", icd10Code: icd10 || "",
      admissionDate: "", dischargeDate: "", actualAdmDate: "",
      reasonCode: "", reasonDesc: "", doctorRemark: "", guid,
    }));

    let mdFilePath = mdPath;
    if (!mdFilePath || !fs.existsSync(mdFilePath)) {
      const downloadsDir = path.join(process.cwd(), "downloads", guid);
      if (fs.existsSync(downloadsDir)) {
        const pdfs = fs.readdirSync(downloadsDir).filter(f => f.endsWith(".pdf"));
        if (pdfs.length > 0) {
          const pdfPath = path.join(downloadsDir, pdfs[0]);
          const mdText = await extractPdfText(pdfPath);
          mdFilePath = path.join(downloadsDir, `${guid}.md`);
          fs.writeFileSync(mdFilePath, mdText, "utf-8");
        }
      }
      if (!mdFilePath || !fs.existsSync(mdFilePath)) {
        const inputDir = path.join(process.cwd(), "input ");
        if (fs.existsSync(inputDir)) {
          const pdfs = fs.readdirSync(inputDir).filter(f => f.includes(guid) && f.endsWith(".pdf"));
          if (pdfs.length > 0) {
            const pdfPath = path.join(inputDir, pdfs[0]);
            const mdText = await extractPdfText(pdfPath);
            mdFilePath = path.join(inputDir, `${guid}.md`);
            fs.writeFileSync(mdFilePath, mdText, "utf-8");
          }
        }
      }
    }

    if (!mdFilePath || !fs.existsSync(mdFilePath)) {
      res.status(404).json({ error: "No discharge report found. Please download the PDF from NPHIES portal first.", needsPdf: true });
      return;
    }

    const runId = `run-${new Date().toISOString().replace(/:/g, "-").slice(0, 19)}`;
    const result = await reviewDischargeReport(mdFilePath, claimRows);

    const excelData = {
      admissionDate: req.body.admissionDate || null,
      dischargeDate: req.body.dischargeDate || null,
      icd10: icd10 || "",
      items: items.map((item: any) => ({ itemCode: item.itemCode, itemDescription: item.itemDescription })),
    };

    appendAuditResult(result, runId, guid, excelData, OUTPUT_DIR);
    generateMasterHtml(OUTPUT_DIR, runId);
    logger.info(`[SERVER] Audit done: ${guid} → ${result.justification}`);
    res.json({ result, runId, mdPath: mdFilePath });
  } catch (e) {
    logger.error(`[SERVER] Audit error: ${e}`);
    res.status(500).json({ error: String(e) });
  }
});

// ── POST /api/download-pdfs — spawn CLI in background ──
app.post("/api/download-pdfs", async (req, res) => {
  try {
    const excelPath = req.body.excelPath || "input /11821025  - 390548 - NPHIES Filled.xlsx";
    const limit = req.body.limit || 3;

    const cmd = `node dist/index.js --excel "${excelPath}" --download-pdfs --limit ${limit}`;
    logger.info(`[SERVER] Spawning: ${cmd}`);

    const child = spawn("node", [
      "dist/index.js", "--excel", excelPath, "--download-pdfs", "--limit", String(limit),
    ], {
      cwd: process.cwd(),
      stdio: ["pipe", "pipe", "pipe"],
      env: { ...process.env, OTP_MODE: "manual" },
    });

    child.stdout.on("data", (d: Buffer) => { process.stdout.write(d); });
    child.stderr.on("data", (d: Buffer) => { process.stderr.write(d); });
    child.on("close", (code: number) => {
      logger.info(`[SERVER] Download exited: ${code}`);
    });

    res.json({ started: true, pid: child.pid, cmd, message: "Download started. Check browser for OTP." });
  } catch (e) {
    res.status(500).json({ error: String(e) });
  }
});

// ── SSE clients tracker ──
const sseClients = new Set<import("http").ServerResponse>();

function sseBroadcast(event: string, data: any) {
  const msg = `event: ${event}\ndata: ${JSON.stringify(data)}\n\n`;
  for (const client of sseClients) {
    client.write(msg);
  }
}

// ── GET /api/audit-all/stream — SSE progress ──
app.get("/api/audit-all/stream", (req, res) => {
  res.writeHead(200, {
    "Content-Type": "text/event-stream",
    "Cache-Control": "no-cache",
    Connection: "keep-alive",
    "X-Accel-Buffering": "no",
  });
  res.write(":connected\n\n");
  sseClients.add(res);
  req.on("close", () => sseClients.delete(res));
});

// ── POST /api/audit-all — batch audit all GUIDs with PDFs ──
app.post("/api/audit-all", async (req, res) => {
  try {
    const { guids: guidsData } = req.body;
    if (!guidsData || !Array.isArray(guidsData)) {
      res.status(400).json({ error: "Missing guids array" });
      return;
    }

    res.json({ started: true, message: "Batch audit started" });

    const downloadsDir = path.join(process.cwd(), "downloads");
    let total = 0;
    let done = 0;
    const runId = `batch-${new Date().toISOString().replace(/:/g, "-").slice(0, 19)}`;

    for (const g of guidsData) {
      const guid = g.guid;
      const dir = path.join(downloadsDir, guid);
      if (!fs.existsSync(dir)) continue;

      const pdfs = fs.readdirSync(dir).filter(f => f.endsWith(".pdf"));
      if (pdfs.length === 0) continue;

      total++;
    }

    sseBroadcast("start", { total, runId });

    for (const g of guidsData) {
      const guid = g.guid;
      const dir = path.join(downloadsDir, guid);
      if (!fs.existsSync(dir)) continue;

      const pdfs = fs.readdirSync(dir).filter(f => f.endsWith(".pdf"));
      if (pdfs.length === 0) continue;

      const icd10 = g.icd10 || "";
      const items = g.items || [];
      const claimRows = items.map((item: any, i: number) => ({
        rowNumber: i + 2, bundleId: guid, nationalId: "", provider: "",
        serviceCategory: "MOH", itemCode: item.itemCode, itemDescription: item.itemDescription,
        qtyClaimed: item.qtyApproved ?? "1", qtyApproved: item.qtyApproved ?? "1",
        netApproved: item.netApproved ?? "0", icd10Code: icd10,
        admissionDate: g.admissionDate || "", dischargeDate: g.dischargeDate || "",
        actualAdmDate: "", reasonCode: "", reasonDesc: "", doctorRemark: "", guid,
      }));

      // Extract PDF to MD
      const pdfPath = path.join(dir, pdfs[0]);
      let mdPath = path.join(dir, `${guid}.md`);
      try {
        const mdText = await extractPdfText(pdfPath);
        fs.writeFileSync(mdPath, mdText, "utf-8");
      } catch (e) {
        logger.error(`[SERVER] PDF extract failed for ${guid}: ${e}`);
        done++;
        sseBroadcast("progress", { guid, status: "error", error: String(e), done, total, runId });
        continue;
      }

      // Run AI audit
      try {
        const result = await reviewDischargeReport(mdPath, claimRows);
        const excelData = {
          admissionDate: g.admissionDate || null,
          dischargeDate: g.dischargeDate || null,
          icd10,
          items: items.map((item: any) => ({ itemCode: item.itemCode, itemDescription: item.itemDescription })),
        };
        appendAuditResult(result, runId, guid, excelData, OUTPUT_DIR);
        done++;
        logger.info(`[SERVER] Batch audit ${done}/${total}: ${guid} → ${result.justification}`);
        sseBroadcast("progress", {
          guid, status: "ok", justification: result.justification,
          done, total, runId,
          fileNumber: result.fileNumber,
          justifiedCount: result.items.filter(i => i.justified).length,
          itemCount: result.items.length,
        });
      } catch (e) {
        done++;
        logger.error(`[SERVER] Audit failed for ${guid}: ${e}`);
        sseBroadcast("progress", { guid, status: "error", error: String(e), done, total, runId });
      }
    }

    generateMasterHtml(OUTPUT_DIR, runId);
    sseBroadcast("complete", { total: done, runId });
    logger.info(`[SERVER] Batch audit complete: ${done} claims`);
  } catch (e) {
    logger.error(`[SERVER] Batch audit error: ${e}`);
    sseBroadcast("error", { error: String(e) });
  }
});

// ── GET /api/status ──
app.get("/api/status", (_req, res) => {
  try {
    const ndjsonPath = path.join(OUTPUT_DIR, "audit-log.ndjson");
    if (!fs.existsSync(ndjsonPath)) { res.json({ total: 0, byStatus: {}, auditedGuids: [], last5: [] }); return; }

    const lines = fs.readFileSync(ndjsonPath, "utf-8").trim().split("\n").filter(Boolean);
    const entries = lines.map(l => JSON.parse(l));
    const byStatus: Record<string, number> = {};
    for (const e of entries) { byStatus[e.justification] = (byStatus[e.justification] || 0) + 1; }
    const auditedGuids = [...new Set(entries.map((e: any) => e.guid))];
    const last5 = entries.slice(-5).reverse().map((e: any) => ({
      guid: e.guid, justification: e.justification, fileNumber: e.fileNumber, runId: e.runId,
    }));

    res.json({ total: entries.length, byStatus, auditedGuids, last5 });
  } catch (e) {
    res.json({ total: 0, byStatus: {}, auditedGuids: [], last5: [], error: String(e) });
  }
});

// ── GET /api/downloads-status — scan downloads/ for PDF & MD status per GUID ──
app.get("/api/downloads-status", (_req, res) => {
  try {
    const downloadsDir = path.join(process.cwd(), "downloads");
    if (!fs.existsSync(downloadsDir)) {
      res.json({ guids: [], summary: { total: 0, pdfsReady: 0, mdsReady: 0, bothReady: 0 } });
      return;
    }

    const entries = fs.readdirSync(downloadsDir, { withFileTypes: true });
    const guids: Array<{
      guid: string;
      hasPdf: boolean;
      hasMd: boolean;
      pdfCount: number;
      pdfNames: string[];
      mdPath: string | null;
    }> = [];

    for (const entry of entries) {
      if (!entry.isDirectory()) continue;
      // Skip helper dirs like MD/, PDF/
      if (entry.name === "MD" || entry.name === "PDF") continue;

      const guidDir = path.join(downloadsDir, entry.name);
      const files = fs.readdirSync(guidDir);
      const pdfs = files.filter(f => f.toLowerCase().endsWith(".pdf"));
      const mdFile = files.find(f => f === `${entry.name}.md`);

      guids.push({
        guid: entry.name,
        hasPdf: pdfs.length > 0,
        hasMd: !!mdFile,
        pdfCount: pdfs.length,
        pdfNames: pdfs,
        mdPath: mdFile ? path.join(guidDir, mdFile) : null,
      });
    }

    guids.sort((a, b) => a.guid.localeCompare(b.guid));

    const summary = {
      total: guids.length,
      pdfsReady: guids.filter(g => g.hasPdf).length,
      mdsReady: guids.filter(g => g.hasMd).length,
      bothReady: guids.filter(g => g.hasPdf && g.hasMd).length,
    };

    res.json({ guids, summary });
  } catch (e) {
    logger.error(`[SERVER] downloads-status error: ${e}`);
    res.status(500).json({ error: String(e) });
  }
});

// ── Start ──
export function startServer() {
  fs.mkdirSync(path.join(process.cwd(), "uploads"), { recursive: true });
  fs.mkdirSync(OUTPUT_DIR, { recursive: true });
  app.listen(PORT, () => {
    logger.info("========================================");
    logger.info(`  🏥 NPHIES Audit Dashboard`);
    logger.info(`  http://localhost:${PORT}`);
    logger.info("========================================");
  });
}

if (require.main === module) {
  startServer();
}
