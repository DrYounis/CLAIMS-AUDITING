import fs from "fs";
import path from "path";
import readline from "readline";
import { Page, Browser, BrowserContext, Download } from "playwright";
import { config } from "../config";
import { NPHIESResult, NPHIESResultSchema, PDFAnalysisResult } from "../types";
import { createLimiter } from "../rate-limiter";
import { analyzePdf } from "../pdf-reader";
import { logger } from "../logger";
import Bottleneck from "bottleneck";

const DOWNLOAD_DIR = path.join(process.cwd(), "downloads");

function promptOtp(): Promise<string> {
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  return new Promise((resolve) => {
    rl.question("Enter NPHIES OTP: ", (answer) => {
      rl.close();
      resolve(answer.trim());
    });
  });
}

export class NPHIESValidator {
  private page: Page | null = null;
  private browser: Browser | null = null;
  private context: BrowserContext | null = null;
  private limiter: Bottleneck;
  private cache = new Map<string, NPHIESResult>();

  constructor() {
    this.limiter = createLimiter(config.rateLimit.nphies);
    fs.mkdirSync(DOWNLOAD_DIR, { recursive: true });
  }

  async launch(): Promise<void> {
    const { chromium } = await import("playwright");
    this.browser = await chromium.launch({
      headless: config.browser.headless,
      args: [
        "--no-sandbox",
        "--disable-blink-features=AutomationControlled",
        "--disable-dev-shm-usage",
        "--disable-gpu",
      ],
      slowMo: config.browser.slowMo,
    });

    this.context = await this.browser.newContext({
      viewport: config.browser.viewport,
      userAgent: config.browser.userAgent,
      locale: "en-US",
      acceptDownloads: true,
    });

    this.page = await this.context.newPage();
    await this.page.addInitScript(() => {
      Object.defineProperty(navigator, "webdriver", { get: () => undefined });
    });

    logger.info("NPHIES browser launched");
  }

  async login(): Promise<boolean> {
    if (!this.page) throw new Error("Browser not launched");

    logger.info("NPHIES: navigating to viewer portal (redirects to SSO)...");
    await this.page.goto(config.portals.nphies.viewerUrl, {
      waitUntil: "domcontentloaded",
      timeout: 60000,
    });

    await this.page.waitForTimeout(3000);

    const usernameSel = config.portals.nphies.selectors.kcUsername;
    const el = await this.page.$(usernameSel);
    if (el) {
      logger.info("NPHIES: filling username/password...");
      await this.page.fill(usernameSel, config.portals.nphies.username);
      await this.page.waitForTimeout(400);
      await this.page.fill(
        config.portals.nphies.selectors.kcPassword,
        config.portals.nphies.password,
      );
      await this.page.waitForTimeout(300);
      await this.page.click(config.portals.nphies.selectors.kcLoginBtn);
      logger.info("NPHIES: waiting for OTP field...");
    }

    await this.page.waitForTimeout(5000);

    const otpInput = await this.page.$("input[name='otp-number'], input#totp");
    if (otpInput) {
      logger.info("NPHIES: OTP field detected. Waiting for input...");
      const otp = await promptOtp();
      if (otp) {
        await otpInput.fill(otp);
        await this.page.waitForTimeout(300);
        await this.page.click(config.portals.nphies.selectors.kcLoginBtn);
        logger.info("NPHIES: OTP submitted.");
      }
    } else {
      logger.warn("NPHIES: OTP field not found, may already be logged in");
    }

    logger.info("NPHIES: waiting for login to complete...");
    let attempts = 0;
    const maxAttempts = 60;
    while (attempts < maxAttempts) {
      const url = this.page.url();
      if (
        url.includes("viewer.nphies.sa") &&
        !url.includes("sso.nphies.sa")
      ) {
        await this.page.waitForTimeout(2000);
        if (this.page.url().includes("viewer.nphies.sa") && !this.page.url().includes("sso.nphies.sa")) {
          logger.info(`NPHIES: login complete. URL: ${this.page.url()}`);
          return true;
        }
      }
      await this.page.waitForTimeout(1500);
      attempts++;
    }

    throw new Error(`NPHIES login timed out after ${maxAttempts} attempts. URL: ${this.page.url()}`);
  }

  async searchByBundleId(bundleId: string): Promise<NPHIESResult> {
    if (!this.page) throw new Error("Browser not launched");

    const cached = this.cache.get(bundleId);
    if (cached) {
      logger.debug(`NPHIES: cache hit for bundle ${bundleId}`);
      return cached;
    }

    return this.limiter.schedule(async () => {
      const result = await this._doSearch(bundleId);
      const validated = NPHIESResultSchema.parse(result);
      this.cache.set(bundleId, validated);
      return validated;
    });
  }

  async downloadAndAnalyzeAttachments(
    bundleId: string,
  ): Promise<PDFAnalysisResult[]> {
    if (!this.page) throw new Error("Browser not launched");

    const sel = config.portals.nphies.selectors;
    const bundleDir = path.join(DOWNLOAD_DIR, bundleId);
    fs.mkdirSync(bundleDir, { recursive: true });

    try {
      const moreBtn = await this.page.$(sel.moreDetailsBtn);
      if (moreBtn) {
        await moreBtn.click();
        await this.page.waitForTimeout(1500);
      }

      const suppTab = await this.page.$(sel.supportingTab);
      if (suppTab) {
        await suppTab.click();
        await this.page.waitForTimeout(1500);
      }

      const links = await this.page.$$(
        'a[href*="attachment"], a[download], button:has-text("Download"), a:has-text("Download"), a[href*=".pdf"]',
      );

      if (links.length === 0) {
        logger.debug(`No attachment links found for bundle ${bundleId}`);
        return [];
      }

      logger.info(`Found ${links.length} attachment(s) for bundle ${bundleId}`);
      const results: PDFAnalysisResult[] = [];

      for (let i = 0; i < links.length; i++) {
        try {
          const [download] = await Promise.all([
            this.page.waitForEvent("download", { timeout: 15000 }),
            links[i].click(),
          ]);

          const suggestedName = download.suggestedFilename() ?? `attachment_${i + 1}.pdf`;
          const destPath = path.join(bundleDir, suggestedName);
          await download.saveAs(destPath);

          logger.info(`Downloaded: ${suggestedName} (${bundleId})`);

          if (suggestedName.toLowerCase().endsWith(".pdf")) {
            const analysis = await analyzePdf(destPath);
            results.push(analysis);
            logger.info(`PDF analyzed: ${analysis.status} — ${analysis.fileName}`);
          }
        } catch (e) {
          logger.warn(`Download ${i + 1} failed for bundle ${bundleId}: ${e}`);
        }
      }

      return results;
    } catch (e) {
      logger.error(`Attachment download failed for bundle ${bundleId}: ${e}`);
      return [];
    }
  }

  private async _doSearch(bundleId: string): Promise<NPHIESResult> {
    if (!this.page) throw new Error("No page available");

    const sel = config.portals.nphies.selectors;

    const currentUrl = this.page.url();
    logger.info(`NPHIES search starting. Current URL: ${currentUrl}`);

    if (!currentUrl.includes("tracking/claim") && !currentUrl.includes("solutions/list")) {
      logger.info(`NPHIES: navigating to viewer URL: ${config.portals.nphies.viewerUrl}`);
      await this.page.goto(config.portals.nphies.viewerUrl, {
        waitUntil: "domcontentloaded",
        timeout: 30000,
      });
      await this.page.waitForTimeout(3000);
      logger.info(`NPHIES: after navigation, URL: ${this.page.url()}`);
    }

    try {
      const dateRange = await this.page.$(sel.dateRangeSelect);
      if (dateRange) {
        await dateRange.click();
        await this.page.waitForTimeout(500);
        const opt = await this.page.$(sel.dateRangeOption);
        if (opt) {
          await opt.click();
          await this.page.waitForTimeout(500);
        }
      }
    } catch {}

    try {
      const addBtn = await this.page.$(sel.specifierAddBtn);
      if (addBtn) {
        await addBtn.click();
        await this.page.waitForTimeout(1000);

        const typeSel = await this.page.$(sel.specifierTypeSelect);
        if (typeSel) {
          await typeSel.click();
          await this.page.waitForTimeout(500);
          const bundleOpt = await this.page.$(sel.specifierTypeOption);
          if (bundleOpt) {
            await bundleOpt.click();
            await this.page.waitForTimeout(500);
          }
        }

        const inp = await this.page.$(sel.specifierValueInput);
        if (inp) {
          await inp.fill(bundleId);
          await this.page.waitForTimeout(300);
        }
      }
    } catch {}

    try {
      const searchBtn = await this.page.$(sel.searchBtn);
      if (searchBtn) {
        await searchBtn.click();
        await this.page.waitForTimeout(5000);
      }
      logger.info(`NPHIES: after search, URL: ${this.page.url()}`);
      const bodyText = (await this.page.textContent("body") ?? "").slice(0, 500);
      logger.info(`NPHIES: page body preview: ${bodyText.replace(/\s+/g, ' ').trim()}`);
    } catch {}

    try {
      const firstRow = await this.page.$(sel.resultRow);
      if (firstRow) {
        logger.info("NPHIES: found result row");
        await firstRow.click();
        await this.page.waitForTimeout(2000);

        const allText = await this.page.textContent("body") ?? "";

        const admMatch = allText.match(/(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})/);
        const admissionDate = admMatch ? admMatch[1] : null;

        return {
          status: "FOUND",
          bundleId,
          claimStatus: "FOUND",
          approvalNumber: null,
          admissionDate,
          dischargeDate: null,
          fileNumber: null,
          patientId: null,
          patientName: null,
          coverageStart: null,
          coverageEnd: null,
          coverageActive: null,
          attachmentsCount: 0,
          rawStatus: "FOUND",
          error: null,
        };
      } else {
        logger.info("NPHIES: no result row found");
      }
    } catch (e) {
      logger.info(`NPHIES: result row check error: ${e}`);
    }

    return {
      status: "NOT_FOUND",
      bundleId,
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
      error: null,
    };
  }

  async close(): Promise<void> {
    if (this.browser) {
      await this.browser.close();
      logger.info("NPHIES browser closed");
    }
  }

  getCacheSize(): number {
    return this.cache.size;
  }
}
