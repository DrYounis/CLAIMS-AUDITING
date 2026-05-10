import dotenv from "dotenv";
dotenv.config({ override: true });

export const config = {
  portals: {
    nphies: {
      ssoUrl:
        "https://sso.nphies.sa/auth/realms/sehaticoreprod/protocol/openid-connect/auth?client_id=community&redirect_uri=https%3A%2F%2Fportal.nphies.sa%2Fcommunity%2Fsolutions%2Flist&response_type=code&scope=openid&ui_locales=en",
      portalUrl: "https://portal.nphies.sa/community/solutions/list",
      viewerUrl: "https://viewer.nphies.sa/LightFHIR/tracking/claim",
      dashboardUrl: "https://viewer.nphies.sa/LightFHIR/tracking/dashboard",
      username: process.env.NPHIES_USERNAME || "",
      password: process.env.NPHIES_PASSWORD || "",
      selectors: {
        kcUsername: "#username, input[name='username']",
        kcPassword: "#password, input[name='password']",
        kcLoginBtn: '#kc-login, button[type="submit"]:has-text("Sign in"), button:has-text("Login")',
        navClaims: 'a[href*="tracking/claim"], a:has-text("Claims"), a:has-text("claims")',
        specifierAddBtn: 'button:has-text("Add Specifier"), button:has-text("Add specifier"), button.pink, button[role="button"]:has-text("Add"), button:has-text("+ Specifier")',
        specifierCheckbox: 'label:has-text("Bundle ID"), mat-checkbox:has-text("Bundle ID"), input[aria-label*="Bundle"]',
        specifierValueInput: 'input[placeholder*="Bundle"], input[placeholder*="bundle"], input[type="text"]:not([id*="search"])',
        dateRangeSelect: 'mat-select[aria-label*="Date"], mat-select[aria-label*="date"], mat-select',
        dateRangeOption: 'mat-option:has-text("6"), mat-option:has-text("Last 6")',
        searchBtn: 'button:has-text("Search"), button[type="submit"], button:has-text("بحث")',
        resultRow: 'table tbody tr:first-child, mat-row:first-child, .mat-mdc-row:first-child, tr[role="row"]:first-child',
        moreDetailsBtn: 'button:has-text("Show More"), button:has-text("More Detail"), button:has-text("Show more details"), button:has-text("Show more"), a:has-text("Show More Details"), :has-text("Show More Details"), button:has-text("Details"), [aria-label*="Show" i], [aria-label*="More" i], [mat-icon-button]:has-text("more"), span:has-text("Show More")',
        supportingTab: '.mat-mdc-tab:has-text("Supporting"), .mat-tab-label:has-text("Supporting"), div[role="tab"]:has-text("Supporting"), mat-tab:has-text("Supporting"), button:has-text("Supporting"), a:has-text("Supporting"), :has-text("Supporting Info")',
      },
    },
  },
  rateLimit: {
    nphies: parseInt(process.env.NPHIES_RATE_LIMIT || "8", 10),
  },
  retry: {
    maxAttempts: parseInt(process.env.MAX_RETRIES || "3", 10),
    backoffMs: parseInt(process.env.RETRY_BACKOFF_MS || "2000", 10),
  },
  deepseek: {
    apiKey: process.env.DEEPSEEK_API_KEY || "",
    model: process.env.DEEPSEEK_MODEL || "deepseek-chat",
    ocrUrl: process.env.DEEPSEEK_OCR_URL || "https://api.deepsee-ocr.ai/v1/ocr",
    ocrApiKey: process.env.DEEPSEEK_OCR_API_KEY || "",
    maxContextTokens: 128000,
    pdfAnalysisPrompt: `You are a medical claims auditor. Extract the following from this document:
1. Patient name and ID
2. Admission date and discharge date
3. Diagnoses / ICD-10 codes
4. Procedures performed
5. Medications prescribed
6. Attachments referenced
7. Doctor signatures
Return ONLY valid JSON with keys: patientName, patientId, admissionDate, dischargeDate, diagnoses[], procedures[], medications[], attachments[], signed (boolean). If a field is not found, use null.`,
  },
  browser: {
    headless: false,
    otpMode: (process.env.OTP_MODE || "auto") as "auto" | "manual",
    viewport: { width: 1440, height: 900 },
    userAgent:
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    slowMo: 100,
  },
  audit: {
    amountTolerance: 0.01,
    maxDaysMismatch: 3,
    medicalDocKeywords: [
      "discharge summary",
      "discharge",
      "medical file",
      "medical report",
      "medical record",
      "clinical summary",
      "patient summary",
      "medical document",
      "medical",
      "clinical",
    ],
  },
};
