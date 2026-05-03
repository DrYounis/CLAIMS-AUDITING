export interface ColumnAlias {
  logicalName: string;
  aliases: string[];
}

export const COLUMN_DEFINITIONS: ColumnAlias[] = [
  { logicalName: "LOT", aliases: ["lot", "lot no", "lot number", "رقم المجموعة"] },
  { logicalName: "PROVIDER", aliases: ["provider", "provider name", "اسم مقدم الخدمة", "اسم المستشفى", "hospital", "d_name"] },
  { logicalName: "BUNDLE_ID", aliases: ["bundle_id", "bundle id", "رقم الحزمة"] },
  { logicalName: "GUID", aliases: ["guid"] },
  { logicalName: "MEDICAL_FILE", aliases: ["medical file", "ملف طبي", "filenbr"] },
  { logicalName: "NATIONALITY_ID", aliases: ["pat_identifier_value", "national id", "nationality", "iqama", "إقامة", "patient id", "هوية", "individual nb"] },
  { logicalName: "PATIENT_NAME", aliases: ["adherent_name", "patient name", "pat_name", "اسم المريض"] },
  { logicalName: "ACTUAL_ADM_DATE", aliases: ["actual admission", "actual adm date", "actual_adm_date", "تاريخ الدخول الفعلي"] },
  { logicalName: "ADM_DATE", aliases: ["adm_date", "admission date", "admission", "تاريخ الدخول", "encounter period start"] },
  { logicalName: "DISCH_DATE", aliases: ["disch_date", "discharge date", "discharge", "تاريخ الخروج", "encounter period end"] },
  { logicalName: "ITEM_DESC", aliases: ["item_desc", "item description", "وصف البند"] },
  { logicalName: "ITEM_CODE", aliases: ["item_code", "nphies_item", "item code", "كود البند"] },
  { logicalName: "QTY_CLAIMED", aliases: ["qty_claimed", "quantity claimed"] },
  { logicalName: "QTY_APPROVED", aliases: ["qty_approved", "quantity approved", "الكمية المعتمدة"] },
  { logicalName: "NET_APPROVED", aliases: ["net_approved", "net amount", "net", "صافي المعتمد"] },
  { logicalName: "REASON_CODE", aliases: ["reason_code", "reason id", "rejection code", "reason_id", "كود السبب"] },
  { logicalName: "REASON_DESC", aliases: ["reason_desc", "adj_remark", "reason description", "وصف السبب"] },
  { logicalName: "DOCTOR_REMARK", aliases: ["doctor remark", "ملاحظة"] },
  { logicalName: "GMS_VISA", aliases: ["visanbr", "gms visa", "visa", "رقم التأشيرة"] },
  { logicalName: "ICD10", aliases: ["icd_code", "original_icd", "icd-10", "كود التشخيص", "diagnosis code"] },
  { logicalName: "SERVICE_CATEGORY", aliases: ["service category", "encounter class", "service", "نوع الخدمة"] },
  { logicalName: "UNIT_PRICE", aliases: ["unit price", "سعر الوحدة"] },
  { logicalName: "TOTAL_AMOUNT", aliases: ["total amount", "الإجمالي", "prov_claimed"] },
];

export class ColumnMapper {
  private mapping: Record<string, number> = {};

  detect(headerRow: (string | null)[]): Record<string, number> {
    this.mapping = {};

    // Build a reverse index: normalized header text -> column index
    const normalizedHeaders: { text: string; colIdx: number }[] = [];
    for (let colIdx = 0; colIdx < headerRow.length; colIdx++) {
      const raw = headerRow[colIdx];
      if (raw === null || raw === undefined) continue;
      const text = String(raw).trim();
      if (!text) continue;
      normalizedHeaders.push({ text: text.toLowerCase().replace(/[_\-\s]+/g, " "), colIdx });
    }

    // Pass 1: exact match
    for (const { text, colIdx } of normalizedHeaders) {
      for (const def of COLUMN_DEFINITIONS) {
        if (this.mapping[def.logicalName] !== undefined) continue;
        for (const alias of def.aliases) {
          const normAlias = alias.toLowerCase().replace(/[_\-\s]+/g, " ");
          if (text === normAlias) {
            this.mapping[def.logicalName] = colIdx;
            break;
          }
        }
      }
    }

    // Pass 2: header contains alias (alias must be >= 4 chars to avoid false positives)
    for (const { text, colIdx } of normalizedHeaders) {
      for (const def of COLUMN_DEFINITIONS) {
        if (this.mapping[def.logicalName] !== undefined) continue;
        for (const alias of def.aliases) {
          const normAlias = alias.toLowerCase().replace(/[_\-\s]+/g, " ");
          if (normAlias.length >= 3 && text.includes(normAlias)) {
            this.mapping[def.logicalName] = colIdx;
            break;
          }
        }
      }
    }

    return { ...this.mapping };
  }

  get(logicalName: string): number | undefined {
    return this.mapping[logicalName];
  }
}
