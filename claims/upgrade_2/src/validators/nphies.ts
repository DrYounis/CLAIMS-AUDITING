import fs from "fs";
import path from "path";
import readline from "readline";
import { execSync } from "child_process";
import { Page, BrowserContext, Download, chromium } from "playwright";
import { config } from "../config";
import { NPHIESResult, NPHIESResultSchema, PDFAnalysisResult } from "../types";
import { createLimiter } from "../rate-limiter";
import { analyzePdf } from "../pdf-reader";
import { logger } from "../logger";
import Bottleneck from "bottleneck";

const DOWNLOAD_DIR = path.join(process.cwd(), "downloads");
const SESSION_DIR = path.join(process.cwd(), "browser-session");

function tryGetOtpFromMessages(): string | null {
  try {
    // Query Mac Messages SQLite DB for the most recent 6-digit code
    const result = execSync(
      `sqlite3 ~/Library/Messages/chat.db "SELECT text FROM message WHERE text LIKE '%' || char(10) || '%' OR text GLOB '*[0-9][0-9][0-9][0-9][0-9][0-9]*' ORDER BY date DESC LIMIT 5;" 2>/dev/null`,
      { encoding: "utf-8", timeout: 3000 },
    );
    const lines = result.split("\n").filter(Boolean);
    for (const line of lines) {
      const match = line.match(/\b(\d{6})\b/);
      if (match) {
        logger.info(`[OTP] Auto-detected from Messages: ${match[1]}`);
        return match[1];
      }
    }
  } catch {
    // Messages DB not accessible
  }
  return null;
}

function promptOtp(): Promise<string> {
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });

  // Try auto-read from Mac Messages first
  const autoOtp = tryGetOtpFromMessages();
  if (autoOtp) {
    return Promise.resolve(autoOtp);
  }

  return new Promise((resolve) => {
    rl.question("\n  Enter NPHIES OTP: ", (answer) => {
      rl.close();
      resolve(answer.trim());
    });
  });
}

function delay(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms));
}

export class NPHIESValidator {
  private page: Page | null = null;
  private context: BrowserContext | null = null;
  private limiter: Bottleneck;
  private cache = new Map<string, NPHIESResult>();

  constructor() {
    this.limiter = createLimiter(config.rateLimit.nphies);
    fs.mkdirSync(DOWNLOAD_DIR, { recursive: true });
    fs.mkdirSync(SESSION_DIR, { recursive: true });
  }

  async launch(): Promise<void> {
    logger.info("Launching browser with session persistence...");
    logger.info(`Session dir: ${SESSION_DIR}`);

    // Clean up stale Chromium lock files from crashed sessions
    for (const lockFile of ["SingletonLock", "SingletonSocket", "SingletonCookie"]) {
      const lockPath = path.join(SESSION_DIR, lockFile);
      try { if (fs.existsSync(lockPath)) { fs.unlinkSync(lockPath); logger.debug(`Cleaned stale lock: ${lockFile}`); } } catch {}
    }
    // Also clean Default/LOCK — Chromium leaves this after crashes
    const defaultLock = path.join(SESSION_DIR, "Default", "LOCK");
    try { if (fs.existsSync(defaultLock)) { fs.unlinkSync(defaultLock); logger.debug("Cleaned stale Default/LOCK"); } } catch {}

    const launchCtx = async () => {
      return chromium.launchPersistentContext(SESSION_DIR, {
        headless: config.browser.headless,
        args: [
          "--no-sandbox",
          "--disable-blink-features=AutomationControlled",
          "--disable-dev-shm-usage",
          "--disable-gpu",
        ],
        viewport: config.browser.viewport,
        userAgent: config.browser.userAgent,
        locale: "en-US",
        acceptDownloads: true,
        slowMo: config.browser.slowMo,
      });
    };

    try {
      this.context = await launchCtx();
    } catch (e) {
      logger.warn(`[LAUNCH] First attempt failed: ${e}`);
      logger.info("[LAUNCH] Nuking browser-session/ and retrying fresh...");
      try { fs.rmSync(SESSION_DIR, { recursive: true, force: true }); } catch {}
      fs.mkdirSync(SESSION_DIR, { recursive: true });
      this.context = await launchCtx();
    }

    await this.context.addInitScript(() => {
      Object.defineProperty(navigator, "webdriver", { get: () => undefined });
    });

    this.page = this.context.pages()[0] || await this.context.newPage();
    logger.info("Browser launched with persistent session directory.");
  }

  async login(): Promise<boolean> {
    if (!this.page) throw new Error("Browser not launched");

    // Session pre-check: if page is already on viewer, skip login entirely
    const currentPageUrl = this.page.url();
    if (currentPageUrl.includes("viewer.nphies.sa") && !currentPageUrl.includes("sso.nphies.sa")) {
      logger.info(`[LOGIN] Session still warm — already on viewer: ${currentPageUrl}`);
      return true;
    }

    // Step 1: Try to navigate to viewer portal
    logger.info("[LOGIN] Navigating to viewer portal...");
    try {
      await this.page.goto(config.portals.nphies.viewerUrl, {
        waitUntil: "domcontentloaded",
        timeout: 60000,
      });
    } catch (e) {
      logger.warn(`[LOGIN] Navigation timeout: ${e}`);
    }
    await delay(5000);

    const url = this.page.url();
    logger.info(`[LOGIN] Current URL: ${url}`);
    await this.page.screenshot({ path: "debug-step1-after-nav.png" });

    // Check 1: If on viewer and not on SSO → already logged in
    if (url.includes("viewer.nphies.sa") && !url.includes("sso.nphies.sa")) {
      logger.info("[LOGIN] Already on viewer portal — session active!");
      await this.page.screenshot({ path: "debug-login-already-in.png" });
      return true;
    }

    // Check 2: If page shows "already logged in" message
    const pageText = await this.page.textContent("body") ?? "";
    if (pageText.includes("already logged in") || pageText.includes("already logged") || pageText.includes("Sign Out") || pageText.includes("Logout")) {
      logger.info("[LOGIN] Already logged in page detected.");
      await this.page.screenshot({ path: "debug-login-already-in.png" });

      // Try clicking "Continue" if available
      try {
        const continueBtn = await this.page.$('button:has-text("Continue"), a:has-text("Continue"), button:has-text("continue")');
        if (continueBtn) {
          await continueBtn.click();
          await delay(8000);
          logger.info(`[LOGIN] After continue: ${this.page.url()}`);
          if (this.page.url().includes("viewer.nphies.sa")) {
            logger.info("[LOGIN] Session restored successfully!");
            return true;
          }
        }
      } catch {}

      // Fallback: navigate directly to viewer
      logger.info("[LOGIN] Navigating directly to viewer portal...");
      await this.page.goto(config.portals.nphies.viewerUrl, {
        waitUntil: "domcontentloaded",
        timeout: 30000,
      });
      await delay(10000);
      logger.info(`[LOGIN] After direct navigate: ${this.page.url()}`);
      await this.page.screenshot({ path: "debug-login-direct-nav.png" });
      if (this.page.url().includes("viewer.nphies.sa")) {
        logger.info("[LOGIN] Successfully on viewer portal.");
        return true;
      }
    }

    // Step 2: Full login flow (only if not already logged in)
    logger.info("[LOGIN] Not logged in. Starting login flow...");

    const usernameSel = config.portals.nphies.selectors.kcUsername;
    let el = await this.page.$(usernameSel);
    if (!el) {
      logger.warn("[LOGIN] Username field not found. Waiting 5s and retrying...");
      await delay(5000);
      el = await this.page.$(usernameSel);
    }

    if (!el) {
      logger.error("[LOGIN] Still no username field. Saving debug screenshot...");
      await this.page.screenshot({ path: "debug-step2-no-username.png" });
      throw new Error("Login form not found. Check debug screenshots.");
    }

    // Verify credentials
    const uname = config.portals.nphies.username;
    const pass = config.portals.nphies.password;
    if (!uname || uname.length < 3) {
      throw new Error("NPHIES_USERNAME not set in .env");
    }
    if (!pass || pass.length < 3) {
      throw new Error("NPHIES_PASSWORD not set in .env");
    }

    logger.info(`[LOGIN] Filling username (${uname})...`);
    await el.fill(uname);
    await delay(400);
    await this.page.fill(config.portals.nphies.selectors.kcPassword, pass);
    logger.info("[LOGIN] Password filled.");
    await delay(300);
    logger.info("[LOGIN] Clicking login button...");
    await this.page.click(config.portals.nphies.selectors.kcLoginBtn);
    logger.info("[LOGIN] Credentials submitted.");

    // Step 3: Handle OTP
    if (config.browser.otpMode === "manual") {
      // Manual mode: skip selector hunt, detect OTP page by URL
      logger.info("[LOGIN] Manual OTP mode — checking for OTP page...");
      await delay(3000);
      const otpUrl = this.page.url();
      if (otpUrl.includes("login-actions/authenticate")) {
        logger.info("[LOGIN] OTP page detected — enter code directly in browser window.");
        logger.info("[LOGIN] Waiting for you to complete OTP in browser (no terminal prompt)...");
      } else {
        logger.info(`[LOGIN] No OTP page at ${otpUrl} — may have logged in directly. Proceeding...`);
      }
    } else {
      // Auto mode: hunt for OTP input field
      logger.info("[LOGIN] Waiting for OTP input field...");
      let otpInput: Awaited<ReturnType<Page["$"]>> = null;
      const otpSelectors = [
        "input[name='otp-number']",
        "input#totp",
        "input[name='otp']",
        "input[placeholder*='otp' i]",
        "input[placeholder*='رمز' i]",
        "input[type='text'][maxlength='6']",
        "input[type='text'][maxlength='7']",
        "input[id*='otp' i]",
      ];

      for (const sel of otpSelectors) {
        try {
          otpInput = await this.page.waitForSelector(sel, { timeout: 10000 });
          if (otpInput) {
            logger.info(`[LOGIN] Found OTP field: ${sel}`);
            break;
          }
        } catch {
          logger.debug(`[LOGIN] OTP selector not found: ${sel}`);
        }
      }

      if (otpInput) {
        logger.info("[LOGIN] OTP field detected. Please enter the code from your phone/email.");
        const otp = await promptOtp();
        if (otp) {
          await otpInput.fill(otp);
          await delay(300);

          // Try clicking submit, then fall back to pressing Enter
          let submitted = false;
          const loginBtnSelectors = [
            config.portals.nphies.selectors.kcLoginBtn,
            "button[type='submit']",
            "#kc-login",
            "input[type='submit']",
            'button:has-text("Sign in")',
            'button:has-text("Login")',
            'button:has-text("Verify")',
            'button:has-text("Submit")',
            'button:has-text("تسجيل")',
          ];
          for (const btnSel of loginBtnSelectors) {
            try {
              const btn = await this.page!.$(btnSel);
              if (btn) {
                await btn.click();
                logger.info(`[LOGIN] Clicked submit: ${btnSel}`);
                submitted = true;
                break;
              }
            } catch {}
          }

          if (!submitted) {
            // Fallback: press Enter on the OTP field
            await otpInput.press("Enter");
            logger.info("[LOGIN] Pressed Enter on OTP field");
          }

          logger.info("[LOGIN] OTP submitted.");
        }
      } else {
        logger.warn("[LOGIN] OTP field not found. Screenshot saved.");
        await this.page.screenshot({ path: "debug-step3-no-otp.png" });
      }
    }

    // Step 4: Wait for redirect to viewer
    logger.info("[LOGIN] Waiting for redirect to viewer...");
    let attempts = 0;
    const maxAttempts = 80;
    while (attempts < maxAttempts) {
      const currentUrl = this.page.url();
      if (attempts % 5 === 0) {
        logger.info(`[LOGIN] Waiting for redirect... (${attempts + 1}/${maxAttempts}) URL: ${currentUrl}`);
      }
      if (currentUrl.includes("viewer.nphies.sa") && !currentUrl.includes("sso.nphies.sa")) {
        await delay(2000);
        if (this.page.url().includes("viewer.nphies.sa") && !this.page.url().includes("sso.nphies.sa")) {
          logger.info(`[LOGIN] Login complete! URL: ${this.page.url()}`);
          await this.page.screenshot({ path: "debug-step4-login-success.png" });
          logger.info("[LOGIN] Waiting for dashboard to stabilize...");
          await delay(10000);
          return true;
        }
      }
      await delay(1500);
      attempts++;
    }

    const finalUrl = this.page.url();
    logger.warn(`[LOGIN] Login timed out. Final URL: ${finalUrl}`);
    await this.page.screenshot({ path: "debug-step5-login-timeout.png" });

    if (finalUrl.includes("viewer.nphies.sa")) {
      logger.info("[LOGIN] On viewer domain, accepting as logged in.");
      return true;
    }

    throw new Error(`NPHIES login timed out. Final URL: ${finalUrl}. Check debug screenshots.`);
  }

  async navigateToClaimSearch(): Promise<void> {
    if (!this.page) throw new Error("No page available");

    logger.info("[NAV] Navigating to claim search page...");

    // Try to navigate to the claim tracking page
    await this.page.goto(config.portals.nphies.viewerUrl, {
      waitUntil: "domcontentloaded",
      timeout: 30000,
    });
    await delay(3000);
    logger.info(`[NAV] Page loaded. URL: ${this.page.url()}`);
    await this.page.screenshot({ path: "debug-step6-after-nav.png" });
  }

  async searchByGuid(guid: string): Promise<NPHIESResult> {
    if (!this.page) throw new Error("Browser not launched");

    const cached = this.cache.get(guid);
    if (cached) {
      logger.debug(`[SEARCH] Cache hit for GUID ${guid}`);
      return cached;
    }

    return this.limiter.schedule(async () => {
      const result = await this._doSearch(guid);
      const validated = NPHIESResultSchema.parse(result);
      this.cache.set(guid, validated);
      return validated;
    });
  }

  async searchByBundleId(bundleId: string): Promise<NPHIESResult> {
    return this.searchByGuid(bundleId);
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
        await delay(1500);
      }

      const suppTab = await this.page.$(sel.supportingTab);
      if (suppTab) {
        await suppTab.click();
        await delay(1500);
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

  private async _expandAndDownloadMedicalDocs(bundleId: string): Promise<string[]> {
    if (!this.page) return [];

    const sel = config.portals.nphies.selectors;
    const keywords = config.audit.medicalDocKeywords;
    const bundleDir = path.join(DOWNLOAD_DIR, bundleId);
    fs.mkdirSync(bundleDir, { recursive: true });

    // Use CDP to set download path — browser handles downloads natively (fixes extension/name issues)
    try {
      const cdp = await this.page.context().newCDPSession(this.page);
      await cdp.send("Browser.setDownloadBehavior", {
        behavior: "allow",
        downloadPath: bundleDir,
        eventsEnabled: true,
      });
      logger.info(`[MEDICAL] CDP download path set: ${bundleDir}`);
    } catch (e) {
      logger.warn(`[MEDICAL] CDP download setup failed, using Playwright events: ${e}`);
    }

    // Step A: Click "Show More Details" (retry up to 4 times with waitForSelector)
    logger.info("[MEDICAL] Expanding details (looking for Show More)...");
    let moreClicked = false;
    for (let attempt = 0; attempt < 4 && !moreClicked; attempt++) {
      if (attempt > 0) {
        logger.info(`[MEDICAL] Show More retry ${attempt}/4...`);
        await delay(4000);
      }
      try {
        const moreSelectors = sel.moreDetailsBtn.split(", ");
        for (const btnSel of moreSelectors) {
          try {
            const btn = await this.page!.waitForSelector(btnSel.trim(), { timeout: 6000, state: "visible" });
            if (btn) {
              await btn.scrollIntoViewIfNeeded();
              await delay(300);
              await btn.click();
              logger.info(`[MEDICAL] Clicked Show More: ${btnSel.trim()}`);
              moreClicked = true;
              break;
            }
          } catch {}
        }
      } catch {}
    }
    if (moreClicked) {
      await delay(4000); // longer wait for expansion animation
    } else {
      logger.info("[MEDICAL] No 'Show More Details' button after retries, continuing...");
    }

    // Step B: Click "Supporting Info" tab (retry up to 3 times)
    logger.info("[MEDICAL] Looking for Supporting Info tab...");
    let suppTabClicked = false;
    for (let attempt = 0; attempt < 3 && !suppTabClicked; attempt++) {
      if (attempt > 0) {
        logger.info(`[MEDICAL] Supporting Info retry ${attempt}/3...`);
        await delay(3000);
      }
      try {
        const suppSelectors = sel.supportingTab.split(", ");
        for (const tabSel of suppSelectors) {
          try {
            const tab = await this.page!.waitForSelector(tabSel.trim(), { timeout: 8000 });
            if (tab) {
              await tab.click();
              logger.info(`[MEDICAL] Clicked Supporting Info: ${tabSel.trim()}`);
              suppTabClicked = true;
              break;
            }
          } catch {}
        }
      } catch {}
    }

    if (suppTabClicked) {
      await delay(4000);
      // Wait for table or any content
      try {
        await this.page!.waitForSelector("table, .mat-mdc-table, [role='table']", { timeout: 8000 });
        logger.info("[MEDICAL] Supporting Info content loaded.");
      } catch {
        logger.info("[MEDICAL] No table element found, scanning raw page...");
      }
    } else {
      logger.info("[MEDICAL] No Supporting Info tab found after retries.");
      await this.page.screenshot({ path: "debug-no-supporting-tab.png" });
    }

    // Step C: Download PDFs — paginate if needed (attachments spread across pages)
    const pageCount = await this._detectPagination();
    if (pageCount > 1) logger.info(`[MEDICAL] Pagination: ${pageCount} pages. Scanning all.`);
    const allDownloaded: string[] = [];

    for (let pageNum = 1; pageNum <= pageCount; pageNum++) {
      if (pageNum > 1) {
        logger.info(`[MEDICAL] Navigating to page ${pageNum}/${pageCount}...`);
        const moved = await this._goToNextPage();
        if (!moved) { logger.warn(`[MEDICAL] Failed to navigate to page ${pageNum}, stopping.`); break; }
        await delay(3000);
      }

      logger.info(`[MEDICAL] Scanning page ${pageNum} for document links...`);
      let pdfElements: any[] = [];
      // Try multiple locators: ".pdf" text, then "View" links in attachment rows
      const locators = [
        { name: 'text=.pdf',        selector: 'text=.pdf' },
        { name: 'View links',       selector: 'section.clickable:has-text("View")' },
        { name: 'clickable View',   selector: '.clickable:has-text("View")' },
        { name: 'mat-tooltip View', selector: '.mat-mdc-tooltip-trigger:has-text("View (")' },
      ];
      for (const loc of locators) {
        try {
          await this.page!.waitForSelector(loc.selector, { timeout: 8000 });
          pdfElements = await this.page!.locator(loc.selector).all();
          if (pdfElements.length > 0) {
            logger.info(`[MEDICAL] Page ${pageNum}: found ${pdfElements.length} element(s) via "${loc.name}"`);
            break;
          }
        } catch { /* try next locator */ }
      }

      if (pdfElements.length > 0) {
        logger.info(`[MEDICAL] Page ${pageNum}: found ${pdfElements.length} element(s)`);
      }

      for (let i = 0; i < pdfElements.length; i++) {
        try {
          const el = pdfElements[i];
          const elText = await el.textContent();
          const visibleName = (elText?.trim() ?? `medical_${allDownloaded.length + 1}.pdf`).replace(/[\/:*?"<>|]/g, "_");
          logger.info(`[MEDICAL] Page ${pageNum} #${i + 1}: "${visibleName.slice(0, 120)}"`);

          // Intercept the download request to capture Binary/attachment URL
          let downloadUrl = "";
          const requestPromise = new Promise<string>((resolve) => {
            const onRequest = (request: any) => {
              const url = request.url();
              if (url.includes("Binary") || url.includes("attachment") || url.includes(".pdf") || url.includes("Document") || url.includes("download")) {
                downloadUrl = url;
                resolve(url);
              }
            };
            this.page!.on("request", onRequest);
            setTimeout(() => {
              this.page!.off("request", onRequest);
              resolve("");
            }, 15000);
          });

          await el.click();
          downloadUrl = await requestPromise;

          if (downloadUrl) {
            logger.info(`[MEDICAL] Page ${pageNum}: caught download URL: ${downloadUrl.slice(0, 120)}...`);
            const pdfData = await this.page!.evaluate(async (url) => {
              const res = await fetch(url, { credentials: "include" });
              const blob = await res.blob();
              return new Promise<string>((resolve) => {
                const reader = new FileReader();
                reader.onloadend = () => resolve(reader.result as string);
                reader.readAsDataURL(blob);
              });
            }, downloadUrl);

            const base64Data = pdfData.split(",")[1];
            const buffer = Buffer.from(base64Data, "base64");
            const destPath = path.join(bundleDir, visibleName.endsWith(".pdf") ? visibleName : `${visibleName}.pdf`);
            fs.writeFileSync(destPath, buffer);
            allDownloaded.push(destPath);
            logger.info(`[MEDICAL] ✅ Downloaded (page ${pageNum}): ${path.basename(destPath)} (${buffer.length} bytes)`);
          } else {
            logger.info(`[MEDICAL] Page ${pageNum}: no Binary URL, trying download event...`);
            try {
              const [download] = await Promise.all([
                this.page!.waitForEvent("download", { timeout: 10000 }),
                el.click(),
              ]);
              let name = visibleName;
              if (!name.endsWith(".pdf")) name += ".pdf";
              const destPath = path.join(bundleDir, name);
              await download.saveAs(destPath);
              if (fs.existsSync(destPath) && fs.statSync(destPath).size > 0) {
                allDownloaded.push(destPath);
                logger.info(`[MEDICAL] ✅ Downloaded (page ${pageNum}, fallback): ${name} (${fs.statSync(destPath).size} bytes)`);
              }
            } catch {
              logger.warn(`[MEDICAL] Page ${pageNum} #${i + 1}: both methods failed`);
            }
          }
        } catch {
          logger.warn(`[MEDICAL] Page ${pageNum} #${i + 1} failed, skipping...`);
        }
      }
    }

    if (allDownloaded.length === 0) {
      logger.info("[MEDICAL] No documents downloaded across all pages.");
      // Dump last page HTML for debugging
      try {
        const html = await this.page!.content();
        fs.writeFileSync(path.join(bundleDir, "debug-page.html"), html);
        logger.info(`[MEDICAL] Page HTML saved to ${bundleDir}/debug-page.html`);
      } catch {}
    } else {
      logger.info(`[MEDICAL] ✅ Downloaded ${allDownloaded.length} PDF(s) total across ${pageCount} page(s).`);
    }

    return allDownloaded;
  }

  /** Parse paginator: Angular Material OR custom NPHIES "app-list-paginator" → returns page count */
  private async _detectPagination(): Promise<number> {
    if (!this.page) return 1;
    // Try standard Angular Material paginator first, then custom NPHIES paginator
    const rangeSels = [
      ".mat-mdc-paginator-range-label",
      ".mat-paginator-range-label",
      ".list-view-paginator-results-count",   // NPHIES custom paginator
      ".paginator .list-view-paginator-results-count",
      "app-list-paginator .list-view-paginator-results-count",
    ];
    for (const sel of rangeSels) {
      try {
        const text = await this.page.textContent(sel);
        if (text && /\d/.test(text)) {
          const m = text.match(/of\s+(\d+)/i);
          if (m) {
            const total = parseInt(m[1], 10);
            if (total === 0) { logger.info(`[PAGINATION] 0 total items — no pages`); return 1; }
            const perPageMatch = text.match(/(\d+)\s*[-–]\s*(\d+)\s+of/i);
            const perPage = perPageMatch ? parseInt(perPageMatch[2], 10) - parseInt(perPageMatch[1], 10) + 1 : 10;
            const pages = Math.ceil(total / perPage);
            logger.info(`[PAGINATION] ${total} items, ~${perPage}/page → ${pages} pages (via ${sel})`);
            return pages;
          }
          // Fallback: just "1 - N" format (the visible range on current page)
          const rangeMatch = text.match(/(\d+)\s*[-–]\s*(\d+)/);
          if (rangeMatch && parseInt(rangeMatch[2]) >= parseInt(rangeMatch[1])) {
            const lastOnPage = parseInt(rangeMatch[2]);
            // If showing items 1-N where N > 0, check if there's a next page button
            const nextBtn = await this.page.$(".list-view-paginator-action.action-next:not([disabled]), button[title='Next Page']:not([disabled])");
            if (nextBtn) {
              logger.info(`[PAGINATION] Found next-page button with range "${text.trim()}" — at least 2 pages`);
              return 2; // safe minimum
            }
            logger.info(`[PAGINATION] Range "${text.trim()}" but no next button — assuming 1 page`);
          }
        }
      } catch { /* try next selector */ }
    }
    // Last resort: check if a "next page" button exists at all
    try {
      const nextBtn = await this.page.$(".list-view-paginator-action.action-next:not([disabled]), button[title='Next Page']:not([disabled])");
      if (nextBtn) {
        logger.info("[PAGINATION] Next-page button visible — assuming at least 2 pages");
        return 2;
      }
    } catch {}
    return 1;
  }

  /** Click paginator "next page" button — handles both Angular Material and NPHIES custom */
  private async _goToNextPage(): Promise<boolean> {
    if (!this.page) return false;
    const nextSels = [
      // NPHIES custom paginator
      ".list-view-paginator-action.action-next:not([disabled])",
      "button[title='Next Page']:not([disabled])",
      // Angular Material 15+
      ".mat-mdc-paginator-navigation-next button:not([disabled])",
      ".mat-mdc-paginator-navigation-next:not(.mat-mdc-paginator-disabled)",
      // Angular Material legacy
      "button[aria-label='Next page']:not([disabled])",
      ".mat-paginator-navigation-next:not(.mat-paginator-disabled)",
    ];
    for (const sel of nextSels) {
      try {
        const btn = await this.page.$(sel);
        if (btn) { await btn.click(); await delay(2000); return true; }
      } catch {}
    }
    return false;
  }

  private async _doSearch(guid: string): Promise<NPHIESResult> {
    if (!this.page) throw new Error("No page available");

    const sel = config.portals.nphies.selectors;
    logger.info(`[SEARCH] Starting search for GUID: ${guid}`);
    logger.info(`[SEARCH] Current URL: ${this.page.url()}`);

    // Step 1: Navigate to claim search page (skip if already there — but NOT on detail page)
    const currentUrl = this.page.url();
    const isOnDetailPage = currentUrl.includes("/tracking/claim/detail");
    const isOnClaimSearch = !isOnDetailPage &&
                            currentUrl.includes("viewer.nphies.sa") &&
                            currentUrl.includes("/tracking/claim") &&
                            !currentUrl.includes("sso.nphies.sa");

    if (isOnClaimSearch) {
      logger.info("[SEARCH] Already on claim search page, skipping navigation.");
      // Brief pause for any in-progress animations
      await delay(2000);
    } else {
      logger.info("[SEARCH] Step 1: Navigating to claim search page...");
      await this.page.goto(config.portals.nphies.viewerUrl, {
        waitUntil: "domcontentloaded",
        timeout: 30000,
      });
      logger.info("[SEARCH] Waiting for page to stabilize...");
      await delay(12000);
    }
    await this.page.screenshot({ path: "debug-search-ready.png" });

    // Step 2: Set date range to "Last 6 months"
    logger.info("[SEARCH] Step 2: Setting date range to 6 months...");
    try {
      const dateRange = await this.page.waitForSelector(sel.dateRangeSelect, { timeout: 15000 });
      logger.info("[SEARCH] Found date range dropdown, clicking...");
      await dateRange.click();
      await delay(3000);
      await this.page.screenshot({ path: "debug-date-dropdown.png" });

      const opt = await this.page.$(sel.dateRangeOption);
      if (opt) {
        await opt.click();
        logger.info("[SEARCH] Date range set to 6 months");
      } else {
        const allOptions = await this.page.$$("mat-option");
        for (const option of allOptions) {
          const text = await option.textContent();
          if (text && text.includes("6")) {
            await option.click();
            logger.info(`[SEARCH] Selected: "${text.trim()}"`);
            break;
          }
        }
      }
      await delay(3000);
      await this.page.screenshot({ path: "debug-date-set.png" });
    } catch (e) {
      logger.warn(`[SEARCH] Date range failed: ${e}`);
    }

    // Step 3: Click "Add Specifier" → enable "Bundle ID"
    logger.info("[SEARCH] Step 3: Adding specifier (Bundle ID)...");
    try {
      const specifierBtnSelectors = [
        sel.specifierAddBtn,
        'button.pink',
        'button:has-text("Add Specifier")',
        'button:has-text("Specifier")',
        'button:has-text("Add")',
      ];

      let addBtnClicked = false;
      for (const btnSel of specifierBtnSelectors) {
        try {
          const addBtn = await this.page.$(btnSel);
          if (addBtn) {
            await addBtn.click();
            logger.info(`[SEARCH] Clicked specifier: ${btnSel}`);
            addBtnClicked = true;
            break;
          }
        } catch {}
      }

      if (!addBtnClicked) {
        logger.warn("[SEARCH] Could not find Add Specifier");
        await this.page.screenshot({ path: "debug-no-specifier.png" });
      } else {
        // Wait for dropdown/panel to appear
        logger.info("[SEARCH] Waiting for specifier panel to appear...");
        await delay(3000);
        await this.page.screenshot({ path: "debug-specifier-opened.png" });

        // Check "Bundle ID" checkbox
        const checkboxSelectors = [
          sel.specifierCheckbox,
          'label:has-text("Bundle ID")',
          'mat-checkbox:has-text("Bundle ID")',
          'input[aria-label*="Bundle ID"]',
          'span:has-text("Bundle ID")',
        ];

        for (const cbSel of checkboxSelectors) {
          try {
            const cb = await this.page.$(cbSel);
            if (cb) {
              await cb.click();
              logger.info(`[SEARCH] Checked Bundle ID: ${cbSel}`);
              break;
            }
          } catch {}
        }
        // Dismiss the specifier dropdown overlay (Angular Material cdk-overlay-backdrop)
        await delay(500);
        await this.page.keyboard.press("Escape");
        logger.info("[SEARCH] Dismissed specifier overlay (Escape)");
        await delay(1000);
        await this.page.screenshot({ path: "debug-specifier-set.png" });
      }
    } catch (e) {
      logger.warn(`[SEARCH] Specifier failed: ${e}`);
    }

    // Step 4: Enter GUID
    logger.info(`[SEARCH] Step 4: Entering GUID: ${guid}`);
    try {
      const inp = await this.page.$(sel.specifierValueInput);
      if (inp) {
        await inp.fill(guid);
        logger.info("[SEARCH] GUID entered");
      } else {
        const allInputs = await this.page.$$("input[type='text']");
        if (allInputs.length > 0) {
          await allInputs[allInputs.length - 1].fill(guid);
          logger.info("[SEARCH] GUID entered (fallback)");
        }
      }
    } catch (e) {
      logger.warn(`[SEARCH] GUID entry failed: ${e}`);
    }

    await delay(2000);
    await this.page.screenshot({ path: "debug-before-search.png" });

    // Step 5: Submit search (Enter avoids Angular overlay blocking clicks)
    logger.info("[SEARCH] Step 5: Submitting search...");
    try {
      await this.page.keyboard.press("Enter");
      logger.info("[SEARCH] Submitted via Enter");
    } catch {
      // Fallback: try clicking the search button
      try {
        const searchBtn = await this.page.$(sel.searchBtn);
        if (searchBtn) {
          await searchBtn.click();
          logger.info("[SEARCH] Submitted via click (fallback)");
        }
      } catch (e2) {
        logger.warn(`[SEARCH] Search submit failed: ${e2}`);
      }
    }

    // Wait for results to load
    logger.info("[SEARCH] Waiting for results to load...");
    await delay(10000);
    await this.page.screenshot({ path: "debug-after-search.png" });
    logger.info(`[SEARCH] After search URL: ${this.page.url()}`);

    // Step 6: Click first result, expand details, download medical docs
    try {
      const firstRow = await this.page.$(sel.resultRow);
      if (firstRow) {
        logger.info("[SEARCH] Found result, clicking...");
        await firstRow.click();
        await delay(12000);
        await this.page.screenshot({ path: "debug-result-opened.png" });

        // Step 7: Expand details → Supporting Info → download medical documents
        logger.info("[SEARCH] Step 7: Downloading medical documents...");
        const downloadedDocs = await this._expandAndDownloadMedicalDocs(guid);

        const allText = await this.page.textContent("body") ?? "";
        const admMatch = allText.match(/(\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4})/g);
        const admissionDate = admMatch?.[0] ?? null;
        const dischargeDate = admMatch?.[1] ?? null;

        // Try to find medical file number — look for patterns like "File #: 12345" or standalone numbers near "file"
        const fileMatch = allText.match(/(?:file|medical file|ملف)\s*(?:#|no|number|رقم)?\s*[:#]?\s*(\d{5,})/i);
        const fileNumber = fileMatch?.[1] ?? null;

        return {
          status: "FOUND",
          bundleId: guid,
          claimStatus: "FOUND",
          approvalNumber: null,
          admissionDate,
          dischargeDate,
          fileNumber,
          patientId: null,
          patientName: null,
          coverageStart: null,
          coverageEnd: null,
          coverageActive: null,
          attachmentsCount: downloadedDocs.length,
          downloadedDocs,
          rawStatus: "FOUND",
          error: null,
        };
      }
    } catch (e) {
      logger.info(`[SEARCH] Result check error: ${e}`);
    }

    logger.info("[SEARCH] No result found");
    return {
      status: "NOT_FOUND",
      bundleId: guid,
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
      downloadedDocs: [],
      rawStatus: null,
      error: null,
    };
  }

  async waitForStable(ms: number = 10000): Promise<void> {
    if (!this.page) return;
    logger.info(`[WAIT] Waiting ${ms / 1000}s for page to stabilize...`);
    await delay(ms);
    await this.page.screenshot({ path: "debug-wait-complete.png" });
  }

  async close(): Promise<void> {
    // DO NOT close browser — keep alive for user inspection
    logger.info("Browser left open. Session saved on disk.");
  }

  getCacheSize(): number {
    return this.cache.size;
  }
}
