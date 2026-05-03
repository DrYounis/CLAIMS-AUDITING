import dotenv from "dotenv";
dotenv.config();

export const config = {
  portals: {
    nphies: {
      ssoUrl:
        "https://sso.nphies.sa/auth/realms/sehaticoreprod/protocol/openid-connect/auth?client_id=community&redirect_uri=https%3A%2F%2Fportal.nphies.sa%2Fcommunity%2Fsolutions%2Flist&response_type=code&scope=openid&ui_locales=en",
      portalUrl: "https://portal.nphies.sa/community/solutions/list",
      viewerUrl: "https://viewer.nphies.sa/LightFHIR/tracking/claim",
      username: process.env.NPHIES_USERNAME || "",
      password: process.env.NPHIES_PASSWORD || "",
      selectors: {
        kcUsername: "#username",
        kcPassword: "#password",
        kcLoginBtn: "#kc-login",
        searchInput:
          "input[placeholder*='claim'], input[placeholder*='مطالبة'], input[type='text']:first-of-type",
        searchBtn:
          'button:has-text("Search"), button[type="submit"], button:has-text("بحث")',
        specifierAddBtn:
          'button:has-text("Add"), button:has-text("Specifier"), button:has-text("+")',
        specifierTypeSelect: "mat-select",
        specifierTypeOption: 'mat-option:has-text("Bundle")',
        specifierValueInput: "input[type='text']",
        resultRow:
          "table tbody tr:first-child, mat-row:first-child, .mat-mdc-row:first-child",
        dateRangeSelect: "mat-select",
        dateRangeOption: 'mat-option:has-text("6")',
        moreDetailsBtn:
          'button:has-text("Show More"), button:has-text("More Detail")',
        supportingTab:
          'mat-tab-header :has-text("Supporting"), a:has-text("Supporting")',
        fileNumber:
          "[data-field='fileNumber'], .file-number, td:contains('File')",
        admissionDate:
          "[data-field='admissionDate'], .admission-date, td:contains('Admission')",
        dischargeDate:
          "[data-field='dischargeDate'], .discharge-date, td:contains('Discharge')",
        coverageStart:
          "td:nth-child(5), [data-field='coverageStart']",
        coverageEnd:
          "td:nth-child(6), [data-field='coverageEnd']",
        patientId:
          "td:nth-child(2), [data-field='patientId']",
        preAuthRef:
          "td:nth-child(3), [data-field='preAuthRef']",
        status:
          "td:nth-child(4), [data-field='status']",
        attachmentsSection:
          "[data-field='attachments'], .attachments, #attachments, a:contains('Attachment')",
        attachmentList:
          ".attachment-list, [class*='attachment'], table.attachments tbody tr",
        attachmentFile:
          ".attachment-file, a[href*='attachment'], .file-link",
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
    viewport: { width: 1440, height: 900 },
    userAgent:
      "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    slowMo: 100,
  },
  audit: {
    amountTolerance: 0.01,
    maxDaysMismatch: 3,
  },
};
