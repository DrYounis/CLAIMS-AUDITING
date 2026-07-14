import { Command } from "commander";
import { Orchestrator } from "./orchestrator";
import { consoleLogger } from "./logger";
import { config } from "./config";
import fs from "fs";
import path from "path";

const program = new Command();

program
  .name("claims-audit")
  .description("NPHIES Claims Audit Automation v2.0")
  .version("2.0.0")
  .requiredOption("--excel <path>", "Path to the NPHIES Excel claims file")
  .option("--headless", "Run browser in headless mode (hidden)", false)
  .option("--limit <n>", "Process only the first N bundles", (v) => parseInt(v, 10), 0)
  .option("--dry-run", "Skip NPHIES portal calls, generate CSV with Excel data only", false)
  .option("--skip-pdf", "Skip downloading and analyzing PDF attachments", false)
  .option("--wet", "Wet mode: quick live test (--limit 1 --skip-pdf, visible browser)", false)
  .option("--download-pdfs", "Download all PDFs for all GUIDs in the Excel (batch mode)", false)
  .option("--audit-all", "Run AI audit on all downloaded PDFs (batch mode, no browser)", false)
  .parse();

const opts = program.opts();

async function main(): Promise<void> {
  const excelPath = path.resolve(opts.excel);

  if (!fs.existsSync(excelPath)) {
    consoleLogger.error(`Excel file not found: ${excelPath}`);
    process.exit(1);
  }

  if (!opts.dryRun && !config.portals.nphies.username) {
    consoleLogger.warn("NPHIES_USERNAME is empty — NPHIES lookups will fail");
  }

  // Wet mode: enter OTP directly in browser, no terminal prompt
  if (opts.wet) {
    config.browser.otpMode = "manual";
  }

  try {
    const orchestrator = new Orchestrator();

    if (opts.downloadPdfs) {
      // Batch PDF download mode
      config.browser.otpMode = "manual";
      await orchestrator.downloadAllPdfs(excelPath, opts.limit || 0);
      return;
    }

    if (opts.auditAll) {
      // Batch AI audit mode — no browser needed, just DeepSeek API
      await orchestrator.auditAllPdfs(excelPath, opts.limit || 0);
      return;
    }

    await orchestrator.run({
      excelPath,
      headless: opts.wet ? false : (opts.headless || undefined),
      limit: opts.wet ? 1 : (opts.limit || 0),
      dryRun: opts.dryRun,
      skipPdf: opts.wet ? true : opts.skipPdf,
      keepOpen: opts.wet ? true : false,
    });
  } catch (error) {
    consoleLogger.error(error);
    process.exit(1);
  }
}

main();
