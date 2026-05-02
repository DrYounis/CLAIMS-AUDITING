import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.time.*;
import java.time.format.DateTimeFormatter;

/**
 * Visa / Iqama Validator — CCHI Claims Portal
 * =============================================
 * CLI args: <claim_id> <iqama_number> [visa_number]
 *
 * Output: JSON to stdout
 * {"status":"VALID","valid":true,"iqama":"1234567890","expiry":"31/12/2026","source":"MOI_MOCK"}
 *
 * To connect to a real MOI/Absher API:
 *   1. Set env var MOI_API_URL=https://your-moi-endpoint/iqama/check
 *   2. Set env var MOI_API_KEY=your_api_key
 *   3. Uncomment the callRealAPI() block below
 */
public class VisaValidator {

    // — Configuration (from environment variables) —
    static final String MOI_API_URL = System.getenv("MOI_API_URL") != null
            ? System.getenv("MOI_API_URL")
            : "";
    static final String MOI_API_KEY = System.getenv("MOI_API_KEY") != null
            ? System.getenv("MOI_API_KEY")
            : "";

    static final DateTimeFormatter DATE_FMT = DateTimeFormatter.ofPattern("dd/MM/yyyy");

    public static void main(String[] args) {
        if (args.length < 2) {
            printJson(errorResult("MISSING_ARGS", "Usage: VisaValidator <claim_id> <iqama> [visa_number]"));
            System.exit(1);
        }

        String claimId    = args[0].trim();
        String iqama      = args[1].trim();
        String visaNumber = args.length > 2 ? args[2].trim() : "";

        // Basic format validation
        if (iqama.isEmpty() || iqama.equals("0000000000")) {
            printJson(errorResult("INVALID_INPUT", "Iqama number is missing or invalid"));
            System.exit(0);
        }

        Map<String, Object> result;

        // Use real API if configured
        if (!MOI_API_URL.isEmpty() && !MOI_API_KEY.isEmpty()) {
            result = callRealAPI(claimId, iqama, visaNumber);
        } else {
            // Fallback: deterministic mock based on Iqama format rules
            result = validateMock(claimId, iqama, visaNumber);
        }

        printJson(result);
    }

    // ─────────────────────────────────────────────
    //  MOCK VALIDATION  (deterministic, no network)
    // ─────────────────────────────────────────────

    static Map<String, Object> validateMock(String claimId, String iqama, String visa) {
        Map<String, Object> result = new LinkedHashMap<>();

        boolean formatOk = isValidIqamaFormat(iqama);
        boolean visaOk   = visa.isEmpty() || isValidVisaFormat(visa);

        // Deterministic check: sum of iqama digits mod 7 determines outcome
        int digitSum = iqama.chars()
                .filter(Character::isDigit)
                .map(c -> c - '0')
                .sum();
        boolean simulatedValid = formatOk && visaOk && (digitSum % 7 != 0); // ~85% pass rate

        String expiryDate;
        String status;

        if (simulatedValid) {
            // Future expiry
            LocalDate expiry = LocalDate.now().plusMonths(6 + (digitSum % 18));
            expiryDate = expiry.format(DATE_FMT);
            status = "VALID";
        } else if (!formatOk) {
            expiryDate = "";
            status = "INVALID_FORMAT";
        } else {
            // Expired
            LocalDate expired = LocalDate.now().minusMonths(1 + (digitSum % 6));
            expiryDate = expired.format(DATE_FMT);
            status = "EXPIRED";
        }

        result.put("claim_id", claimId);
        result.put("iqama", iqama);
        result.put("visa", visa.isEmpty() ? null : visa);
        result.put("status", status);
        result.put("valid", simulatedValid);
        result.put("expiry", expiryDate);
        result.put("checked_at", LocalDateTime.now().format(DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")));
        result.put("source", "MOCK_VALIDATOR");

        return result;
    }

    // ─────────────────────────────────────────────
    //  REAL MOI API (wired when env vars are set)
    // ─────────────────────────────────────────────

    static Map<String, Object> callRealAPI(String claimId, String iqama, String visa) {
        try {
            URL url = new URL(MOI_API_URL);
            HttpURLConnection conn = (HttpURLConnection) url.openConnection();
            conn.setRequestMethod("POST");
            conn.setRequestProperty("Content-Type", "application/json");
            conn.setRequestProperty("Authorization", "Bearer " + MOI_API_KEY);
            conn.setRequestProperty("Accept", "application/json");
            conn.setConnectTimeout(10000);
            conn.setReadTimeout(10000);
            conn.setDoOutput(true);

            // Build request body
            String body = String.format(
                "{\"iqama\":\"%s\",\"visa\":\"%s\",\"claim_id\":\"%s\"}",
                iqama, visa, claimId
            );
            try (OutputStream os = conn.getOutputStream()) {
                os.write(body.getBytes(StandardCharsets.UTF_8));
            }

            int code = conn.getResponseCode();
            InputStream is = (code >= 200 && code < 300) ? conn.getInputStream() : conn.getErrorStream();
            String response = new String(is.readAllBytes(), StandardCharsets.UTF_8);
            conn.disconnect();

            // Parse minimal response (expects {"valid":bool,"expiry":"DD/MM/YYYY","status":"..."})
            boolean valid   = response.contains("\"valid\":true");
            String  status  = extractJson(response, "status");
            String  expiry  = extractJson(response, "expiry");

            Map<String, Object> result = new LinkedHashMap<>();
            result.put("claim_id", claimId);
            result.put("iqama",   iqama);
            result.put("status",  status != null ? status : (valid ? "VALID" : "INVALID"));
            result.put("valid",   valid);
            result.put("expiry",  expiry != null ? expiry : "");
            result.put("source",  "MOI_API");
            return result;

        } catch (Exception e) {
            return errorResult("API_ERROR", e.getMessage());
        }
    }

    // ─────────────────────────────────────────────
    //  HELPERS
    // ─────────────────────────────────────────────

    static boolean isValidIqamaFormat(String iqama) {
        // Saudi Iqama: 10 digits starting with 1 (Saudi) or 2 (expat)
        return iqama != null && iqama.matches("[12]\\d{9}");
    }

    static boolean isValidVisaFormat(String visa) {
        // Visa number: alphanumeric, 6–15 chars
        return visa != null && visa.matches("[A-Za-z0-9]{6,15}");
    }

    /** Naive JSON field extractor — avoids dependency on external JSON library. */
    static String extractJson(String json, String key) {
        String search = "\"" + key + "\":\"";
        int start = json.indexOf(search);
        if (start < 0) return null;
        start += search.length();
        int end = json.indexOf("\"", start);
        return end > start ? json.substring(start, end) : null;
    }

    static Map<String, Object> errorResult(String status, String message) {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("status",  status);
        m.put("valid",   false);
        m.put("error",   message);
        m.put("source",  "VALIDATOR");
        return m;
    }

    static void printJson(Map<String, Object> map) {
        StringBuilder sb = new StringBuilder("{");
        boolean first = true;
        for (Map.Entry<String, Object> entry : map.entrySet()) {
            if (!first) sb.append(",");
            first = false;
            sb.append("\"").append(entry.getKey()).append("\":");
            Object v = entry.getValue();
            if (v == null)             sb.append("null");
            else if (v instanceof Boolean)  sb.append(v);
            else if (v instanceof Number)   sb.append(v);
            else                            sb.append("\"").append(v.toString().replace("\"", "\\\"")).append("\"");
        }
        sb.append("}");
        System.out.println(sb);
        System.out.flush();
    }
}
